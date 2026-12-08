// Includes ------------------------------------------------------------------
#include "main.h"
#include "Lifter_Main.h"
#include "stdarg.h"
#include "Encoder.h"
#include "Motor.h"
#include "User_Uart.h"
#include "Actuator_Control.h"
#include "Debug_Serial.h"
#include "Lifter_Task.h"
#include "GPIO.h"
#include "Sound_RS485.h"
#include "LED_RS485.h"

extern UART_HandleTypeDef huart1;

// Definition ---------------------------------------------------------
#define Debug_Tx huart1		//115200 8N1

// Variables ---------------------------------------------------------
uint8_t Debug_Enable;

// Subroutine -----------------------------------------------------
unsigned char Extract_Keyword(const char *keyword, float*data, uint8_t *rx_data);


// Code -----------------------------------------------------------
void Debug_Init(void)
{
	printf("Debug_Serial_Init\n");
	Debug_Enable=0;

}

/********************************************************************
 * void Debug_Serial_Handler(void)
 * @brief  Check and process serial packet from serial port,
 * 			should call this function in every main loop
 *
 *******************************************************************/
// Motion triggers for closed-loop development over UART. Motion
// commands refuse while the e-stop is pressed; stop always works.
static unsigned char Debug_Estop_Ok(void)
{
	return (GPIO_Get_Sensor() & ESTOP_KEY) == 0;
}

static unsigned char Extract_Ints(const char *keyword, uint8_t *rx_data, uint16_t len, int *out, int count)
{
size_t klen = strlen(keyword);
size_t i;
char *p;
int n;
	for(i=0; i<klen; i++)
	{
		if(rx_data[i]!=keyword[i])
			break;
	}
	if(i<klen)
		return 0;
	{
		static char buf[96];
		uint16_t ncopy = len < (uint16_t)(sizeof(buf)-1) ? len : (uint16_t)(sizeof(buf)-1);
		memcpy(buf, rx_data, ncopy);
		buf[ncopy] = 0;
		p = &buf[i];
	}
	for(n=0; n<count; n++)
	{
		char *end;
		long val = strtol(p, &end, 10);
		if(end==p)
			return 0;
		out[n] = (int)val;
		p = end;
		if(n<count-1)
		{
			if(*p!=',')
				return 0;
			p++;
		}
	}
	return 1;
}

