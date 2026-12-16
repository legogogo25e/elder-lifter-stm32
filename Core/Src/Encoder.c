// Includes ------------------------------------------------------------------
#include "main.h"
#include "Lifter_Main.h"
#include "Encoder.h"
#include "Modbus.h"
#include "Actuator_Control.h" /* Sec.53 freshness hooks */

extern UART_HandleTypeDef huart2;

// Definition ---------------------------------------------------------
#define Encoder_RS485_Tx huart2		//115200 8N1
#define Encoder_RS485_Rx UART_2
#define INVERT_TILT_ENCODER
// Variables ---------------------------------------------------------
uint8_t Encoder_GetValue_CMD[3][8]={{0x01,0x03,0x00,0x00,0x00,0x02,0xC4,0x0B},{0x02,0x03,0x00,0x00,0x00,0x02,0xC4,0x38},{0x03,0x03,0x00,0x00,0x00,0x01,0x85,0xE8}};
uint8_t Encoder1_GetValue_CMD[8]= {0x01,0x03,0x00,0x00,0x00,0x02,0xC4,0x0B};
uint8_t Encoder2_GetValue_CMD[8]= {0x02,0x03,0x00,0x00,0x00,0x02,0xC4,0x38};
uint8_t Encoder3_GetValue_CMD[8]= {0x03,0x03,0x00,0x00,0x00,0x01,0x85,0xE8};

Encoder_TypeDef encoder;
bool Encoder_Serial_debug;
uint16_t Encoder_Pause_Timer;
/* Continuous-polling driver (adopted 2026-12-04): chain the next
 * Modbus request as soon as a response is processed, instead of one
 * request per 20 Hz tick (~66 ms per axis vs 150 ms). The 20 Hz
 * handler remains as timeout fallback (30 ms deadline). */
static uint8_t Encoder_Poll_Pending;
static uint32_t Encoder_Poll_Deadline;
/* TEMP diag 2026-12-10 (poll-order diagnostic, Refs #4): us hardware
 * timestamp (DWT CYCCNT, 72 MHz) + per-response POLL line + runtime
 * poll-order reversal. Restore by reverting this commit; formal
 * firmware is 20bcb4ac. Control path untouched: timestamps are
 * log-only, T still reads 1 register, BM format unchanged, and the
 * POLL print happens AFTER chaining the next request so the ~5 ms
 * blocking printf does not delay the poll chain. */
static uint8_t Encoder_Poll_Reverse; /* 0=V->H->T, 1=T->H->V */
/* TEMP diag 2026-12-10 single-axis polling (Refs #4): 0=normal cycle,
 * 1..3=poll only that axis, 9=silent (no encoder requests at all). */
static uint8_t Encoder_Poll_Only;
static uint32_t Encoder_Poll_Seq;
static uint32_t Encoder_Poll_ReqUs[3];
static uint32_t Encoder_Poll_PrevRespUs[3];
static uint8_t Encoder_Poll_HasPrev[3];
static uint32_t Encoder_Poll_NowUs(void)
{
	return DWT->CYCCNT / 72; /* 72 MHz SYSCLK; wraps ~59.6 s, unsigned diffs */
}
/* TEMP diag 2026-12-10 RX framing (Refs #4): raw-RX-byte capture for
 * rejected plausible frames and implausible accepted values, so the
 * byte-level mechanism of the 0x109A1036 garbage can be located.
 * Counters per axis; prints rate-limited to 1 per 100 ms so a garbage
 * storm cannot flood UART1. */
static uint32_t Encoder_RxRaw_Rej[3];
static uint32_t Encoder_RxRaw_Bad[3];
static uint32_t Encoder_RxRaw_Dropped;
static uint32_t Encoder_RxRaw_LastTick;
/* SWOPT 2026-12-10 M3 slew gate (Refs #4): last accepted raw per axis
 * (uint16 truncated value, pre invert/zero-offset) + DWT us timestamp
 * of that accept, for the |raw-last| > 400 + age_us/400 rule.
 * Rejected slew samples are counted separately in Encoder_RxRaw_Slew.
 * Restore by reverting this commit; formal firmware is 20bcb4ac. */
