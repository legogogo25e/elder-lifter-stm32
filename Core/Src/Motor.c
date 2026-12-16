// Includes ------------------------------------------------------------------
#include "main.h"
#include "Lifter_Main.h"
#include "Motor.h"
#include "Encoder.h"
#include "Actuator_Control.h"

// Definition ---------------------------------------------------------


#define PWM1_PORT	GPIOA
#define PWM1_D1_PIN	GPIO_PIN_5
#define PWM1_D2_PIN	GPIO_PIN_4

#define PWM2_PORT	GPIOB
#define PWM2_D1_PIN	GPIO_PIN_13
#define PWM2_D2_PIN	GPIO_PIN_12

#define PWM3_PORT	GPIOC
#define PWM3_D1_PIN	GPIO_PIN_13
#define PWM3_D2_PIN	GPIO_PIN_13
#define PWM3_DIR_PIN	GPIO_PIN_13

#define PWM4_PORT	GPIOC
#define PWM4_D1_PIN	GPIO_PIN_14
#define PWM4_D2_PIN	GPIO_PIN_14
#define PWM4_DIR_PIN	GPIO_PIN_14

#define MAX_PWM_DUTY 95
/* Per-motor minimum start duty (empty-load calibration 2026-12-04,
 * TF segment 1162). Loaded thresholds may be higher; tune per motor. */
#define MIN_PWM_DUTY_VER 10
#define MIN_PWM_DUTY_HOR 15
#define MIN_PWM_DUTY_TILT 20
#define MIN_PWM_DUTY_LATCH 30

static uint16_t Motor_Min_Duty(uint8_t motor_id)
{
	switch(motor_id)
	{
	case 1: return MIN_PWM_DUTY_VER;
	case 2: return MIN_PWM_DUTY_HOR;
	case 3: return MIN_PWM_DUTY_TILT;
	case 4: return MIN_PWM_DUTY_LATCH;
	default: return 30;
	}
}

#define MOTOR_TIMEOUT_MS	1000

// Variables ---------------------------------------------------------

bool Motor_debug;
uint32_t Motor_timer;
uint8_t Motor_Position_Limiter_Enable;

typedef struct {
	uint32_t run_timer;
	int8_t pwm1;
	int8_t pwm2;
	int8_t pwm3;
	int8_t pwm4;
	uint16_t max_position1;
	uint16_t min_position1;
	uint16_t max_position2;
	uint16_t min_position2;
	uint16_t max_position4;
	uint16_t min_position4;


} Motor_Typedef;

Motor_Typedef motor;

// Subroutine -----------------------------------------------------


// Code -----------------------------------------------------------
void Motor_Init(void)
{
	Motor_debug=0;
	Motor_timer=0;
	Motor_Set_Position_Limiter(1);

	motor.max_position1 = 369;	//tilt, measured endpoint 379 minus 10 margin
	motor.min_position1 = 75;	//0;

	motor.max_position2 = 14733;	//vertical, measured endpoint 14833 minus 100 margin
	motor.min_position2 = 0;

	motor.max_position4 = 6023;	//horizontal, measured endpoint 6053 minus 30 margin
	motor.min_position4 = 0;

	motor.run_timer = 0;

	printf("Motor_Init\n");

	HAL_TIM_PWM_Start(&htim3,TIM_CHANNEL_1);
	HAL_TIM_PWM_Start(&htim3,TIM_CHANNEL_2);
	HAL_TIM_PWM_Start(&htim3,TIM_CHANNEL_3);
	HAL_TIM_PWM_Start(&htim3,TIM_CHANNEL_4);
	Motor_Stop();

}

