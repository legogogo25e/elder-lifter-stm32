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

	if(Extract_Keyword("faultack:",&temp_float, rx_data))
	{
		/* Sec.51: FAULT confirm is a separate event from RUN;
		   it only unlocks and never starts motion. */
		if(temp_float==1)
			printf("uart faultack %d \n", Actuator_Fault_Acknowledge());
		return len;
	}

	if(Debug_Enable!=0)
	{
		if(Extract_Keyword("fresh:",&temp_float, rx_data)) /* Sec.53 */
		{
			Actuator_Fresh_Set((int)temp_float);
			return len;
		}

		{ int zoff[3]; /* Sec.53.6 zero-offset restore */
		if(Extract_Ints("zoff:", rx_data, len, zoff, 3))
		{
			encoder.Zero_Offset[0]=(uint16_t)zoff[0];
			encoder.Zero_Offset[1]=(uint16_t)zoff[1];
			encoder.Zero_Offset[2]=(uint16_t)zoff[2];
			Write_Lifter_Setting();
			printf("zoff restored %d %d %d\n", zoff[0], zoff[1], zoff[2]);
			return len;
		} }

		if(Extract_Keyword("pollrev:",&temp_float, rx_data)) /* TEMP diag 2026-12-10 */
		{
			Encoder_Set_Poll_Reverse((uint8_t)temp_float);
			return len;
		}

		if(Extract_Keyword("pollonly:",&temp_float, rx_data)) /* TEMP diag 2026-12-10 */
		{
			Encoder_Set_Poll_Only((uint8_t)temp_float);
			return len;
		}

		if(Extract_Keyword("encoder:",&temp_float, rx_data))
		{
			printf("get encoder \n");
			Encoder_Show_Value();
			return len;	//throw all buffer when match
		}

		if(Extract_Keyword("til:",&temp_float, rx_data))
		{
			printf("set tile motor %d \n",(int8_t)temp_float);
			Actuator_Manual_Output(TILT_MOTOR, (int8_t)temp_float);
			return len;	//throw all buffer when match
		}
		if(Extract_Keyword("ver:",&temp_float, rx_data))
		{
			printf("set vertical motor %d \n",(int8_t)temp_float);
			Actuator_Manual_Output(VER_MOTOR, (int8_t)temp_float);
			return len;	//throw all buffer when match
		}
		if(Extract_Keyword("hor:",&temp_float, rx_data))
		{
			printf("set horizontal motor %d \n",(int8_t)temp_float);
			Actuator_Manual_Output(HOR_MOTOR, (int8_t)temp_float);
			return len;	//throw all buffer when match
		}
		if(Extract_Keyword("lat:",&temp_float, rx_data))
		{
			printf("set latch motor %d \n",(int8_t)temp_float);
			Actuator_Manual_Output(LATCH_MOTOR, (int8_t)temp_float);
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
		}

	//	if(Extract_Keyword("buz:",&temp_float, rx_data))
	//	{
	//		printf("set buzzer %d \n",(int8_t)temp_float);
	//		GPIO_Set_Buzzer((uint8_t)temp_float);
	//		return len;	//throw all buffer when match
	//	}
		if((len>=4)&&(strncmp((char*)rx_data,"pwr:",4)==0))
		{
			/* Restored 2026-12-11 (Refs #4): immediate power off.
			   Bare "pwr:" must work, so prefix-match instead of
			   Extract_Keyword (which needs a digit after ':').
			   Safety gate: refuse while moving or while any motor
			   output is nonzero; print the reason, trigger nothing. */
			if(ActuatorSystem_GetState()==SYSTEM_MOVING)
			{
				printf("pwr refused: moving \n");
				return len;
			}
			if((Motor_Get_Output(VER_MOTOR)!=0)||(Motor_Get_Output(HOR_MOTOR)!=0)||(Motor_Get_Output(TILT_MOTOR)!=0)||(Motor_Get_Output(LATCH_MOTOR)!=0))
			{
				printf("pwr refused: output nonzero \n");
				return len;
			}
			printf("trigger power switch \n");
			printf("Lifter power off\n");
			GPIO_Trigger_Power_Switch();
			return len;	//throw all buffer when match
		}
		if((len>=7)&&(strncmp((char*)rx_data,"vff_up?",7)==0))
		{
			printf("vff_up %.3f \n", Actuator_Get_Vff_Up());
			return len;
		}
		if(Extract_Keyword("vff_up:",&temp_float, rx_data))
		{
			Actuator_Set_Vff_Up(temp_float);
			printf("set vff_up %.3f \n", Actuator_Get_Vff_Up());
			return len;
		}
		if((len>=9)&&(strncmp((char*)rx_data,"vff_down?",9)==0))
		{
			printf("vff_down %.3f \n", Actuator_Get_Vff_Down());
			return len;
		}
		if(Extract_Keyword("vff_down:",&temp_float, rx_data))
		{
			Actuator_Set_Vff_Down(temp_float);
			printf("set vff_down %.3f \n", Actuator_Get_Vff_Down());
			return len;
		}
		if((len>=6)&&(strncmp((char*)rx_data,"tslew?",6)==0))
		{
			printf("tslew %.1f \n", Actuator_Get_Tslew());
			return len;
		}
		if(Extract_Keyword("tslew:",&temp_float, rx_data))
		{
			Actuator_Set_Tslew(temp_float);
			printf("set tslew %.1f \n", Actuator_Get_Tslew());
			return len;
		}
		if((len>=7)&&(strncmp((char*)rx_data,"destep?",7)==0))
		{
			printf("destep %.3f \n", Actuator_Get_Destep());
			return len;
		}
		if(Extract_Keyword("destep:",&temp_float, rx_data))
		{
			Actuator_Set_Destep(temp_float);
			printf("set destep %.3f \n", Actuator_Get_Destep());
			return len;
		}
		if((len>=6)&&(strncmp((char*)rx_data,"outlp?",6)==0))
		{
			printf("outlp %.3f \n", Actuator_Get_Outlp());
			return len;
		}
		if(Extract_Keyword("outlp:",&temp_float, rx_data))
		{
			Actuator_Set_Outlp(temp_float);
			printf("set outlp %.3f \n", Actuator_Get_Outlp());
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"tcut?",5)==0))
		{
			printf("tcut %.0f \n", Actuator_Get_Tcut());
			return len;
		}
		if(Extract_Keyword("tcut:",&temp_float, rx_data))
		{
			Actuator_Set_Tcut(temp_float);
			printf("set tcut %.0f \n", Actuator_Get_Tcut());
			return len;
		}
		if((len>=7)&&(strncmp((char*)rx_data,"tff_up?",7)==0))
		{
			printf("tff_up %.3f \n", Actuator_Get_Tff_Up());
			return len;
		}
		if(Extract_Keyword("tff_up:",&temp_float, rx_data))
		{
			Actuator_Set_Tff_Up(temp_float);
			printf("set tff_up %.3f \n", Actuator_Get_Tff_Up());
			return len;
		}
		if((len>=9)&&(strncmp((char*)rx_data,"tff_down?",9)==0))
		{
			printf("tff_down %.3f \n", Actuator_Get_Tff_Down());
			return len;
		}
		if(Extract_Keyword("tff_down:",&temp_float, rx_data))
		{
			Actuator_Set_Tff_Down(temp_float);
			printf("set tff_down %.3f \n", Actuator_Get_Tff_Down());
			return len;
		}
		if((len>=7)&&(strncmp((char*)rx_data,"vscale?",7)==0))
		{
			printf("voltage_scale %.3f \n", Actuator_Get_Voltage_Scale());
			return len;
		}
		if(Extract_Keyword("vscale:",&temp_float, rx_data))
		{
			/* voltage_scale (spec 2026-12-11 §2.5): startup-window
			   feedforward scale, default 1.0, setter clamps
			   0.85-1.20. Tuning changes only this value, never the
			   formula. Stage 0 passive data collection keeps it 1.0. */
			Actuator_Set_Voltage_Scale(temp_float);
			printf("set voltage_scale %.3f \n", Actuator_Get_Voltage_Scale());
			return len;
		}
		/* Per-axis velocity-PI gains (spec Sec.22, 2026-12-14):
		   kp_v:/ki_v: = V, kp_h:/ki_h: = H, kp_t:/ki_t: = T;
		   kp_all:/ki_all: broadcast writes all three axes.
		   Old kpv:/kiv: abolished (kp_v now means V-axis Kp).
		   Per-axis prefixes match before broadcast. Defaults
		   all 0.0 (neutral), setters clamp 0-0.5, RAW units
		   Kp duty/(counts/s), Ki duty/(counts/s*s). */
		if((len>=5)&&(strncmp((char*)rx_data,"kp_v?",5)==0))
		{
			printf("kp_v %.4f \n", Actuator_Get_Kp_Axis(AXIS_V));
			return len;
		}
		if(Extract_Keyword("kp_v:",&temp_float, rx_data))
		{
			Actuator_Set_Kp_Axis(AXIS_V, temp_float);
			printf("set kp_v %.4f \n", Actuator_Get_Kp_Axis(AXIS_V));
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"kp_h?",5)==0))
		{
			printf("kp_h %.4f \n", Actuator_Get_Kp_Axis(AXIS_H));
			return len;
		}
		if(Extract_Keyword("kp_h:",&temp_float, rx_data))
		{
			Actuator_Set_Kp_Axis(AXIS_H, temp_float);
			printf("set kp_h %.4f \n", Actuator_Get_Kp_Axis(AXIS_H));
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"kp_t?",5)==0))
		{
			printf("kp_t %.4f \n", Actuator_Get_Kp_Axis(AXIS_T));
			return len;
		}
		if(Extract_Keyword("kp_t:",&temp_float, rx_data))
		{
			Actuator_Set_Kp_Axis(AXIS_T, temp_float);
			printf("set kp_t %.4f \n", Actuator_Get_Kp_Axis(AXIS_T));
			return len;
		}
		if((len>=7)&&(strncmp((char*)rx_data,"kp_all?",7)==0))
		{
			printf("kp_v=%.4f kp_h=%.4f kp_t=%.4f \n", Actuator_Get_Kp_Axis(AXIS_V), Actuator_Get_Kp_Axis(AXIS_H), Actuator_Get_Kp_Axis(AXIS_T));
			return len;
		}
		if(Extract_Keyword("kp_all:",&temp_float, rx_data))
		{
			/* kp_all broadcast (Sec.22): writes V/H/T; neutral 0.0, NOT 1.0. */
			Actuator_Set_Kp_All(temp_float);
			printf("set kp_v=%.4f kp_h=%.4f kp_t=%.4f \n", Actuator_Get_Kp_Axis(AXIS_V), Actuator_Get_Kp_Axis(AXIS_H), Actuator_Get_Kp_Axis(AXIS_T));
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"ki_v?",5)==0))
		{
			printf("ki_v %.4f \n", Actuator_Get_Ki_Axis(AXIS_V));
			return len;
		}
		if(Extract_Keyword("ki_v:",&temp_float, rx_data))
		{
			Actuator_Set_Ki_Axis(AXIS_V, temp_float);
			printf("set ki_v %.4f \n", Actuator_Get_Ki_Axis(AXIS_V));
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"ki_h?",5)==0))
		{
			printf("ki_h %.4f \n", Actuator_Get_Ki_Axis(AXIS_H));
			return len;
		}
		if(Extract_Keyword("ki_h:",&temp_float, rx_data))
		{
			Actuator_Set_Ki_Axis(AXIS_H, temp_float);
			printf("set ki_h %.4f \n", Actuator_Get_Ki_Axis(AXIS_H));
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"ki_t?",5)==0))
		{
			printf("ki_t %.4f \n", Actuator_Get_Ki_Axis(AXIS_T));
			return len;
		}
		if(Extract_Keyword("ki_t:",&temp_float, rx_data))
		{
			Actuator_Set_Ki_Axis(AXIS_T, temp_float);
			printf("set ki_t %.4f \n", Actuator_Get_Ki_Axis(AXIS_T));
			return len;
		}
		if((len>=7)&&(strncmp((char*)rx_data,"ki_all?",7)==0))
		{
			printf("ki_v=%.4f ki_h=%.4f ki_t=%.4f \n", Actuator_Get_Ki_Axis(AXIS_V), Actuator_Get_Ki_Axis(AXIS_H), Actuator_Get_Ki_Axis(AXIS_T));
			return len;
		}
		if(Extract_Keyword("ki_all:",&temp_float, rx_data))
		{
			/* ki_all broadcast (Sec.22): writes V/H/T. */
			Actuator_Set_Ki_All(temp_float);
			printf("set ki_v=%.4f ki_h=%.4f ki_t=%.4f \n", Actuator_Get_Ki_Axis(AXIS_V), Actuator_Get_Ki_Axis(AXIS_H), Actuator_Get_Ki_Axis(AXIS_T));
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"pien?",5)==0))
		{
			printf("pi_en V=%d H=%d T=%d (mask=%d) \n", (int)((Actuator_Get_Vel_PI_En_Mask()>>0)&1), (int)((Actuator_Get_Vel_PI_En_Mask()>>1)&1), (int)((Actuator_Get_Vel_PI_En_Mask()>>2)&1), (int)Actuator_Get_Vel_PI_En_Mask());
			return len;
		}
		if(Extract_Keyword("pien:",&temp_float, rx_data))
		{
			/* pi_en mask (spec 2026-12-11 Sec. 2.6, Stage 1): per-axis
			   velocity-PI enable, bit0 V, bit1 H, bit2 T; default 2 (H
			   only), setter clamps 0-7. T stays held at 0 even if its
			   bit is set (no windowed estimate until Stage 2). */
			Actuator_Set_Vel_PI_En_Mask((uint8_t)temp_float);
			printf("set pi_en V=%d H=%d T=%d (mask=%d) \n", (int)((Actuator_Get_Vel_PI_En_Mask()>>0)&1), (int)((Actuator_Get_Vel_PI_En_Mask()>>1)&1), (int)((Actuator_Get_Vel_PI_En_Mask()>>2)&1), (int)Actuator_Get_Vel_PI_En_Mask());
			return len;
		}
		if((len>=7)&&(strncmp((char*)rx_data,"piform?",7)==0))
		{
			printf("pi_form %d (0=parallel 1=standard) \n", (int)Actuator_Get_Vel_PI_Form());
			return len;
		}
		if(Extract_Keyword("piform:",&temp_float, rx_data))
		{
			/* pi_form (spec 2026-12-11 Sec.11): 0 parallel (default),
			   1 standard ISA candidate B. Switching does not rewrite
			   the other form's gains nor reset the integrator. */
			Actuator_Set_Vel_PI_Form((uint8_t)temp_float);
			printf("set pi_form %d (0=parallel 1=standard) \n", (int)Actuator_Get_Vel_PI_Form());
			return len;
		}
		/* Per-axis standard-form gains (spec Sec.22): kpisa_v:/
		   ti_v: = V, kpisa_h:/ti_h: = H, kpisa_t:/ti_t: = T;
		   kpisa_all:/ti_all: broadcast. Old kpisa:/piti: abolished.
		   Kp_ISA clamp 0-2.0 (1.0 real gain, NOT neutral),
		   Ti clamp 0-60 s (0 = integral off). */
		if((len>=8)&&(strncmp((char*)rx_data,"kpisa_v?",8)==0))
		{
			printf("kpisa_v %.4f \n", Actuator_Get_Kp_ISA_Axis(AXIS_V));
			return len;
		}
		if(Extract_Keyword("kpisa_v:",&temp_float, rx_data))
		{
			Actuator_Set_Kp_ISA_Axis(AXIS_V, temp_float);
			printf("set kpisa_v %.4f \n", Actuator_Get_Kp_ISA_Axis(AXIS_V));
			return len;
		}
		if((len>=8)&&(strncmp((char*)rx_data,"kpisa_h?",8)==0))
		{
			printf("kpisa_h %.4f \n", Actuator_Get_Kp_ISA_Axis(AXIS_H));
			return len;
		}
		if(Extract_Keyword("kpisa_h:",&temp_float, rx_data))
		{
			Actuator_Set_Kp_ISA_Axis(AXIS_H, temp_float);
			printf("set kpisa_h %.4f \n", Actuator_Get_Kp_ISA_Axis(AXIS_H));
			return len;
		}
		if((len>=8)&&(strncmp((char*)rx_data,"kpisa_t?",8)==0))
		{
			printf("kpisa_t %.4f \n", Actuator_Get_Kp_ISA_Axis(AXIS_T));
			return len;
		}
		if(Extract_Keyword("kpisa_t:",&temp_float, rx_data))
		{
			Actuator_Set_Kp_ISA_Axis(AXIS_T, temp_float);
			printf("set kpisa_t %.4f \n", Actuator_Get_Kp_ISA_Axis(AXIS_T));
			return len;
		}
		if((len>=10)&&(strncmp((char*)rx_data,"kpisa_all?",10)==0))
		{
			printf("kpisa_v=%.4f kpisa_h=%.4f kpisa_t=%.4f \n", Actuator_Get_Kp_ISA_Axis(AXIS_V), Actuator_Get_Kp_ISA_Axis(AXIS_H), Actuator_Get_Kp_ISA_Axis(AXIS_T));
			return len;
		}
		if(Extract_Keyword("kpisa_all:",&temp_float, rx_data))
		{
			/* kpisa_all broadcast (Sec.22): writes V/H/T; neutral is 0. */
			Actuator_Set_Kp_ISA_All(temp_float);
			printf("set kpisa_v=%.4f kpisa_h=%.4f kpisa_t=%.4f \n", Actuator_Get_Kp_ISA_Axis(AXIS_V), Actuator_Get_Kp_ISA_Axis(AXIS_H), Actuator_Get_Kp_ISA_Axis(AXIS_T));
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"ti_v?",5)==0))
		{
			printf("ti_v %.4f \n", Actuator_Get_Ti_Axis(AXIS_V));
			return len;
		}
		if(Extract_Keyword("ti_v:",&temp_float, rx_data))
		{
			Actuator_Set_Ti_Axis(AXIS_V, temp_float);
			printf("set ti_v %.4f \n", Actuator_Get_Ti_Axis(AXIS_V));
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"ti_h?",5)==0))
		{
			printf("ti_h %.4f \n", Actuator_Get_Ti_Axis(AXIS_H));
			return len;
		}
		if(Extract_Keyword("ti_h:",&temp_float, rx_data))
		{
			Actuator_Set_Ti_Axis(AXIS_H, temp_float);
			printf("set ti_h %.4f \n", Actuator_Get_Ti_Axis(AXIS_H));
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"ti_t?",5)==0))
		{
			printf("ti_t %.4f \n", Actuator_Get_Ti_Axis(AXIS_T));
			return len;
		}
		if(Extract_Keyword("ti_t:",&temp_float, rx_data))
		{
			Actuator_Set_Ti_Axis(AXIS_T, temp_float);
			printf("set ti_t %.4f \n", Actuator_Get_Ti_Axis(AXIS_T));
			return len;
		}
		if((len>=7)&&(strncmp((char*)rx_data,"ti_all?",7)==0))
		{
			printf("ti_v=%.4f ti_h=%.4f ti_t=%.4f \n", Actuator_Get_Ti_Axis(AXIS_V), Actuator_Get_Ti_Axis(AXIS_H), Actuator_Get_Ti_Axis(AXIS_T));
			return len;
		}
		if(Extract_Keyword("ti_all:",&temp_float, rx_data))
		{
			/* ti_all broadcast (Sec.22): writes V/H/T; ki=kpisa/(K_axis*ti). */
			Actuator_Set_Ti_All(temp_float);
			printf("set ti_v=%.4f ti_h=%.4f ti_t=%.4f \n", Actuator_Get_Ti_Axis(AXIS_V), Actuator_Get_Ti_Axis(AXIS_H), Actuator_Get_Ti_Axis(AXIS_T));
			return len;
		}
		if((len>=6)&&(strncmp((char*)rx_data,"htrim?",6)==0))
		{
			printf("lead_trim_h %.0f \n", Actuator_Get_Lead_Trim_H());
			return len;
		}
		if(Extract_Keyword("htrim:",&temp_float, rx_data))
		{
			/* lead_trim_h (spec 2026-12-11 Sec.16): additive H lead
			   shift ms, default 0, setter clamps -200..800. */
			Actuator_Set_Lead_Trim_H(temp_float);
			printf("set lead_trim_h %.0f \n", Actuator_Get_Lead_Trim_H());
			return len;
		}
		if((len>=6)&&(strncmp((char*)rx_data,"ttrim?",6)==0))
		{
			printf("lead_trim_t %.0f \n", Actuator_Get_Lead_Trim_T());
			return len;
		}
		if(Extract_Keyword("ttrim:",&temp_float, rx_data))
		{
			/* lead_trim_t (spec 2026-12-11 Sec.16): additive T lead
			   shift ms, default 0, setter clamps -200..400. */
			Actuator_Set_Lead_Trim_T(temp_float);
			printf("set lead_trim_t %.0f \n", Actuator_Get_Lead_Trim_T());
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"hadv?",5)==0))
		{
			printf("h_advance %.0f \n", Actuator_Get_H_Advance());
			return len;
		}
		if(Extract_Keyword("hadv:",&temp_float, rx_data))
		{
			/* h_advance (spec 2026-12-11 Sec.17): H reference advance
			   ms after extend, gated; default 0, setter clamps 0..800. */
			Actuator_Set_H_Advance(temp_float);
			printf("set h_advance %.0f \n", Actuator_Get_H_Advance());
			return len;
		}
		if((len>=6)&&(strncmp((char*)rx_data,"tgate?",6)==0))
		{
			printf("t_done_gate %.0f \n", Actuator_Get_T_Done_Gate());
			return len;
		}
		if(Extract_Keyword("tgate:",&temp_float, rx_data))
		{
			/* t_done_gate (spec 2026-12-11 Sec.19): T stall-done only
			   in terminal leg when 1; default 0, setter clamps 0..1. */
			Actuator_Set_T_Done_Gate(temp_float);
			printf("set t_done_gate %.0f \n", Actuator_Get_T_Done_Gate());
			return len;
		}
		if((len>=7)&&(strncmp((char*)rx_data,"tgtrim?",7)==0))
		{
			printf("tgtrim %.0f \n", Actuator_Get_T_Gated_Trim());
			return len;
		}
		if(Extract_Keyword("tgtrim:",&temp_float, rx_data))
		{
			/* tgtrim (spec 2026-12-11 Sec.33): gated T reference
			   delay ms, long-phase geometry only; default 0,
			   setter clamps -800..0. */
			Actuator_Set_T_Gated_Trim(temp_float);
			printf("set tgtrim %.0f \n", Actuator_Get_T_Gated_Trim());
			return len;
		}
		if((len>=7)&&(strncmp((char*)rx_data,"hgtrim?",7)==0))
		{
			printf("hgtrim %.0f \n", Actuator_Get_H_Gated_Trim());
			return len;
		}
		if(Extract_Keyword("hgtrim:",&temp_float, rx_data))
		{
			/* hgtrim (spec 2026-12-11 Sec.34): gated H reference
			   delay ms, long-phase geometry only; default 0,
			   setter clamps -800..0. */
			Actuator_Set_H_Gated_Trim(temp_float);
			printf("set hgtrim %.0f \n", Actuator_Get_H_Gated_Trim());
			return len;
		}
		if((len>=8)&&(strncmp((char*)rx_data,"tcutrem?",8)==0))
		{
			printf("tcutrem %.0f \n", Actuator_Get_T_Cut_Rem());
			return len;
		}
		if(Extract_Keyword("tcutrem:",&temp_float, rx_data))
		{
			/* tcutrem (spec 2026-12-14 Sec.36): gated fixed-rem
			   T terminal cut counts, long-phase geometry only;
			   default 0=off, setter clamps 0..8. */
			Actuator_Set_T_Cut_Rem(temp_float);
			printf("set tcutrem %.0f \n", Actuator_Get_T_Cut_Rem());
			return len;
		}
		if((len>=10)&&(strncmp((char*)rx_data,"vdownbias?",10)==0))
		{
			printf("vdownbias %.0f \n", Actuator_Get_V_Down_Bias());
			return len;
		}
		if(Extract_Keyword("vdownbias:",&temp_float, rx_data))
		{
			/* vdownbias (spec Sec.37): gated short-dv V-down
			   terminal eligibility + cut bias counts;
			   default 0=off, setter clamps 0..120. */
			Actuator_Set_V_Down_Bias(temp_float);
			printf("set vdownbias %.0f \n", Actuator_Get_V_Down_Bias());
			return len;
		}
		if((len>=10)&&(strncmp((char*)rx_data,"vdownmech?",10)==0))
		{
			printf("vdownmech %.0f \n", Actuator_Get_V_Down_Mech());
			return len;
		}
		if(Extract_Keyword("vdownmech:",&temp_float, rx_data))
		{
			/* vdownmech (spec Sec.40): vdownbias gate selector,
			   0=dv<6000 cliff gate, 1=mechanism gate
			   (final-leg delta>=-100); setter clamps 0..1. */
			Actuator_Set_V_Down_Mech(temp_float);
			printf("set vdownmech %.0f \n", Actuator_Get_V_Down_Mech());
			return len;
		}
		if((len>=9)&&(strncmp((char*)rx_data,"hdelaydn?",9)==0))
		{
			printf("hdelaydn %.2f \n", Actuator_Get_H_Delay_Dn());
			return len;
		}
		if(Extract_Keyword("hdelaydn:",&temp_float, rx_data))
		{
			/* hdelaydn (spec Sec.41 Step 2): continuous hdelay
			   down-slope multiplier; setter clamps 0.5..2.0. */
			Actuator_Set_H_Delay_Dn(temp_float);
			printf("set hdelaydn %.2f \n", Actuator_Get_H_Delay_Dn());
			return len;
		}
		if((len>=10)&&(strncmp((char*)rx_data,"trimscale?",10)==0))
		{
			printf("trimscale %.0f \n", Actuator_Get_Trim_Scale());
			return len;
		}
		if(Extract_Keyword("trimscale:",&temp_float, rx_data))
		{
			/* trimscale (spec Sec.42): axis_trim dose scaling
			   selector, 0=fixed dose, 1=f, 2=f*f; clamp 0..2. */
			Actuator_Set_Trim_Scale(temp_float);
			printf("set trimscale %.0f \n", Actuator_Get_Trim_Scale());
			return len;
		}
		if((len>=8)&&(strncmp((char*)rx_data,"segplan?",8)==0))
		{
			printf("segplan %.0f \n", Actuator_Get_Seg_Plan());
			return len;
		}
		if(Extract_Keyword("segplan:",&temp_float, rx_data))
		{
			/* segplan (spec Sec.43): segment planner selector,
			   0=polyline, 1=segment, 2=segment+H/T early; clamp 0..2. */
			Actuator_Set_Seg_Plan(temp_float);
			printf("set segplan %.0f \n", Actuator_Get_Seg_Plan());
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"happ?",5)==0))
		{
			printf("happ %.0f \n", Actuator_Get_H_App());
			return len;
		}
		if(Extract_Keyword("happ:",&temp_float, rx_data))
		{
			/* happ (spec Sec.45): H approach cap selector,
			   0=current, 1/2=lifted; clamp 0..2. */
			Actuator_Set_H_App(temp_float);
			printf("set happ %.0f \n", Actuator_Get_H_App());
			return len;
		}
		if((len>=5)&&(strncmp((char*)rx_data,"vdec?",5)==0))
		{
			printf("vdec %.0f \n", Actuator_Get_V_Dec());
			return len;
		}
		if(Extract_Keyword("vdec:",&temp_float, rx_data))
		{
			/* vdec (spec Sec.59): V delay decouple selector,
			   0=current, 1=seg-transition boost + creep floor. */
			Actuator_Set_V_Dec(temp_float);
			printf("set vdec %.0f \n", Actuator_Get_V_Dec());
			return len;
		}
		if((len>=7)&&(strncmp((char*)rx_data,"hfloor?",7)==0))
		{
			printf("hfloor %.0f \n", Actuator_Get_H_Floor());
			return len;
		}
		if(Extract_Keyword("hfloor:",&temp_float, rx_data))
		{
			/* hfloor (spec Sec.50): H loaded stall floor,
			   0=current, else stall-latched duty floor; clamp 0..40. */
			Actuator_Set_H_Floor(temp_float);
			printf("set hfloor %.0f \n", Actuator_Get_H_Floor());
			return len;
		}
		if((len>=11)&&(strncmp((char*)rx_data,"hdelaycont?",11)==0))
		{
			printf("hdelaycont %.0f \n", Actuator_Get_H_Delay_Cont());
			return len;
		}
		if(Extract_Keyword("hdelaycont:",&temp_float, rx_data))
		{
			/* hdelaycont (spec Sec.41): hdelay dose selector,
			   0=Sec.38 cliff gate, 1=continuous geometry/speed
			   scaling; setter clamps 0..1. */
			Actuator_Set_H_Delay_Cont(temp_float);
			printf("set hdelaycont %.0f \n", Actuator_Get_H_Delay_Cont());
			return len;
		}
		if((len>=7)&&(strncmp((char*)rx_data,"hdelay?",7)==0))
		{
			printf("hdelay %.0f \n", Actuator_Get_H_Delay());
			return len;
		}
		if(Extract_Keyword("hdelay:",&temp_float, rx_data))
		{
			/* hdelay (spec Sec.38): gated H reference delay ms,
			   mid-dv long-H-path >=50% class only; default 0=off,
			   setter clamps -600..0. */
			Actuator_Set_H_Delay(temp_float);
			printf("set hdelay %.0f \n", Actuator_Get_H_Delay());
			return len;
		}
		if((len>=7)&&(strncmp((char*)rx_data,"tdelay?",7)==0))
		{
			printf("tdelay %.0f \n", Actuator_Get_T_Delay());
			return len;
		}
		if(Extract_Keyword("tdelay:",&temp_float, rx_data))
		{
			/* tdelay (spec Sec.39): speed/geometry-gated T
			   reference delay ms, V-up >50% class only;
			   default 0=off, setter clamps -900..0. */
			Actuator_Set_T_Delay(temp_float);
			printf("set tdelay %.0f \n", Actuator_Get_T_Delay());
			return len;
		}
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
			printf("pi_en V=%d H=%d T=%d (mask=%d)\n", (int)((Actuator_Get_Vel_PI_En_Mask()>>0)&1), (int)((Actuator_Get_Vel_PI_En_Mask()>>1)&1), (int)((Actuator_Get_Vel_PI_En_Mask()>>2)&1), (int)Actuator_Get_Vel_PI_En_Mask());
			printf("pi_form %d (0=parallel 1=standard)\n", (int)Actuator_Get_Vel_PI_Form());
			printf("kpisa_v=%.4f ti_v=%.4f kpisa_h=%.4f ti_h=%.4f kpisa_t=%.4f ti_t=%.4f\n", Actuator_Get_Kp_ISA_Axis(AXIS_V), Actuator_Get_Ti_Axis(AXIS_V), Actuator_Get_Kp_ISA_Axis(AXIS_H), Actuator_Get_Ti_Axis(AXIS_H), Actuator_Get_Kp_ISA_Axis(AXIS_T), Actuator_Get_Ti_Axis(AXIS_T));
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