static uint16_t Encoder_Sample_LastRaw[3];
static uint32_t Encoder_Sample_LastUs[3];
static uint8_t Encoder_Sample_HasLast[3];
static uint32_t Encoder_RxRaw_Slew[3];
static uint8_t Encoder_RxRaw_TryPrint(void)
{
	uint32_t now = HAL_GetTick();
	if((int32_t)(now - Encoder_RxRaw_LastTick) < 100)
	{
		Encoder_RxRaw_Dropped++;
		return 0;
	}
	Encoder_RxRaw_LastTick = now;
	return 1;
}
void Encoder_Set_Poll_Reverse(uint8_t reverse)
{
	Encoder_Poll_Reverse = (reverse != 0) ? 1 : 0;
	printf("POLLORD ord=%d\n", (int)Encoder_Poll_Reverse);
}

/* TEMP diag 2026-12-10 single-axis polling (Refs #4): runtime poll-mode
 * switch. 0=normal cycle, 1..3=poll only that axis, 9=silent. Prints a
 * boundary snapshot of the cumulative RXRAW counters so the host can
 * compute exact per-window garbage deltas. Restore by reverting. */
void Encoder_Set_Poll_Only(uint8_t mode)
{
	if((mode != 0) && (mode != 9) && ((mode < 1) || (mode > 3)))
	{
		printf("POLLONLY ignored mode=%d\n", (int)mode);
		return;
	}
	Encoder_Poll_Only = mode;
	if(mode == 9)
	{
		/* Silent: no address can match, so every encoder-addressed
		 * frame falls into the rej capture instead of being accepted. */
		encoder.Last_Addr = 0;
		Encoder_Poll_Pending = 0;
	}
	else if((mode >= 1) && (mode <= 3))
	{
		encoder.Last_Addr = mode;
		Encoder_Poll_Pending = 0;
	}
	else
	{
		Encoder_Poll_Pending = 0;
	}
	printf("POLLONLY mode=%d rej1=%lu rej2=%lu rej3=%lu bad1=%lu bad2=%lu bad3=%lu dropped=%lu\n", (int)Encoder_Poll_Only, (unsigned long)Encoder_RxRaw_Rej[0], (unsigned long)Encoder_RxRaw_Rej[1], (unsigned long)Encoder_RxRaw_Rej[2], (unsigned long)Encoder_RxRaw_Bad[0], (unsigned long)Encoder_RxRaw_Bad[1], (unsigned long)Encoder_RxRaw_Bad[2], (unsigned long)Encoder_RxRaw_Dropped);
}
// Subroutine -----------------------------------------------------
uint8_t Encoder_Serial_CheckPacket(uint8_t *rx_data, uint8_t len, uint8_t addr);


// Code -----------------------------------------------------------
void Encoder_Init(void)
{
	Encoder_Serial_debug=0;
	printf("Encoder_Serial_Init\n");
	encoder.Last_Addr = 0;
	Encoder_Pause_Timer=0;
	/* TEMP diag 2026-12-10: enable DWT CYCCNT us timestamp */
	CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
	DWT->CYCCNT = 0;
	DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;

}

void Encoder_Debug(bool enable)
{
	Encoder_Serial_debug=enable;
}

uint16_t Encoder_Read(uint8_t id)
{
	return encoder.Value[id-1];
}

uint8_t Encoder_Ready(void)
{
	if((encoder.Raw_Value[0]!=0)&&(encoder.Raw_Value[1]!=0)&&(encoder.Raw_Value[2]!=0))
		return 1;
	else
		return 0;
}

uint8_t Encoder_Check_Pause(void)
{
	if(Encoder_Pause_Timer==0)
		return 0;
	Encoder_Pause_Timer--;
		return 1;
}

void Encoder_Set_Pause(uint16_t time)
{
	Encoder_Pause_Timer=time;
}

/********************************************************************
 * void Encoder_GetValue(void)
 * @brief  Encoder response time 700us
 *
 *******************************************************************/