void Motor_Stop(void)
{
    uint32_t fr_cmd = DWT->CYCCNT; /* Sec.53 */
    uint8_t fr_p1=(TIM3->CCR1!=0), fr_p2=(TIM3->CCR2!=0), fr_p3=(TIM3->CCR3!=0), fr_p4=(TIM3->CCR4!=0);
    TIM3->CCR1 = 0;
    TIM3->CCR2 = 0;
    TIM3->CCR3 = 0;
    TIM3->CCR4 = 0;
    motor.pwm1 = 0;
    motor.pwm2 = 0;
    motor.pwm3 = 0;
    motor.pwm4 = 0;
    Fresh_Pwm_Zero(TILT_MOTOR, fr_p1, fr_cmd, 2);
    Fresh_Pwm_Zero(VER_MOTOR, fr_p2, fr_cmd, 2);
    Fresh_Pwm_Zero(LATCH_MOTOR, fr_p3, fr_cmd, 2);
    Fresh_Pwm_Zero(HOR_MOTOR, fr_p4, fr_cmd, 2);
}

void Motor_Set_Output(uint8_t motor_id, int8_t output)
{
uint8_t dir=0;
	/* Stop contract last defense (spec Sec.51): a nonzero write
	   that is not authorized (STOPPED/PAUSED/FAULT/ESTOP) is
	   clamped to 0 at the output layer, whoever the caller is. */
	if(!Actuator_Output_Authorized(motor_id, output)) output=0;
uint16_t pwm;
uint32_t fr_cmd = DWT->CYCCNT; /* Sec.53 */
uint8_t fr_prev = (motor_id==3)?(TIM3->CCR1!=0):((motor_id==1)?(TIM3->CCR2!=0):((motor_id==4)?(TIM3->CCR3!=0):(TIM3->CCR4!=0)));
	motor.run_timer	= HAL_GetTick();
	if(output>=0)
		dir=1;
	pwm = abs(output);
	if(pwm > MAX_PWM_DUTY)
		pwm = MAX_PWM_DUTY;
	{
		uint16_t min_duty = Motor_Min_Duty(motor_id);
		if((pwm < min_duty)&&(pwm!=0))
			pwm = min_duty;
	}
	switch(motor_id)
	{
	case 3:	//pwm1 //PA6 //TILT_MOTOR
	    motor.pwm1 = output;
		if(pwm == 0)	//stop
		{
			HAL_GPIO_WritePin(PWM1_PORT, PWM1_D1_PIN, GPIO_PIN_RESET);
			HAL_GPIO_WritePin(PWM1_PORT, PWM1_D2_PIN, GPIO_PIN_RESET);
		    TIM3->CCR1 = 0;	//PA6
			Fresh_Pwm_Zero(TILT_MOTOR, fr_prev, fr_cmd, 1);
		}
		else
		{
			if(dir<=0)	//forward
			{
				HAL_GPIO_WritePin(PWM1_PORT, PWM1_D1_PIN, GPIO_PIN_RESET);
				HAL_GPIO_WritePin(PWM1_PORT, PWM1_D2_PIN, GPIO_PIN_SET);
			}
			else		//backward
			{
				HAL_GPIO_WritePin(PWM1_PORT, PWM1_D1_PIN, GPIO_PIN_SET);
				HAL_GPIO_WritePin(PWM1_PORT, PWM1_D2_PIN, GPIO_PIN_RESET);
			}
		    TIM3->CCR1 = TIM3->ARR*pwm/100;	//PA6
		}
		break;
	case 1:	//pwm2 //PA7 //VER_MOTOR
	    motor.pwm2 = output;
		if(pwm == 0)	//stop
		{
			HAL_GPIO_WritePin(PWM2_PORT, PWM2_D1_PIN, GPIO_PIN_RESET);
			HAL_GPIO_WritePin(PWM2_PORT, PWM2_D2_PIN, GPIO_PIN_RESET);
			HAL_Delay(50);
		    TIM3->CCR2 = 0;	//PA7
			Fresh_Pwm_Zero(VER_MOTOR, fr_prev, fr_cmd, 1);
		}
		else
		{
			if(dir>0)	//forward
			{
				HAL_GPIO_WritePin(PWM2_PORT, PWM2_D1_PIN, GPIO_PIN_RESET);
				HAL_GPIO_WritePin(PWM2_PORT, PWM2_D2_PIN, GPIO_PIN_SET);

			}
			else		//backward
			{
				HAL_GPIO_WritePin(PWM2_PORT, PWM2_D1_PIN, GPIO_PIN_SET);
				HAL_GPIO_WritePin(PWM2_PORT, PWM2_D2_PIN, GPIO_PIN_RESET);
			}
		    TIM3->CCR2 = TIM3->ARR*pwm/100;	//PA7
		}
		break;
	case 4:	//pwm3  //PB0  //LATCH_MOTOR
	    motor.pwm3 = output;
		if(pwm == 0)	//stop
		{
//			HAL_GPIO_WritePin(PWM3_PORT, PWM3_D1_PIN, GPIO_PIN_RESET);
//			HAL_GPIO_WritePin(PWM3_PORT, PWM3_D2_PIN, GPIO_PIN_RESET);
		    TIM3->CCR3 = 0;	//PB0
			Fresh_Pwm_Zero(LATCH_MOTOR, fr_prev, fr_cmd, 1);
		}
		else
		{
			if(dir>0)	//forward
			{
//				HAL_GPIO_WritePin(PWM3_PORT, PWM3_D1_PIN, GPIO_PIN_SET);
//				HAL_GPIO_WritePin(PWM3_PORT, PWM3_D2_PIN, GPIO_PIN_RESET);
				HAL_GPIO_WritePin(PWM3_PORT, PWM3_DIR_PIN, GPIO_PIN_RESET);
			}
			else		//backward
			{
//				HAL_GPIO_WritePin(PWM3_PORT, PWM3_D1_PIN, GPIO_PIN_RESET);
//				HAL_GPIO_WritePin(PWM3_PORT, PWM3_D2_PIN, GPIO_PIN_SET);
				HAL_GPIO_WritePin(PWM3_PORT, PWM3_DIR_PIN, GPIO_PIN_SET);
			}
		    TIM3->CCR3 = TIM3->ARR*pwm/100;	//PB0
		}
		break;
	case 2:	//pwm4	//PB1	//HOR_MOTOR
	    motor.pwm4 = output;
		if(pwm == 0)	//stop
		{
//			HAL_GPIO_WritePin(PWM4_PORT, PWM4_D1_PIN, GPIO_PIN_RESET);
//			HAL_GPIO_WritePin(PWM4_PORT, PWM4_D2_PIN, GPIO_PIN_RESET);
		    TIM3->CCR4 = 0;	//PB1
			Fresh_Pwm_Zero(HOR_MOTOR, fr_prev, fr_cmd, 1);
		}
		else
		{
			if(dir<=0)	//forward
			{
//				HAL_GPIO_WritePin(PWM4_PORT, PWM4_D1_PIN, GPIO_PIN_SET);
//				HAL_GPIO_WritePin(PWM4_PORT, PWM4_D2_PIN, GPIO_PIN_RESET);
				HAL_GPIO_WritePin(PWM4_PORT, PWM4_DIR_PIN, GPIO_PIN_SET);
			}
			else		//backward
			{
//				HAL_GPIO_WritePin(PWM4_PORT, PWM4_D1_PIN, GPIO_PIN_RESET);
//				HAL_GPIO_WritePin(PWM4_PORT, PWM4_D2_PIN, GPIO_PIN_SET);
				HAL_GPIO_WritePin(PWM4_PORT, PWM4_DIR_PIN, GPIO_PIN_RESET);
			}
		    TIM3->CCR4 = TIM3->ARR*pwm/100;	//PB1
		}
		break;
	default:
		break;

	}

}

