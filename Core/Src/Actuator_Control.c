// Includes ------------------------------------------------------------------
#include "main.h"
#include "Lifter_Main.h"
#include "Actuator_Control.h"
#include "Encoder.h"
#include "Motor.h"
#include "GPIO.h"
#include "LED_RS485.h"

// Synchronized motion control (2026-12-03 redesign).
// Every segment is stop-planned: the longest-time axis is the master,
// followers share its duration. Each axis follows a trapezoid profile
// ending at its measured v30 creep speed, tracked by position PI plus
// a measured duty->speed feedforward. Terminal landing is a predictive
// power cut (limiter bypass) with a per-axis coast model; the axis then
// latches with no post-stop correction (D1: conservative landing).
// Parameters come from docs/superpowers/measurements/2026-12-03-task0-measurements.md.

#define MAX_OUTPUT 100
#define MIN_OUTPUT -100
#define MAX_VERTICAL_ACC	20
#define MAX_VERTICAL_DEC	20

#define CTRL_DT            0.1f     // nominal control period (s)
#define ENC_DT             0.15f    // encoder update interval (s)
#define PLAN_KAPPA         0.8f     // cruise margin (G1: steadier over faster)
#define KP_TRACK           1.2f     // position tracking gain (1/s)
#define KI_TRACK           0.04f    // integral gain (duty per count*s)
#define KI_CLAMP           8.0f     // integral duty clamp
#define STOP_TICKS         3        // unchanged encoder ticks = stopped
#define STALL_TICKS        40       // driven but not moving = stall (start lag can exceed 1.5 s)

typedef struct {
	uint8_t id;
	uint8_t state;
	uint16_t soft_start_counter;
    float current_position;
    float target_position;
    float target_tolerance;
    float position_error;
    float max_position;
    float min_position;
    float prev_output;
    uint16_t look_ahead_distance;

    // measured plant parameters (direction dependent)
    float vmax_pos, vmax_neg;   // cruise speed at duty 95
    float v30_pos, v30_neg;     // speed at duty 30 (start threshold)
    float coast_t_pos, coast_t_neg; // coast distance = coast_t * v (cut model)
    float coast_c_pos, coast_c_neg; // coast distance = c * v^2 (redrive prediction)
    float aim_bias;             // conservative short-side bias (counts)
    float min_duty;             // per-motor minimum duty (matches Motor.c)
    float lag_pos, lag_neg;     // start lag from rest (s)

    // segment plan
    float plan_p0;              // planned start position
    float plan_v0;              // planned start speed along dir (>=0)
    float plan_vp;              // peak speed
    float plan_ve;              // terminal speed
    float plan_a;               // accel/decel
    float plan_T;               // profile duration (after delay)
    float plan_delay;           // delayed start (followers)
    float plan_D;               // distance
    float plan_dir;             // +1 / -1
    float plan_tstop;           // reversal: time to stop before profile
    float plan_pstop;           // reversal: position where profile starts
    uint32_t seg_t0;            // segment start tick

    // runtime
    float planned_pos;
    float planned_vel;
    float vel_est;
    float vel_raw;
    float last_enc_pos;
    float pending_pos;
    uint32_t last_sample_tick;
    uint8_t pending_valid;
    uint8_t pending_count;
    float integ;
    uint8_t cut_done;
    uint8_t done;
    uint8_t enc_unchanged;
    uint8_t stall_ticks;
    uint8_t has_moved;
    uint8_t redrive_done;
    uint8_t redrive_hold;
    uint32_t t_cut;
    uint32_t t_stop;
    float final_err;
    uint32_t last_update_time;
} Actuator;

bool Actuator_debug;

static Actuator vertical_actuator;
static Actuator horizontal_actuator;
static Actuator tilt_actuator;
static SystemState current_state = SYSTEM_IDLE;
static float total_speed_factor;
static float seg_T;             // segment duration (s)
static float kp_track = KP_TRACK;

void ActuatorSystem_Init(void);
void ActuatorSystem_Update(void);
SystemState ActuatorSystem_GetState(void);
static void FinishMotion(void);
static void HandleSystemError(void);
void Actuator_Output_Limiter(Actuator* actuator, int8_t output, uint8_t mode);
static void PlanSegment(void);
static void PlanAxis(Actuator* a, float T_seg, uint8_t is_master);
static float TrapDuration(Actuator* a, float vp);
static void TrapEval(Actuator* a, float t, float* pos, float* vel);
static float FeedforwardDuty(Actuator* a, float vel);
static void CutAxis(Actuator* a);
static void UpdateAxis(Actuator* a);

// Code -----------------------------------------------------------
void Actuator_Control_Init(void)
{
	Actuator_debug = 0;
	ActuatorSystem_Init();
    current_state = SYSTEM_IDLE;
    total_speed_factor = 1;
}

void Actuator_Set_Debug(uint8_t enable)
{
	Actuator_debug = (enable != 0) ? 1 : 0;
}