void Encoder_GetValue(void)
{
	if(Encoder_Check_Pause()!=0)
	{
		Encoder_Poll_Pending = 0;
		return;
	}
	if(Encoder_Poll_Only == 9) /* TEMP diag 2026-12-10 single-axis */
		return; /* silent: no encoder requests */
	if(Encoder_Poll_Pending && (int32_t)(HAL_GetTick() - Encoder_Poll_Deadline) < 0)
		return; /* response still expected */
	{
		Encoder_Poll_Pending = 1;
		Encoder_Poll_Deadline = HAL_GetTick() + 30;
		if((Encoder_Poll_Only >= 1) && (Encoder_Poll_Only <= 3)) /* TEMP diag 2026-12-10 single-axis */
			encoder.Last_Addr = Encoder_Poll_Only;
		else if(Encoder_Poll_Reverse) /* TEMP diag 2026-12-10 */
		{
			if(encoder.Last_Addr <= 1)
				encoder.Last_Addr = MAX_ENCODER;
			else
				encoder.Last_Addr--;
		}
		else if(++encoder.Last_Addr > MAX_ENCODER)
			encoder.Last_Addr = 1;
	//	HAL_UART_Transmit_IT(&Encoder_RS485_Tx, Encoder_GetValue_CMD[encoder.Last_Addr-1], 8);
		while (__HAL_UART_GET_FLAG (&Encoder_RS485_Tx, UART_FLAG_TXE) == RESET){}
		while (__HAL_UART_GET_FLAG(&Encoder_RS485_Tx, UART_FLAG_TC) == RESET){}
		Encoder_Poll_Seq++; /* TEMP diag 2026-12-10 */
		Encoder_Poll_ReqUs[encoder.Last_Addr-1] = Encoder_Poll_NowUs();
		encoder.Fresh_ReqCyc[encoder.Last_Addr-1] = DWT->CYCCNT; /* Sec.53 */
		HAL_UART_Transmit_DMA(&Encoder_RS485_Tx, Encoder_GetValue_CMD[encoder.Last_Addr-1], 8);
	}
}

/********************************************************************
 * void Encoder_Serial_Handler(void)
 * @brief  Check and process serial packet from serial port,
 * 			should call this function in every main loop
 *
 *******************************************************************/