/* Read-only getter for the pwr: safety gate (2026-12-11): returns the
   last commanded output for one motor id (1 VER / 2 HOR / 3 TILT /
   4 LATCH); unknown id returns 0. No write path touched. */
int8_t Motor_Get_Output(uint8_t motor_id)
{
	switch(motor_id)
	{
	case 1:	//VER_MOTOR -> pwm2
		return motor.pwm2;
	case 2:	//HOR_MOTOR -> pwm4
		return motor.pwm4;
	case 3:	//TILT_MOTOR -> pwm1
		return motor.pwm1;
	case 4:	//LATCH_MOTOR -> pwm3
		return motor.pwm3;
	default:
		return 0;
	}
}

void Motor_PWM_output(uint16_t pwm1, uint16_t pwm2, uint16_t pwm3, uint16_t pwm4)
{
    /* Sec.51: direct PWM API gated per channel (CCR1=TILT,
       CCR2=VER, CCR3=LATCH, CCR4=HOR); unauthorized -> 0. */
    if(!Actuator_Output_Authorized(TILT_MOTOR, pwm1?1:0)) pwm1=0;
    if(!Actuator_Output_Authorized(VER_MOTOR, pwm2?1:0)) pwm2=0;
    if(!Actuator_Output_Authorized(LATCH_MOTOR, pwm3?1:0)) pwm3=0;
    if(!Actuator_Output_Authorized(HOR_MOTOR, pwm4?1:0)) pwm4=0;
    { uint32_t fr_cmd=DWT->CYCCNT;
      uint8_t q1=(TIM3->CCR1!=0),q2=(TIM3->CCR2!=0),q3=(TIM3->CCR3!=0),q4=(TIM3->CCR4!=0);
    TIM3->CCR1 = TIM3->ARR*pwm1/100;
    TIM3->CCR2 = TIM3->ARR*pwm2/100;
    TIM3->CCR3 = TIM3->ARR*pwm3/100;
    TIM3->CCR4 = TIM3->ARR*pwm4/100;
    if(pwm1==0) Fresh_Pwm_Zero(TILT_MOTOR,q1,fr_cmd,3);
    if(pwm2==0) Fresh_Pwm_Zero(VER_MOTOR,q2,fr_cmd,3);
    if(pwm3==0) Fresh_Pwm_Zero(LATCH_MOTOR,q3,fr_cmd,3);
    if(pwm4==0) Fresh_Pwm_Zero(HOR_MOTOR,q4,fr_cmd,3); }
}