void Actuator_Set_Total_Speed(float speed)
{
	if(speed>1)
		speed = 1;
	if(speed < 0)
		speed = 0.1;
	total_speed_factor = speed;
}

void Actuator_Set_Soft_Start(void)
{
    vertical_actuator.soft_start_counter = 10;
    tilt_actuator.soft_start_counter = 5;
}

void Actuator_Control_Handler(void)
{
    ActuatorSystem_Update();
}

uint8_t Actuator_Get_State(void)
{
	return current_state;
}

uint8_t Actuator_Set_Look_Ahead_Distance(uint16_t v_ahead, uint16_t h_ahead, uint16_t t_ahead)
{
	vertical_actuator.look_ahead_distance = v_ahead;
	horizontal_actuator.look_ahead_distance = h_ahead;
	tilt_actuator.look_ahead_distance = t_ahead;
	return 0;
}

uint8_t Actuator_Reach_Look_Ahead_Distance(void)
{
	if((fabsf(vertical_actuator.position_error)<vertical_actuator.look_ahead_distance) && (fabsf(horizontal_actuator.position_error)<horizontal_actuator.look_ahead_distance) && (fabsf(tilt_actuator.position_error)<tilt_actuator.look_ahead_distance))
		return 1;
	else
		return 0;
}

static float ReadPositionSensor(Actuator* actuator) {
    return (float)Encoder_Read(actuator->id);
}

static void SetActuatorSpeed(Actuator* actuator, float speed) {
    speed = fminf(fmaxf(speed, -100), 100);
    actuator->prev_output = speed;
    Motor_Set_Output(actuator->id, speed);
}

void ActuatorSystem_Init(void) {
	vertical_actuator.id = VER_MOTOR;
    vertical_actuator.max_position = 14733;
    vertical_actuator.min_position = 0;
    vertical_actuator.look_ahead_distance = 600;
    vertical_actuator.target_tolerance = 100;
    vertical_actuator.vmax_pos = 2700;  vertical_actuator.vmax_neg = 2900;
    vertical_actuator.v30_pos = 780;    vertical_actuator.v30_neg = 1100;
    vertical_actuator.coast_t_pos = 0.07f; vertical_actuator.coast_t_neg = 0.28f;
    vertical_actuator.coast_c_pos = 0.00008f; vertical_actuator.coast_c_neg = 0.0002f;
    vertical_actuator.aim_bias = 15;
    vertical_actuator.min_duty = 10;
    vertical_actuator.lag_pos = 0.6f; vertical_actuator.lag_neg = 0.3f;

    horizontal_actuator.id = HOR_MOTOR;
    horizontal_actuator.max_position = 6023;
    horizontal_actuator.min_position = 0;
    horizontal_actuator.look_ahead_distance = 100;
    horizontal_actuator.target_tolerance = 30;
    horizontal_actuator.vmax_pos = 1750; horizontal_actuator.vmax_neg = 1750;
    horizontal_actuator.v30_pos = 550;   horizontal_actuator.v30_neg = 550;
    horizontal_actuator.coast_t_pos = 0.25f; horizontal_actuator.coast_t_neg = 0.25f;
    horizontal_actuator.coast_c_pos = 0.0005f; horizontal_actuator.coast_c_neg = 0.00025f;
    horizontal_actuator.aim_bias = 20;
    horizontal_actuator.min_duty = 15;
    horizontal_actuator.lag_pos = 0.2f; horizontal_actuator.lag_neg = 0.2f;

    tilt_actuator.id = TILT_MOTOR;
    tilt_actuator.max_position = 369;
    tilt_actuator.min_position = 75;
    tilt_actuator.look_ahead_distance = 50;
    tilt_actuator.target_tolerance = 20;
    tilt_actuator.vmax_pos = 100;  tilt_actuator.vmax_neg = 60;
    tilt_actuator.v30_pos = 32;    tilt_actuator.v30_neg = 30;
    tilt_actuator.coast_t_pos = 0.12f; tilt_actuator.coast_t_neg = 0.12f;
    tilt_actuator.coast_c_pos = 0.0036f; tilt_actuator.coast_c_neg = 0.0036f;
    tilt_actuator.aim_bias = 2;
    tilt_actuator.min_duty = 20;
    tilt_actuator.lag_pos = 1.4f; tilt_actuator.lag_neg = 0.3f;
}

void ActuatorSystem_Stop(void)
{
    SetActuatorSpeed(&vertical_actuator, 0);
    SetActuatorSpeed(&horizontal_actuator, 0);
    SetActuatorSpeed(&tilt_actuator, 0);
    current_state = SYSTEM_IDLE;
    if((Lifter_Error_Debug!=0) || (Actuator_debug!=0))
    {
    	printf("stop target \n");
    }
	if((GPIO_Get_Sensor() & ESTOP_KEY)==0)
		LED_RS485_Color(LED_GREEN_COLOR,10);
}