uint16_t Encoder_Serial_Handler(uint8_t* rx_data, uint16_t len)
{
uint32_t value=0;
uint32_t raw_value=0; /* TEMP diag 2026-12-10 */
uint8_t i;
uint16_t pkt_len; /* TEMP diag 2026-12-10 RX framing: keep orig len for RXRAW */

	pkt_len = Encoder_Serial_CheckPacket(rx_data, len, encoder.Last_Addr);
	if(pkt_len==0)
	{
		/* TEMP diag 2026-12-10 RX framing (Refs #4): capture raw bytes
		 * of a plausible frame start that failed CRC/length/byte-count,
		 * so the byte-level mechanism of the 0x109A1036 garbage can be
		 * located. First byte 1..3 = claimed encoder address. */
		if((rx_data[0] >= 1) && (rx_data[0] <= MAX_ENCODER))
		{
			uint8_t first_ax = rx_data[0];
			uint16_t n = (len > 16) ? 16 : len;
			uint16_t j;
			Encoder_RxRaw_Rej[first_ax-1]++;
			fr_reject(first_ax-1, 0, DWT->CYCCNT, (int32_t)len); /* Sec.53 framing */
			if(Encoder_RxRaw_TryPrint())
			{
				printf("RXRAW,rej,%d,%d,%d,%lu,", (int)encoder.Last_Addr, (int)first_ax, (int)len, (unsigned long)Encoder_RxRaw_Rej[first_ax-1]);
				for(j=0;j<n;j++)
					printf("%02X", rx_data[j]);
				printf(",%lu\n", (unsigned long)Encoder_RxRaw_Dropped);
			}
		}
		/* SWOPT 2026-12-10: M2 advance-on-reject was reverted here
		 * (first smoke run): chaining a new request on a framing
		 * rejection doubled the request rate (19 -> 37 req/s V-only)
		 * while genuine V fell 3.64 -> 2.31/s and garbage per request
		 * rose 37% -> 57%. The 30 ms deadline + 20 Hz handler advances
		 * the cycle instead; do not re-add chaining here. */
		return 0;
	}
	len = pkt_len;
	if(len!=0)
	{
		uint8_t ax = encoder.Last_Addr; /* capture before any chaining: GetValue() advances Last_Addr */
		uint32_t gate_us = Encoder_Poll_NowUs(); /* M3 slew-gate timestamp */
		for(i=0;i<rx_data[2];i++)
		{
			value = value << 8;
			value|= rx_data[i+3];
		}
		raw_value = value; /* TEMP diag 2026-12-10: raw before invert/zero */
		/* SWOPT 2026-12-10 M1 range gate (Refs #4): genuine V/H read
		 * 2 registers but the encoder count never exceeds ~20000, so the
		 * high word is always 0; T reads 1 register and can never exceed
		 * 65535. A raw > 65535 is the 0x109A1036 garbage frame (or its
		 * kin): reject it here so 1671 never reaches Raw_Value/Value or
		 * the BM position rows. Count + capture the frame bytes
		 * (existing accbad line), chain the next request, and consume
		 * the whole frame instead of byte-by-byte resync. */
		if(raw_value > 65535)
		{
			uint16_t j;
			Encoder_RxRaw_Bad[ax-1]++;
			fr_reject(ax-1, 1, DWT->CYCCNT, (int32_t)raw_value); /* Sec.53 M1 */
			Encoder_Poll_Pending = 0;
			Encoder_GetValue(); /* chain next request immediately */
			if(Encoder_RxRaw_TryPrint())
			{
				printf("RXRAW,accbad,%d,%lu,%lu,", (int)ax, (unsigned long)raw_value, (unsigned long)Encoder_RxRaw_Bad[ax-1]);
				for(j=0;j<len;j++)
					printf("%02X", rx_data[j]);
				printf(",%lu\n", (unsigned long)Encoder_RxRaw_Dropped);
			}
			return pkt_len;
		}
		/* SWOPT 2026-12-10 M3 slew gate (Refs #4): defence in depth for
		 * an in-range garbage class that M1 cannot see. Reject a sample
		 * that jumps more than 400 + 2500 counts/s * age from the last
		 * accepted sample of the same axis; age >= 2 s re-acquires
		 * unconditionally (2000000 us window). A rejected sample does
		 * not move the reference. Offline: 0 false rejects on 18144
		 * genuine samples, 74.77% recall alone. */
		if(Encoder_Sample_HasLast[ax-1])
		{
			uint32_t raw16 = raw_value & 0xFFFF;
			uint32_t last16 = Encoder_Sample_LastRaw[ax-1];
			uint32_t jump = (raw16 > last16) ? (raw16 - last16) : (last16 - raw16);
			uint32_t age_us = gate_us - Encoder_Sample_LastUs[ax-1];
			if((age_us < 2000000) && (jump > 400 + age_us/400))
			{
				uint16_t j;
				Encoder_RxRaw_Slew[ax-1]++;
				fr_reject(ax-1, 2, DWT->CYCCNT, (int32_t)raw_value); /* Sec.53 M3 */
				Encoder_Poll_Pending = 0;
				Encoder_GetValue(); /* chain next request immediately */
				if(Encoder_RxRaw_TryPrint())
				{
					printf("RXRAW,slew,%d,%lu,%lu,", (int)ax, (unsigned long)raw_value, (unsigned long)Encoder_RxRaw_Slew[ax-1]);
					for(j=0;j<len;j++)
						printf("%02X", rx_data[j]);
					printf(",%lu\n", (unsigned long)Encoder_RxRaw_Dropped);
				}
				return pkt_len;
			}
		}
		Encoder_Sample_LastRaw[ax-1] = (uint16_t)(raw_value & 0xFFFF);
		Encoder_Sample_LastUs[ax-1] = gate_us;
		Encoder_Sample_HasLast[ax-1] = 1;
		if(Encoder_Serial_debug!=0)
			printf("Received encoder%d value= %d\n", encoder.Last_Addr, (uint16_t)value);
#ifdef INVERT_TILT_ENCODER
		if((encoder.Last_Addr-1)==2)
			value = 4096 - value;
#endif
		encoder.Raw_Value[encoder.Last_Addr-1]=value;

		if(value > encoder.Zero_Offset[encoder.Last_Addr-1])
			value = value - encoder.Zero_Offset[encoder.Last_Addr-1];
		else
			value = 0;

		encoder.Value[encoder.Last_Addr-1]=value;
		{ /* Sec.53 publish accepted frame seq/recv stamp + aggregates */
			uint8_t fax = encoder.Last_Addr-1;
			uint32_t recv_cyc = DWT->CYCCNT;
			uint32_t prev_recv = encoder.Fresh_RecvCyc[fax];
			uint32_t seq = encoder.Fresh_Seq[fax] + 1;
			if(seq==0) seq=1;
			encoder.Fresh_Seq[fax]=seq;
			encoder.Fresh_RecvCyc[fax]=recv_cyc;
			fr_agg_frame(fax, fr_cyc_diff_us(recv_cyc, encoder.Fresh_ReqCyc[fax]),
			             prev_recv?fr_cyc_diff_us(recv_cyc, prev_recv):0, prev_recv?1:0);
		}

		{ /* TEMP diag 2026-12-10: POLL line, printed AFTER chaining */
			uint32_t resp_us = Encoder_Poll_NowUs();
			uint32_t seq = Encoder_Poll_Seq;
			uint8_t ax = encoder.Last_Addr;
			uint32_t req_us = Encoder_Poll_ReqUs[ax-1];
			uint32_t lat_us = resp_us - req_us;
			uint32_t age_us = Encoder_Poll_HasPrev[ax-1] ? (resp_us - Encoder_Poll_PrevRespUs[ax-1]) : 0;
			Encoder_Poll_PrevRespUs[ax-1] = resp_us;
			Encoder_Poll_HasPrev[ax-1] = 1;
			Encoder_Poll_Pending = 0;
			Encoder_GetValue(); /* chain next request immediately */
			if(!Actuator_Fresh_Enabled()) printf("POLL,%lu,%d,%d,%lu,%lu,%lu,%lu,%lu,%lu\n", (unsigned long)seq, (int)Encoder_Poll_Reverse, (int)ax, (unsigned long)req_us, (unsigned long)resp_us, (unsigned long)lat_us, (unsigned long)age_us, (unsigned long)raw_value, (unsigned long)HAL_GetTick());
		}
		return len;
	}
	return 0;
}