void Motor_Position_Limiter(void)
{
uint16_t position;
	if(Motor_Position_Limiter_Enable !=0)
	{
		position = Encoder_Read(TILT_MOTOR);
		if(((motor.pwm1 > 0) && (position >= motor.max_position1)) || ((motor.pwm1 < 0) && (position <= motor.min_position1)))
		{
			{ uint32_t fr_cmd=DWT->CYCCNT; TIM3->CCR1 = 0;
			Fresh_Pwm_Zero(TILT_MOTOR,1,fr_cmd,4); }
			motor.pwm1 = 0;
			printf("Tilt Motor reached limit, pos=%d\n", position);
		}

		position = Encoder_Read(VER_MOTOR);
		if(((motor.pwm2 > 0) && (position >= motor.max_position2)) || ((motor.pwm2 < 0) && (position <= motor.min_position2)))
		{
			{ uint32_t fr_cmd=DWT->CYCCNT; TIM3->CCR2 = 0;
			Fresh_Pwm_Zero(VER_MOTOR,1,fr_cmd,4); }
			motor.pwm2 = 0;
			printf("Vertical Motor reached limit, pos=%d\n", position);
		}

		position = Encoder_Read(HOR_MOTOR);
		if(((motor.pwm4 > 0) && (position >= motor.max_position4)) || ((motor.pwm4 < 0) && (position <= motor.min_position4)))
		{
			{ uint32_t fr_cmd=DWT->CYCCNT; TIM3->CCR4 = 0;
			Fresh_Pwm_Zero(HOR_MOTOR,1,fr_cmd,4); }
			motor.pwm4 = 0;
			printf("Horizontal Motor reached limit, pos=%d\n", position);
		}
	}
}

void Motor_Timeout_Handler(void)
{
    if(((HAL_GetTick() - motor.run_timer) > MOTOR_TIMEOUT_MS) && (motor.run_timer!=0))
    {
    	motor.run_timer=0;
    	Motor_Stop();
    	printf("Motor_Timeout\n");
    }
}

void Motor_Set_Position_Limiter(uint8_t enable)
{
	if(enable==0)
		Motor_Position_Limiter_Enable = 0;
	else
		Motor_Position_Limiter_Enable = 1;
}