static void StartSegment(uint16_t vertical, uint16_t horizontal, uint16_t tilt, uint8_t replan)
{
	Actuator* axes[3] = {&vertical_actuator, &horizontal_actuator, &tilt_actuator};
	float targets[3] = {(float)vertical, (float)horizontal, (float)tilt};
	uint32_t now = HAL_GetTick();
	int i;

	for(i=0;i<3;i++)
	{
		Actuator* a = axes[i];
		a->target_position = targets[i];
		if(a->target_position > a->max_position) a->target_position = a->max_position;
		if(a->target_position < a->min_position) a->target_position = a->min_position;
		a->current_position = ReadPositionSensor(a);
		a->position_error = a->target_position - a->current_position;
		if(replan && current_state==SYSTEM_MOVING && !a->done)
		{
			a->plan_p0 = a->planned_pos;
			a->plan_v0 = a->planned_vel;
		}
		else
		{
			a->plan_p0 = a->current_position;
			a->plan_v0 = 0;
		}
		a->seg_t0 = now;
		a->integ = 0;
		a->cut_done = 0;
		a->done = 0;
		a->enc_unchanged = 0;
		a->stall_ticks = 0;
		a->has_moved = 0;
		a->redrive_done = 0;
		a->pending_valid = 0;
		a->last_enc_pos = a->current_position;
		a->last_update_time = now;
		a->state = SYSTEM_MOVING;
		a->prev_output = 0;
	}

	PlanSegment();
	for(i=0;i<3;i++)
		if(axes[i]->done)
			SetActuatorSpeed(axes[i], 0);

	current_state = SYSTEM_MOVING;
    if((Lifter_Error_Debug!=0) || (Actuator_debug!=0))
    {
    	printf("set target ver:%d, hor:%d, tilt:%d, speed:%.1f\n", vertical, horizontal, tilt, total_speed_factor);
    	printf("plan T=%.2f vT=%.2f hT=%.2f tT=%.2f\n", seg_T,
    		vertical_actuator.plan_T, horizontal_actuator.plan_T, tilt_actuator.plan_T);
    }
	LED_RS485_Color(LED_YELLOW_COLOR,10);
}

void ActuatorSystem_SetTarget(uint16_t vertical, uint16_t horizontal, uint16_t tilt)
{
	StartSegment(vertical, horizontal, tilt, 0);
}

void ActuatorSystem_SetTarget_withoutInit(uint16_t vertical, uint16_t horizontal, uint16_t tilt)
{
	StartSegment(vertical, horizontal, tilt, 1);
}

void ActuatorSystem_ToggleTarget(uint16_t vertical, uint16_t horizontal, uint16_t tilt)
{
	if (current_state != SYSTEM_MOVING)
		ActuatorSystem_SetTarget(vertical, horizontal, tilt);
	else
		ActuatorSystem_Stop();
}

// Trapezoid duration for peak speed vp (v0/ve along dir, all >=0).
static float TrapDuration(Actuator* a, float vp)
{
	float v0 = a->plan_v0, ve = a->plan_ve, acc = a->plan_a, D = a->plan_D;
	float d_acc, d_dec, d_cruise;
	if(D <= 0)
		return 0;
	if(vp < ve) vp = ve;
	d_acc = (vp*vp - v0*v0) / (2*acc);
	d_dec = (vp*vp - ve*ve) / (2*acc);
	if(d_acc + d_dec <= D)
	{
		d_cruise = D - d_acc - d_dec;
		return (vp-v0)/acc + d_cruise/vp + (vp-ve)/acc;
	}
	vp = sqrtf((2*acc*D + v0*v0 + ve*ve) / 2);
	if(vp < ve)
	{
		float d1 = (ve*ve - v0*v0) / (2*acc);
		if(d1 < 0) d1 = 0;
		if(D <= d1)
			return D / ve;
		return (ve-v0)/acc + (D-d1)/ve;
	}
	return (vp-v0)/acc + (vp-ve)/acc;
}