uint8_t Encoder_Serial_CheckPacket(uint8_t *rx_data, uint8_t len, uint8_t addr)  //return total packet length
{
uint8_t packet_len=0;
uint8_t expect_bc;
	/* TEMP diag 2026-12-10 single-axis (Refs #4): silent mode holds
	 * Last_Addr == 0, which is never a valid expected address; reject
	 * before any indexing on addr so a [00 03 04 ...] slice can never
	 * be accepted and index Raw_Value[addr-1] out of bounds. */
	if((addr < 1) || (addr > MAX_ENCODER))
		return 0;
	/* RX framing fix 2026-12-10 (Refs #4): validate length and per-axis
	 * byte-count before CRC. V/H read 2 registers (byte-count 4), T reads
	 * 1 register (byte-count 2). Previously only address, function 0x03
	 * and CRC were checked, so a misaligned slice with a lucky CRC -- or
	 * a truncated frame CRC-read past the IDLE snapshot into stale
	 * RX_Data bytes -- could be accepted as a valid response. */
	if(len < 3)
		return 0;	//not even a byte-count byte: do not read rx_data[2]
	if((rx_data[0]==addr) && (rx_data[1]==0x03))	//match address and read command
	{
		expect_bc = (addr == 3) ? 2 : 4;
		if(rx_data[2] != expect_bc)
			return 0;	//byte-count does not match this axis
		packet_len=(rx_data[2]+3);	//7 (T) or 9 (V/H)
		if(len < packet_len + 2)
			return 0;	//truncated frame: do not CRC stale bytes past len
		if(Modbus_CheckCRC(rx_data,packet_len))
			return packet_len+2;
	}
	return 0;
}

void Encoder_Write_Calibrate(void)
{
	encoder.Zero_Offset[0] = encoder.Raw_Value[0];
	encoder.Zero_Offset[1] = encoder.Raw_Value[1];
	encoder.Zero_Offset[2] = encoder.Raw_Value[2];
	printf("Encoder Zero Offset Data: ver:%d, hor:%d, tilt:%d\n",encoder.Zero_Offset[0], encoder.Zero_Offset[1], encoder.Zero_Offset[2]);
	Write_Lifter_Setting();
}

void Encoder_Show_Value(void)
{
	printf("Encoder Data: ver:%d, hor:%d, tilt:%d\n",encoder.Value[0], encoder.Value[1], encoder.Value[2]);
}

void Encoder_Show_Offset(void)
{
	printf("Encoder Offset: ver:%d, hor:%d, tilt:%d\n",encoder.Zero_Offset[0], encoder.Zero_Offset[1], encoder.Zero_Offset[2]);
}
