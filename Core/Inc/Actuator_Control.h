// 系统状态枚举
typedef enum {
    SYSTEM_IDLE,
    SYSTEM_MOVING,
	SYSTEM_PAUSE,
	SYSTEM_FINISH,
    SYSTEM_ERROR,
	SYSTEM_STOPPED
} SystemState;

void Actuator_Control_Init(void);
void Actuator_Control_Handler(void);
void ActuatorSystem_SetTarget(uint16_t vertical, uint16_t horizontal, uint16_t tilt);

void ActuatorSystem_SetTarget_withoutInit(uint16_t vertical, uint16_t horizontal, uint16_t tilt);
/* Batch 2b phase handoff (D1 scope): whole repeat up/down waypoint
   sequence (n V/H/T triples). Returns 1 phase started, 0 degenerate
   (fall back to sub-segments), -1 refused. */
int8_t ActuatorSystem_SetPhase(const uint16_t *vht, uint8_t n);
void ActuatorSystem_ToggleTarget(uint16_t vertical, uint16_t horizontal, uint16_t tilt);
void Show_Actuator_Speed(void);
void ActuatorSystem_Stop(void);
uint8_t Actuator_Set_Look_Ahead_Distance(uint16_t v_ahead, uint16_t h_ahead, uint16_t t_ahead);
uint8_t Actuator_Reach_Look_Ahead_Distance(void);

void Set_vkp(float value);
void Set_vki(float value);
void Set_vkd(float value);
void Show_PID(void);
/* voltage_scale (spec 2026-12-11 Sec. 2.5): startup-window feedforward
   scale, default 1.0, clamped 0.85-1.20 by the setter. */
float Actuator_Get_Voltage_Scale(void);
void Actuator_Set_Voltage_Scale(float value);
/* V cruise feedforward per-direction scale (spec Sec.27): defaults
   1.000/1.000, clamped 0.70-1.10 by the setters. */
float Actuator_Get_Vff_Up(void);
void Actuator_Set_Vff_Up(float value);
float Actuator_Get_Vff_Down(void);
void Actuator_Set_Vff_Down(float value);
/* T duty fall-rate limit (spec Sec.28): default 0=off, clamped
   0-20 duty/tick by the setter. */
float Actuator_Get_Tslew(void);
void Actuator_Set_Tslew(float value);
/* Feedback de-step strength (spec Sec.29): default 0=off, clamped
   0-1 by the setter. */
float Actuator_Get_Destep(void);
void Actuator_Set_Destep(float value);
/* V/H output low-pass coefficient (spec Sec.30): default 0=off,
   clamped 0-0.9 by the setter. */
float Actuator_Get_Outlp(void);
void Actuator_Set_Outlp(float value);
/* T cutoff staircase immunity (spec Sec.32): tcut default 0=off,
   clamped 0-1; tff_up/tff_down defaults 1.000, clamped 0.50-1.10. */
float Actuator_Get_Tcut(void);
void Actuator_Set_Tcut(float value);
float Actuator_Get_Tff_Up(void);
void Actuator_Set_Tff_Up(float value);
float Actuator_Get_Tff_Down(void);
void Actuator_Set_Tff_Down(float value);
/* Axis indices for per-axis velocity-PI gains (spec Sec.22).
   Note: distinct from Motor ids VER_MOTOR=1/HOR_MOTOR=2/TILT_MOTOR=3. */
#ifndef AXIS_V
#define AXIS_V 0
#define AXIS_H 1
#define AXIS_T 2
#endif
/* Velocity-PI gains (spec 2026-12-11 Sec. 2.1/2.2/2.6, per-axis
   Sec.22 2026-12-14): kp_v/kp_h/kp_t and ki_v/ki_h/ki_t, defaults
   all 0.0 (pure-feedforward baseline), setter clamps 0-0.5.
   Units: kp duty/(counts/s), ki duty/(counts/s*s), RAW units, not
   normalized. Broadcast setters (kp_all/ki_all) write all three
   axes; old kpv:/kiv: commands abolished. */
float Actuator_Get_Kp_Axis(uint8_t axis);
void Actuator_Set_Kp_Axis(uint8_t axis, float value);
float Actuator_Get_Ki_Axis(uint8_t axis);
void Actuator_Set_Ki_Axis(uint8_t axis, float value);
void Actuator_Set_Kp_All(float value);
void Actuator_Set_Ki_All(float value);
/* Per-axis velocity-PI enable (spec 2026-12-11 Sec. 2.6, Stage 1):
   bitmask bit0 V, bit1 H, bit2 T; default 2 (H only); setter
   clamps 0-7. T stays held at 0 even if its bit is set (no
   windowed velocity estimate until the Stage 2 estimator). */
uint8_t Actuator_Get_Vel_PI_En_Mask(void);
void Actuator_Set_Vel_PI_En_Mask(uint8_t mask);
/* Velocity-PI form switch (spec 2026-12-11 Sec.11, per-axis
   Sec.22): form 0 parallel (default), form 1 standard ISA
   candidate B (e_n=e_v/K_axis, K_V=34/K_H=21); per-axis Kp_ISA
   setter clamps 0-2.0 (1.0 settable, a real gain, not neutral),
   per-axis Ti 0-60 s (0 = integral off). Mapping per axis:
   kp[axis]=kpisa[axis]/K_axis, ki[axis]=kpisa[axis]/(K_axis*ti[axis]).
   Broadcast setters (kpisa_all/ti_all) write all three axes; old
   kpisa:/piti: commands abolished. */