static void PlanAxis(Actuator* a, float T_seg, uint8_t is_master)
{
	float vmax = (a->plan_dir > 0) ? a->vmax_pos : a->vmax_neg;
	float ve = (a->plan_dir > 0) ? a->v30_pos : a->v30_neg;
	float duty_pct = total_speed_factor * 100.0f;
	float vp_max;
	if(duty_pct > 95) duty_pct = 95;
	if(a->id == TILT_MOTOR)
	{
		if(a->plan_dir > 0)
			vp_max = (duty_pct <= 30) ? 32 : (duty_pct <= 50) ? 32 + (duty_pct-30)*2.9f : 90 + (duty_pct-50)*0.2f;
		else
			vp_max = (duty_pct <= 30) ? 30 : (duty_pct <= 50) ? 30 + (duty_pct-30)*1.0f : 50 + (duty_pct-50)*0.2f;
	}
	else
		vp_max = ve + (duty_pct - 30) * (vmax - ve) / 65.0f;
	vp_max *= PLAN_KAPPA;
	float vp;
	a->plan_ve = ve;
	a->plan_a = vmax * 0.5f;
	if(vp_max < ve) vp_max = ve;

	if(a->plan_D <= a->target_tolerance)
	{
		a->plan_vp = ve;
		a->plan_T = 0;
		a->plan_delay = 0;
		a->done = 1;
		a->t_stop = a->seg_t0;
		a->final_err = a->position_error;
		return;
	}

	if(is_master)
	{
		vp = vp_max;
		a->plan_T = TrapDuration(a, vp);
		a->plan_delay = 0;
	}
	else
	{
		float lo = ve, hi = vp_max;
		int i;
		if(TrapDuration(a, hi) > T_seg)
		{
			vp = hi;
			a->plan_T = TrapDuration(a, vp);
			a->plan_delay = 0;
		}
		else
		{
			for(i=0;i<24;i++)
			{
				float mid = 0.5f*(lo+hi);
				if(TrapDuration(a, mid) > T_seg) lo = mid; else hi = mid;
			}
			vp = hi;
			a->plan_T = TrapDuration(a, vp);
			a->plan_delay = T_seg - ((a->plan_dir>0)?a->lag_pos:a->lag_neg) - a->plan_T;
			if(a->plan_delay < 0) a->plan_delay = 0;
			if(a->plan_v0 > 0) a->plan_delay = 0;  // continuing axis: never re-delay
		}
	}
	{
		float v0 = a->plan_v0, acc = a->plan_a, D = a->plan_D;
		float d_acc = (vp*vp - v0*v0) / (2*acc);
		float d_dec = (vp*vp - ve*ve) / (2*acc);
		if(d_acc + d_dec > D)
		{
			float vpt = sqrtf((2*acc*D + v0*v0 + ve*ve) / 2);
			if(vpt >= ve) vp = vpt;
		}
	}
	a->plan_vp = vp;

	{
		float L = vp*vp/(2*a->plan_a) + vp*ENC_DT;
		if(L > 0.5f*a->plan_D) L = 0.5f*a->plan_D;
		if(L < a->target_tolerance) L = a->target_tolerance;
		a->look_ahead_distance = (uint16_t)L;
	}
}

static void PlanSegment(void)
{
	Actuator* axes[3] = {&vertical_actuator, &horizontal_actuator, &tilt_actuator};
	float Tmin[3];
	int i, master = 0;

	for(i=0;i<3;i++)
	{
		Actuator* a = axes[i];
		float dist = a->target_position - a->plan_p0;
		a->plan_dir = (dist >= 0) ? 1.0f : -1.0f;
		a->plan_tstop = 0;
		a->plan_pstop = a->plan_p0;
		if(a->plan_v0 * a->plan_dir < 0)
		{
			float vmax = (a->plan_v0 > 0) ? a->vmax_pos : a->vmax_neg;
			a->plan_tstop = fabsf(a->plan_v0) / vmax;
			a->plan_pstop = a->plan_p0 + a->plan_v0 * a->plan_tstop * 0.5f;
			a->plan_v0 = 0;
			dist = a->target_position - a->plan_pstop;
			a->plan_dir = (dist >= 0) ? 1.0f : -1.0f;
		}
		else
		{
			a->plan_v0 = fabsf(a->plan_v0);
		}
		a->plan_D = fabsf(dist);
		a->planned_pos = a->plan_p0;
		a->planned_vel = a->plan_v0 * a->plan_dir;
	}

	for(i=0;i<3;i++)
	{
		Actuator* a = axes[i];
		float vmax = (a->plan_dir > 0) ? a->vmax_pos : a->vmax_neg;
		a->plan_ve = (a->plan_dir > 0) ? a->v30_pos : a->v30_neg;
		a->plan_a = vmax * 0.5f;
		{
			float duty_pct = total_speed_factor * 100.0f;
			float vp;
			if(duty_pct > 95) duty_pct = 95;
			if(a->id == TILT_MOTOR)
			{
				if(a->plan_dir > 0)
					vp = (duty_pct <= 30) ? 32 : (duty_pct <= 50) ? 32 + (duty_pct-30)*2.9f : 90 + (duty_pct-50)*0.2f;
				else
					vp = (duty_pct <= 30) ? 30 : (duty_pct <= 50) ? 30 + (duty_pct-30)*1.0f : 50 + (duty_pct-50)*0.2f;
			}
			else
				vp = a->plan_ve + (duty_pct - 30) * (vmax - a->plan_ve) / 65.0f;
			vp *= PLAN_KAPPA;
			if(vp < a->plan_ve) vp = a->plan_ve;
			Tmin[i] = a->plan_tstop + ((a->plan_dir>0)?a->lag_pos:a->lag_neg) + TrapDuration(a, vp) + ((a->plan_D > 900) ? ((a->id==HOR_MOTOR)?3.5f:((a->id==VER_MOTOR)?1.2f:0)) : 0);
		}
	}
	seg_T = Tmin[0];
	master = 0;
	for(i=1;i<3;i++)
	{
		if(Tmin[i] > seg_T * 1.05f)
		{
			seg_T = Tmin[i];
			master = i;
		}
	}
	if(seg_T < 0.3f) seg_T = 0.3f;

	for(i=0;i<3;i++)
		PlanAxis(axes[i], seg_T - axes[i]->plan_tstop, i==master);
}