uint16_t Debug_Serial_Handler(uint8_t* rx_data, uint16_t len)
{
float temp_float;
	/* Any UART activity resets the 1 h auto-off timer: previously
	   only boot / key / panel commands reset it, so the board
	   powered itself off (GPIO_Trigger_Power_Switch) after 1 h of
	   agent-side analysis with no motion (seen twice 2026-12-07).
	   Lifter_Main.h already declares Lifter_Auto_Off_Update(). */
	Lifter_Auto_Off_Update();
	if(Extract_Keyword("debug:",&temp_float, rx_data))
	{
		if(temp_float==1)
			Debug_Enable=1;
		else
			Debug_Enable=0;
		printf("set debug= %d \n",Debug_Enable);
		return len;	//throw all buffer when match
	}

	if(Extract_Keyword("stop:",&temp_float, rx_data))
	{
		printf("uart stop \n");
		Task_Move_Stop();
		return len;
	}

	if(Debug_Enable!=0)
	{
		if(Extract_Keyword("encoder:",&temp_float, rx_data))
		{
			printf("get encoder \n");
			Encoder_Show_Value();
			return len;	//throw all buffer when match
		}

		if(Extract_Keyword("til:",&temp_float, rx_data))
		{
			printf("set tile motor %d \n",(int8_t)temp_float);
			Motor_Set_Output(TILT_MOTOR, (int8_t)temp_float);
			return len;	//throw all buffer when match
		}
		if(Extract_Keyword("ver:",&temp_float, rx_data))
		{
			printf("set vertical motor %d \n",(int8_t)temp_float);
			Motor_Set_Output(VER_MOTOR, (int8_t)temp_float);
			return len;	//throw all buffer when match
		}
		if(Extract_Keyword("hor:",&temp_float, rx_data))
		{
			printf("set horizontal motor %d \n",(int8_t)temp_float);
			Motor_Set_Output(HOR_MOTOR, (int8_t)temp_float);
			return len;	//throw all buffer when match
		}
		if(Extract_Keyword("lat:",&temp_float, rx_data))
		{
			printf("set latch motor %d \n",(int8_t)temp_float);
			Motor_Set_Output(LATCH_MOTOR, (int8_t)temp_float);
			return len;	//throw all buffer when match
		}
		if(Extract_Keyword("led:",&temp_float, rx_data))
		{
			printf("set led color %X \n",(uint16_t)temp_float);
			LED_RS485_Color((uint32_t)temp_float,10);
			return len;	//throw all buffer when match
		}
		if(Extract_Keyword("sound:",&temp_float, rx_data))
		{
			printf("play sound %d \n",(uint8_t)temp_float);
			Sound_RS485_Play((uint8_t)temp_float);
			return len;	//throw all buffer when match
		}

		if(Extract_Keyword("volume:",&temp_float, rx_data))
		{
			printf("set volume %d \n",(uint8_t)temp_float);
			Sound_RS485_Volume((uint8_t)temp_float);
			return len;	//throw all buffer when match
		}

		if(Extract_Keyword("calibrate:",&temp_float, rx_data))
		{
			printf("encoder calibrate zero %d \n",(uint8_t)temp_float);
			Encoder_Write_Calibrate();
			return len;	//throw all buffer when match
		}
		if(Extract_Keyword("repeat:",&temp_float, rx_data))
		{
			printf("set repeat times %d \n",(uint8_t)temp_float);
			Task_Set_Repeat((uint8_t)temp_float);
			return len;	//throw all buffer when match
		}
		if(Extract_Keyword("pos_limit:",&temp_float, rx_data))
		{
			printf("set position limiter %d \n",(uint8_t)temp_float);
			Motor_Set_Position_Limiter((uint8_t)temp_float);
			return len;	//throw all buffer when match
		}
		if(Extract_Keyword("actuator_debug:",&temp_float, rx_data))
		{
			printf("set actuator_debug %d \n",(uint8_t)temp_float);
			Actuator_Set_Debug((uint8_t)temp_float);
			return len;	//throw all buffer when match
		}

		if(Extract_Keyword("run:",&temp_float, rx_data))
		{
			if(temp_float==0)
			{
				printf("uart repeat pause \n");
				Task_Repeat_Pause();
			}
			else if(Debug_Estop_Ok())
			{
				printf("uart repeat run \n");
				Task_Repeat();
			}
			else
				printf("uart run refused: estop \n");
			return len;
		}

		if(Extract_Keyword("home:",&temp_float, rx_data))
		{
			if(temp_float==0)
			{
				printf("uart home stop \n");
				Task_Move_Stop();
			}
			else if(Debug_Estop_Ok())
			{
				printf("uart move home \n");
				Task_Move_Home();
			}
			else
				printf("uart home refused: estop \n");
			return len;
		}

		if(Extract_Keyword("up:",&temp_float, rx_data))
		{
			if(temp_float==0)
				Task_Move_Stop();
			else if(Debug_Estop_Ok())
				Task_Move_Up();
			else
				printf("uart up refused: estop \n");
			return len;
		}

		if(Extract_Keyword("down:",&temp_float, rx_data))
		{
			if(temp_float==0)
				Task_Move_Stop();
			else if(Debug_Estop_Ok())
				Task_Move_Down();
			else
				printf("uart down refused: estop \n");
			return len;
		}

		if(Extract_Keyword("wpclear:",&temp_float, rx_data))
		{
			printf("uart clear waypoint \n");
			Task_Clear_Waypoint();
			return len;
		}

		{
			int vals[4];
			if(Extract_Ints("wp:", rx_data, len, vals, 4))
			{
				printf("uart push waypoint speed=%d v=%d h=%d t=%d \n", vals[0], vals[1], vals[2], vals[3]);
				Task_Push_Waypoint((uint8_t)vals[0], (uint16_t)vals[1], (uint16_t)vals[2], (uint16_t)vals[3]);
				return len;
			}
			if(Extract_Ints("speed:", rx_data, len, vals, 2))
			{
				printf("uart set speed up=%d down=%d \n", vals[0], vals[1]);
				Task_Set_Speed((uint8_t)vals[0], (uint8_t)vals[1]);
				return len;
			}
			if(Extract_Ints("repeat:", rx_data, len, vals, 1))
			{
				printf("uart set repeat=%d \n", vals[0]);
				Task_Set_Repeat((uint8_t)vals[0]);
				return len;
			}
			if(Extract_Ints("seg:", rx_data, len, vals, 4))
			{
				if(Debug_Estop_Ok())
				{
					printf("uart segment v=%d h=%d t=%d speed=%d \n", vals[0], vals[1], vals[2], vals[3]);
					Actuator_Set_Total_Speed((float)vals[3]/100.0f);
					ActuatorSystem_SetTarget((uint16_t)vals[0], (uint16_t)vals[1], (uint16_t)vals[2]);
				}
				else
					printf("uart segment refused: estop \n");
				return len;
			}
			/* TEMP (Phase 2 step 6, user decision 5): fault-injection hook
			   for Phase 3 L2 negative controls. glitch:<axis>,<count>,<value>
			   (axis 0=V 1=H 2=T) replaces that axis' RAW encoder input with
			   <value> for <count> Update ticks; glitch:off disarms. Check
			   glitch:off FIRST -- strtol fails on "off". Removed in Phase 4. */
			if(len>=10 && memcmp(rx_data,"glitch:off",10)==0)
			{
				Actuator_Glitch_Disarm();
				return len;
			}
			{
				int gvals[3];
				if(Extract_Ints("glitch:", rx_data, len, gvals, 3))
				{
					Actuator_Glitch_Arm((uint8_t)gvals[0], (uint16_t)gvals[1], (uint16_t)gvals[2]);
					return len;
				}
			}
			/* TEMP (L2 I10/I11 software stall simulation):
			   freeze:<axis>,<count>,<burst_at>,<burst_count> freezes
			   RAW input at the captured true value; freeze:off
			   disarms. Check freeze:off FIRST. Removed in Phase 4. */
			if(len>=10 && memcmp(rx_data,"freeze:off",10)==0)
			{
				Actuator_Freeze_Disarm();
				return len;
			}
			{
				int fvals[4];
				if(Extract_Ints("freeze:", rx_data, len, fvals, 4))
				{
					Actuator_Freeze_Arm((uint8_t)fvals[0], (uint16_t)fvals[1], (uint16_t)fvals[2], (uint16_t)fvals[3]);
					return len;
				}
			}
		}

	//	if(Extract_Keyword("buz:",&temp_float, rx_data))
	//	{
	//		printf("set buzzer %d \n",(int8_t)temp_float);
	//		GPIO_Set_Buzzer((uint8_t)temp_float);
	//		return len;	//throw all buffer when match
	//	}
	//	if(Extract_Keyword("pwr:",&temp_float, rx_data))
	//	{
	//		printf("trigger power switch %d \n",(int8_t)temp_float);
	//		GPIO_Trigger_Power_Switch();
	//		return len;	//throw all buffer when match
	//	}
	//
		if(Extract_Keyword("vkp:",&temp_float, rx_data))
		{
			printf("set vertical kp %.1f \n",temp_float);
			Set_vkp(temp_float);
		}

		if(Extract_Keyword("vki:",&temp_float, rx_data))
		{
			printf("set vertical ki %.1f \n",temp_float);
			Set_vki(temp_float);
		}

		if(Extract_Keyword("vkd:",&temp_float, rx_data))
		{
			printf("set vertical kd %.1f \n",temp_float);
			Set_vkd(temp_float);
		}
		if(Extract_Keyword("pid:",&temp_float, rx_data))
		{
			Show_PID();
		}
	//	if(Extract_Keyword("job:",&temp_float, rx_data))
	//	{
	//		Task_Load_Job();
	//	}
	}
	return 0;
}

unsigned char Extract_Keyword(const char *keyword, float*data, uint8_t *rx_data)
{
uint8_t i;
size_t len = strlen(keyword);
float temp_float;
	for(i=0; i<len; i++)
	{
		if(rx_data[i]!=keyword[i])
			break;
	}
	if(i>=len)	//all header matched
	{
		temp_float=atof((char*)&rx_data[i]);
		if((temp_float==0)&&((rx_data[i]!='0')))	//handle atof return 0 when convert fail.
			return 0;
		//temp_float=round(temp_float * 1e5) / 1e5;	//limit 5 decimal places
		*data=temp_float;
		return 1;
	}
	return 0;
}

int __io_putchar(int ch) {
	//Normal Mode
	HAL_UART_Transmit(&Debug_Tx, (uint8_t*)&ch, 1, 0xffff);
    return ch;
}

int _write(int file, char *ptr, int len)
{
	int DataIdx;
	for (DataIdx = 0; DataIdx< len; DataIdx++)
	{
		__io_putchar(*ptr++);
	}
	return len;
}