uint8_t Actuator_Get_Vel_PI_Form(void);
void Actuator_Set_Vel_PI_Form(uint8_t form);
float Actuator_Get_Kp_ISA_Axis(uint8_t axis);
void Actuator_Set_Kp_ISA_Axis(uint8_t axis, float value);
float Actuator_Get_Ti_Axis(uint8_t axis);
void Actuator_Set_Ti_Axis(uint8_t axis, float value);
void Actuator_Set_Kp_ISA_All(float value);
void Actuator_Set_Ti_All(float value);
/* Runtime lead trim (spec 2026-12-11 Sec.16): additive lead shift
   ms for H/T after the iterative solve; default 450/100
   adopted 2026-12-14 (Sec.35); setters clamp H -200..800,
   T -200..400. */
float Actuator_Get_Lead_Trim_H(void);
void Actuator_Set_Lead_Trim_H(float value);
float Actuator_Get_Lead_Trim_T(void);
void Actuator_Set_Lead_Trim_T(float value);
/* Runtime gated T reference delay (spec 2026-12-11 Sec.33): extra T
   lead ms (negative=delay) only for long-phase geometry
   dv>=8000 and t_raw>=9000; default -400 adopted
   2026-12-14 (Sec.34); setter clamps -800..0. */
float Actuator_Get_T_Gated_Trim(void);
void Actuator_Set_T_Gated_Trim(float value);
float Actuator_Get_H_Gated_Trim(void);
void Actuator_Set_H_Gated_Trim(float value);
float Actuator_Get_T_Cut_Rem(void);
void Actuator_Set_T_Cut_Rem(float value);
float Actuator_Get_V_Down_Bias(void);
void Actuator_Set_V_Down_Bias(float value);
float Actuator_Get_V_Down_Mech(void);
void Actuator_Set_V_Down_Mech(float value);
float Actuator_Get_H_Delay(void);
void Actuator_Set_H_Delay(float value);
float Actuator_Get_H_Delay_Cont(void);
void Actuator_Set_H_Delay_Cont(float value);
float Actuator_Get_H_Delay_Dn(void);
void Actuator_Set_H_Delay_Dn(float value);
float Actuator_Get_T_Delay(void);
void Actuator_Set_T_Delay(float value);
float Actuator_Get_Trim_Scale(void);
void Actuator_Set_Trim_Scale(float value);
/* Segment planner (spec Sec.43): 0=polyline default, 1=segment, 2=segment+H/T early; clamp 0..2. */
float Actuator_Get_Seg_Plan(void);
void Actuator_Set_Seg_Plan(float value);
/* H approach terminal cap lift (spec Sec.45): 0=current cap, 1/2=lifted curves; clamp 0..2. */
float Actuator_Get_H_App(void);
void Actuator_Set_H_App(float value);
/* H loaded stall floor (spec Sec.50): 0=current, else stall-latched neg terminal duty floor; clamp 0..40. */
float Actuator_Get_H_Floor(void);
void Actuator_Set_H_Floor(float value);
/* V delay decouple (spec Sec.59): 0=current, 1=segment-transition V
   start boost + creep duty floor; clamp 0..1. */
float Actuator_Get_V_Dec(void);
void Actuator_Set_V_Dec(float value);
/* Runtime H reference advance (spec 2026-12-11 Sec.17): extra H
   lead ms applied after extend (not into extend), gated to V-up
   with H terminal leg >=1400 counts; default 450 adopted
   2026-12-14 (Sec.35); setter clamps 0..800. */
float Actuator_Get_H_Advance(void);
void Actuator_Set_H_Advance(float value);
/* t_done_gate (spec 2026-12-11 Sec.19, revised Sec.21):
   default 1 adopted 2026-12-14 (Sec.35); setter clamps
   0..1. tgate=1 non-terminal
   T stall holds (no done/budget/boost), terminal unchanged. */
float Actuator_Get_T_Done_Gate(void);
void Actuator_Set_T_Done_Gate(float value);
uint8_t Actuator_Get_State(void);
void Actuator_Set_Output(uint8_t motor, int8_t output);
void Actuator_Manual_Output(uint8_t motor, int8_t output);
void Actuator_Set_Total_Speed(float speed);
void Actuator_Set_Soft_Start(void);
SystemState ActuatorSystem_GetState(void);
void Actuator_Set_Debug(uint8_t enable);



/* Stop contract (spec Sec.51): authorization gate. STOP/Pause/FAULT/
   E-stop revoke the active plan and block every nonzero write to
   V/H/T/LATCH (plan, panel manual, debug direct, auto-lock) until a
   new approved command successfully builds a new plan. FAULT
   acknowledge is a separate event from RUN: it only unlocks. */
void ActuatorSystem_Pause(void);
uint8_t Actuator_Fault_Acknowledge(void);
uint8_t Actuator_Fault_Latched(void);
void Actuator_Estop_Set(uint8_t held);
void Actuator_Resume_Arm(void);
void Actuator_Resume_Stand(void);
uint8_t Actuator_Output_Authorized(uint8_t motor, int8_t output);
void Actuator_Auto_Lock_Output(int8_t output);
/* Freshness (spec Sec.53, observation only): fresh:0 off (POLL
   printf restored), 1 on (default; POLL suppressed, FR snapshot),
   2 dump aggregates/ring, 3 reset aggregates/ring/counters. */
uint8_t Actuator_Fresh_Enabled(void);
void Actuator_Fresh_Set(int mode);
void Actuator_Fresh_Dump(void);
void Fresh_Pwm_Zero(uint8_t motor_id, uint8_t prev_nonzero, uint32_t cmd_cyc, uint8_t src);
void Fresh_Volt_Event(uint32_t cyc, int32_t volt_cv);
void fr_reject(int i, uint8_t type, uint32_t cyc, int32_t val);
void fr_agg_frame(int i, uint32_t lat_us, uint32_t int_us, uint8_t has_int);
uint32_t fr_cyc_diff_us(uint32_t now, uint32_t then);