// Evaluate trapezoid at time t (after delay and reversal stop).
static void TrapEval(Actuator* a, float t, float* pos, float* vel)
{
	float v0 = a->plan_v0, vp = a->plan_vp, ve = a->plan_ve, acc = a->plan_a, D = a->plan_D;
	float t_acc, t_dec, d_acc, d_dec, d_cruise, t_cruise;
	float s;

	if(t < 0) t = 0;
	if(D <= 0)
	{
		*pos = a->plan_pstop;
		*vel = 0;
		return;
	}
	t_acc = (vp - v0) / acc; if(t_acc < 0) t_acc = 0;
	t_dec = (vp - ve) / acc; if(t_dec < 0) t_dec = 0;
	d_acc = (vp*vp - v0*v0) / (2*acc); if(d_acc < 0) d_acc = 0;
	d_dec = (vp*vp - ve*ve) / (2*acc); if(d_dec < 0) d_dec = 0;
	d_cruise = D - d_acc - d_dec; if(d_cruise < 0) d_cruise = 0;
	t_cruise = (vp > 0) ? d_cruise / vp : 0;

	if(t < t_acc)
	{
		s = v0*t + 0.5f*acc*t*t;
		*vel = v0 + acc*t;
	}
	else if(t < t_acc + t_cruise)
	{
		s = d_acc + vp*(t - t_acc);
		*vel = vp;
	}
	else if(t < t_acc + t_cruise + t_dec)
	{
		float td = t - t_acc - t_cruise;
		s = d_acc + d_cruise + vp*td - 0.5f*acc*td*td;
		*vel = vp - acc*td;
	}
	else
	{
		s = D;
		*vel = 0;
	}
	*pos = a->plan_pstop + a->plan_dir * s;
	*vel = *vel * a->plan_dir;
}

// Duty for a desired speed, from measured tables.
static float FeedforwardDuty(Actuator* a, float vel)
{
	float v = fabsf(vel);
	float vmax = (vel >= 0) ? a->vmax_pos : a->vmax_neg;
	float v30 = (vel >= 0) ? a->v30_pos : a->v30_neg;
	float duty;
	if(v <= 0.5f)
		return 0;
	if(a->id == TILT_MOTOR)
	{
		if(v <= 90)
			duty = 30 + (v - v30) * 20.0f / 70.0f;
		else
			duty = 50 + (v - 90) * 4.5f;
	}
	else
	{
		duty = 30 + (v - v30) * 65.0f / (vmax - v30);
	}
	if(duty < 30) duty = 30;
	if(duty > 95) duty = 95;
	return (vel >= 0) ? duty : -duty;
}

static void CutAxisR(Actuator* a, uint8_t reason)
{
	SetActuatorSpeed(a, 0);
	a->cut_done = 1;
	a->t_cut = HAL_GetTick();
	a->enc_unchanged = 0;
	if(Actuator_debug!=0)
		printf("CUT %d r=%d t=%lu pos=%.0f err=%.1f vel=%.0f\n", a->id, reason,
			(unsigned long)a->t_cut, a->current_position, a->position_error, a->vel_est);
}
static void CutAxis(Actuator* a) { CutAxisR(a, 0); }

static void LatchAxis(Actuator* a)
{
	a->done = 1;
	a->state = SYSTEM_PAUSE;
	a->t_stop = HAL_GetTick();
	a->final_err = a->target_position - a->current_position;
	if(Actuator_debug!=0)
		printf("STOP %d t=%lu err=%.1f %s\n", a->id, (unsigned long)a->t_stop,
			a->final_err, (fabsf(a->final_err) <= a->target_tolerance) ? "OK" : "FAIL");
}

static void UpdateAxis(Actuator* a)
{
	uint32_t now = HAL_GetTick();
	float dt = (now - a->last_update_time) / 1000.0f;
	float pos, t, remaining, coast_t, coast, vel_cmd, duty;
	if(dt <= 0) dt = CTRL_DT;
	if(dt > 0.5f) dt = 0.5f;
	a->last_update_time = now;

	pos = ReadPositionSensor(a);
	{
		float vmax_abs = fmaxf(a->vmax_pos, a->vmax_neg);
		float jump_lim = vmax_abs * ENC_DT * 2.0f;
		if(fabsf(pos - a->last_enc_pos) > jump_lim)
		{
			if(a->pending_valid && fabsf(pos - a->pending_pos) <= jump_lim)
			{
				if(++a->pending_count >= 3)
				{
					a->pending_valid = 0;   // confirmed jump: accept below
					a->pending_count = 0;
				}
				else
					pos = a->last_enc_pos;  // hold: treat as no new sample
			}
			else
			{
				a->pending_pos = pos;
				a->pending_valid = 1;
				a->pending_count = 1;
				pos = a->last_enc_pos;  // hold: treat as no new sample
			}
		}
		else
		{
			a->pending_valid = 0;
		}
	}
	if(pos != a->last_enc_pos)
	{
		float v = (pos - a->last_enc_pos) / ENC_DT;
		float vmax_abs = fmaxf(a->vmax_pos, a->vmax_neg) * 1.1f;
		if(v > vmax_abs) v = vmax_abs;
		if(v < -vmax_abs) v = -vmax_abs;
		a->vel_raw = v;
		a->vel_est = 0.3f*a->vel_est + 0.7f*v;
		a->last_enc_pos = pos;
		a->last_sample_tick = now;
		a->enc_unchanged = 0;
		a->stall_ticks = 0;
		a->has_moved = 1;
	}
	else
	{
		if(a->enc_unchanged < 255) a->enc_unchanged++;
		if(a->enc_unchanged >= 2) a->vel_raw = 0;  // no new sample: axis is stopped
		if(fabsf(a->prev_output) >= 30 && a->stall_ticks < 255) a->stall_ticks++;
	}
	a->current_position = pos;
	a->position_error = a->target_position - pos;

	if(a->done)
	{
		if(!a->cut_done && fabsf(a->position_error) > a->target_tolerance)
		{
			// drifted out of tolerance while segment runs: mini replan
			a->done = 0;
			a->seg_t0 = now;
			a->plan_tstop = 0;
			a->plan_delay = 0;
			a->plan_p0 = pos;
			a->plan_v0 = 0;
			a->plan_D = fabsf(a->position_error);
			a->plan_dir = (a->position_error > 0) ? 1 : -1;
			a->plan_ve = (a->plan_dir > 0) ? a->v30_pos : a->v30_neg;
			a->plan_vp = a->plan_ve;
			a->plan_T = TrapDuration(a, a->plan_ve);
			a->has_moved = 0;
			a->integ = 0;
		}
		else
		{
			if(a->prev_output != 0)
				SetActuatorSpeed(a, 0);
			return;
		}
	}

	if(a->cut_done)
	{
		// two-stage landing: if the coast will clearly stop short while
		// still moving, re-drive once before the axis stops (not a
		// post-stop trim: the axis never comes to rest).
		if(!a->redrive_done)
		{
			float vel_along = a->vel_raw * a->plan_dir;
			float rem = a->position_error * a->plan_dir;
			float cc = (a->plan_dir > 0) ? a->coast_c_pos : a->coast_c_neg;
			if(vel_along > 15 && vel_along < fmaxf(a->plan_ve * 0.9f, 60) && rem - vel_along * vel_along * cc > 35)
			{
				a->cut_done = 0;
				a->redrive_done = 1;
				a->redrive_hold = 2;
				a->has_moved = 1;
				if(Actuator_debug!=0)
					printf("REDRIVE %d t=%lu rem=%.1f vel=%.0f\n", a->id, (unsigned long)now, rem, vel_along);
				// fall through to driving below
			}
			else
			{
				if(a->enc_unchanged >= STOP_TICKS)
					LatchAxis(a);
				return;
			}
		}
		else
		{
			if(a->enc_unchanged >= STOP_TICKS)
				LatchAxis(a);
			return;
		}
	}

	t = (now - a->seg_t0) / 1000.0f;

	if(t < a->plan_tstop)
	{
		a->planned_pos = a->plan_p0 + a->vel_est * t * 0.5f;
		a->planned_vel = a->vel_est;
		duty = FeedforwardDuty(a, a->vel_est * 0.5f);
		Actuator_Set_Output(a->id, (int8_t)duty);
		return;
	}

	if(t < a->plan_tstop + a->plan_delay)
	{
		a->planned_pos = a->plan_pstop;
		a->planned_vel = 0;
		Actuator_Set_Output(a->id, 0);
		return;
	}

	TrapEval(a, t - a->plan_tstop - a->plan_delay, &a->planned_pos, &a->planned_vel);

	{
		float vel_along = a->vel_raw * a->plan_dir;
		float age = (now - a->last_sample_tick) / 1000.0f;
		float cc;
		if(age > 0.3f) age = 0.3f;
		if(vel_along < 0) vel_along = 0;
		remaining = a->position_error * a->plan_dir - vel_along * age;
		coast_t = (a->plan_dir > 0) ? a->coast_t_pos : a->coast_t_neg;
		cc = (a->plan_dir > 0) ? a->coast_c_pos : a->coast_c_neg;
		coast = vel_along * coast_t + a->aim_bias;
	}

	// Terminal creep for axes whose coast at ve is large vs tolerance.
	// H (batch 5): continuous low-duty drive (min+3) with predictive cut
	// rem <= v*coast_t + bias and a 150 counts/s approach cap; anti-stall
	// escalates to 30 then 45 when the encoder is unchanged >=300 ms.
	// V keeps the duty-30 pulse creep.
	if(a->position_error * a->plan_dir > 0 && a->position_error * a->plan_dir < ((a->id == HOR_MOTOR) ? 1200 : 900) && a->plan_ve * coast_t > a->target_tolerance * 2)
	{
		float v_along = a->vel_raw * a->plan_dir;
		float rem_raw = a->position_error * a->plan_dir;
		if(a->id == HOR_MOTOR)
		{
			if(rem_raw <= v_along * coast_t + 5 || (rem_raw <= a->target_tolerance && a->enc_unchanged >= 2))
			{
				CutAxisR(a, 1);
				return;
			}
			if(v_along > 150)
				Actuator_Set_Output(a->id, 0);
			else if(a->enc_unchanged >= 6)
				Actuator_Set_Output(a->id, (int8_t)(45 * a->plan_dir));
			else if(a->enc_unchanged >= 3)
				Actuator_Set_Output(a->id, (int8_t)(30 * a->plan_dir));
			else
				Actuator_Set_Output(a->id, (int8_t)((a->min_duty + 3) * a->plan_dir));
			return;
		}
		{
			float cut_k = coast_t * 0.9f;
			float cut_thr = 18;
			if(rem_raw - v_along * cut_k <= cut_thr || (rem_raw <= a->target_tolerance && a->enc_unchanged >= 2))
			{
				CutAxisR(a, 1);
				return;
			}
		}
		if(v_along > ((a->id == HOR_MOTOR) ? 120 : 220))
			Actuator_Set_Output(a->id, 0);
		else if(rem_raw <= 250 && a->enc_unchanged >= 3)
			Actuator_Set_Output(a->id, (int8_t)(34 * a->plan_dir));
		else if(rem_raw <= 250)
		{
			if((now / 100) % 4 == 0)
				Actuator_Set_Output(a->id, (int8_t)(30 * a->plan_dir));
			else
				Actuator_Set_Output(a->id, 0);
		}
		else if((now / 100) % 3 != 0)
			Actuator_Set_Output(a->id, (int8_t)(34 * a->plan_dir));
		else
			Actuator_Set_Output(a->id, 0);
		return;
	}

	if(a->redrive_hold > 0)
		a->redrive_hold--;
	if(remaining < -a->target_tolerance || (a->redrive_hold == 0 && a->has_moved && a->enc_unchanged < 2 && a->position_error * a->plan_dir <= coast))
	{
		CutAxisR(a, (remaining < -a->target_tolerance) ? 2 : 1);
		return;
	}

	if(a->stall_ticks >= 80 && t > 1.0f)
	{
		if(Actuator_debug!=0)
			printf("STALL %d pos=%.0f\n", a->id, pos);
		CutAxisR(a, 3);
		return;
	}

	{
		float err_track = a->planned_pos - pos;
		float vmax_dir = (a->plan_dir>0) ? a->vmax_pos : a->vmax_neg;
		vel_cmd = a->planned_vel + kp_track * err_track;
		if(vel_cmd * a->plan_dir < 0) vel_cmd = 0;
		{
			float cap = fmaxf(fabsf(a->planned_vel) * 1.6f, a->plan_ve * 1.2f);
			if(fabsf(vel_cmd) > cap) vel_cmd = a->plan_dir * cap;
		}
		if(fabsf(vel_cmd) > vmax_dir)
			vel_cmd = a->plan_dir * vmax_dir;
		duty = FeedforwardDuty(a, vel_cmd);
		if(fabsf(duty) >= 35 && fabsf(a->planned_vel) >= a->plan_ve)
		{
			a->integ += err_track * dt;
			{
				float lim = KI_CLAMP / KI_TRACK;
				if(a->integ > lim) a->integ = lim;
				if(a->integ < -lim) a->integ = -lim;
			}
		}
		duty += KI_TRACK * a->integ;
		if(!a->has_moved && fabsf(vel_cmd) > 0.5f && fabsf(duty) < ((a->id == TILT_MOTOR) ? 70 : 45))
			duty = a->plan_dir * ((a->id == TILT_MOTOR) ? 70 : 45);   // start boost: 30% is the pushrod start threshold
		if(a->stall_ticks >= 3 && fabsf(a->position_error) > a->target_tolerance)
		{
			// anti-stall: pulsed drive breaks stiction better than steady duty
			if((now / 100) % 4 == 3)
				duty = 0;
			else if(fabsf(duty) < ((a->id == TILT_MOTOR) ? 75 : 60))
				duty = a->plan_dir * ((a->id == TILT_MOTOR) ? 75 : 60);
		}
		if(err_track * a->plan_dir < -15) duty = 0;  // ahead of plan: coast, plan catches up
		if(duty > 95) duty = 95;
		if(duty < -95) duty = -95;
	}
	Actuator_Set_Output(a->id, (int8_t)duty);
}

void Actuator_Output_Limiter(Actuator* actuator, int8_t output, uint8_t mode)
{
    actuator->current_position = ReadPositionSensor(actuator);
	if(((output>0)&&(actuator->current_position > actuator->max_position))||((output<0)&&(actuator->current_position < actuator->min_position)))
	{
		output=0;
	    if((Lifter_Error_Debug!=0) || (Actuator_debug!=0))
	    	printf("Actuator%d reached limit, pos=%.1f\n", actuator->id, actuator->current_position);
	}

	if(mode !=0)
	{
		if((output-actuator->prev_output)>MAX_VERTICAL_ACC)
		{
			output = actuator->prev_output + MAX_VERTICAL_ACC;
		}
		if((actuator->prev_output-output)>MAX_VERTICAL_DEC)
		{
			output = actuator->prev_output - MAX_VERTICAL_DEC;
		}
	}
    actuator->prev_output = output;
    Motor_Set_Output(actuator->id, (int8_t)output);
}

void Actuator_Set_Output(uint8_t motor, int8_t output)
{
	switch (motor)
	{
		case VER_MOTOR:
			Actuator_Output_Limiter(&vertical_actuator, output, 1);
			break;
		case HOR_MOTOR:
			Actuator_Output_Limiter(&horizontal_actuator, output, 1);
			break;
		case TILT_MOTOR:
			Actuator_Output_Limiter(&tilt_actuator, output, 1);
			break;
		default:
			break;
	}
}

void Actuator_Manual_Output(uint8_t motor, int8_t output)
{
	switch (motor)
	{
		case VER_MOTOR:
			Actuator_Output_Limiter(&vertical_actuator, output, 0);
			break;
		case HOR_MOTOR:
			Actuator_Output_Limiter(&horizontal_actuator, output, 0);
			break;
		case TILT_MOTOR:
			Actuator_Output_Limiter(&tilt_actuator, output, 0);
			break;
		default:
			break;
	}
}

void Show_Actuator_Speed(void)
{
    printf("Speed ver=%.1f, hor=%.1f, tilt=%.1f\n", vertical_actuator.vel_est, horizontal_actuator.vel_est, tilt_actuator.vel_est);
}

void ActuatorSystem_Update(void) {
    if (current_state != SYSTEM_MOVING) {
        return;
    }

    UpdateAxis(&vertical_actuator);
    UpdateAxis(&horizontal_actuator);
    UpdateAxis(&tilt_actuator);

    if(Actuator_debug!=0)
    	printf("BM,%lu,%.0f,%.0f,%.1f,%.1f,%.0f,%.0f,%.1f,%.1f,%.0f,%.0f,%.1f,%.1f\n", (unsigned long)HAL_GetTick(), vertical_actuator.current_position, vertical_actuator.target_position, vertical_actuator.prev_output, vertical_actuator.position_error, horizontal_actuator.current_position, horizontal_actuator.target_position, horizontal_actuator.prev_output, horizontal_actuator.position_error, tilt_actuator.current_position, tilt_actuator.target_position, tilt_actuator.prev_output, tilt_actuator.position_error);

    if(vertical_actuator.done && horizontal_actuator.done && tilt_actuator.done)
    {
        FinishMotion();
        return;
    }

    {
    	uint32_t now = HAL_GetTick();
    	float t = (now - vertical_actuator.seg_t0) / 1000.0f;
    	if(t > seg_T * 2.0f + 10.0f)
    	{
    		if(Actuator_debug!=0)
    			printf("SEG TIMEOUT t=%.1f\n", t);
    		FinishMotion();
    	}
    }
}

SystemState ActuatorSystem_GetState(void) {
    return current_state;
}

static void FinishMotion(void) {
    SetActuatorSpeed(&vertical_actuator, 0);
    SetActuatorSpeed(&horizontal_actuator, 0);
    SetActuatorSpeed(&tilt_actuator, 0);
    current_state = SYSTEM_FINISH;
    if((Lifter_Error_Debug!=0) || (Actuator_debug!=0))
    {
    	Actuator* ax[3] = {&vertical_actuator, &horizontal_actuator, &tilt_actuator};
    	uint32_t tmin = 0, tmax = 0;
    	int i, n = 0;
    	for(i=0;i<3;i++)
    	{
    		if(ax[i]->plan_D < 5 * ax[i]->target_tolerance) continue;  // not a traveled axis
    		if(n==0 || ax[i]->t_stop < tmin) tmin = ax[i]->t_stop;
    		if(n==0 || ax[i]->t_stop > tmax) tmax = ax[i]->t_stop;
    		n++;
    	}
    	printf("SPREAD %lu ms\n", (unsigned long)(tmax - tmin));
    	printf("FinishMotion ");
    }
    Encoder_Show_Value();
	if((GPIO_Get_Sensor() & ESTOP_KEY)==0)
		LED_RS485_Color(LED_GREEN_COLOR,10);
}

static void HandleSystemError(void) {
    SetActuatorSpeed(&vertical_actuator, 0);
    SetActuatorSpeed(&horizontal_actuator, 0);
    SetActuatorSpeed(&tilt_actuator, 0);
    current_state = SYSTEM_ERROR;
	LED_RS485_Color(LED_RED_COLOR,10);
}

void Set_vkp(float value)
{
    kp_track = value;
}
void Set_vki(float value)
{
    (void)value;
}
void Set_vkd(float value)
{
    (void)value;
}

void Show_PID(void)
{
	printf("Vkp=%.3f\n", kp_track);
}
