// 系统状态枚举
typedef enum {
    SYSTEM_IDLE,
    SYSTEM_MOVING,
	SYSTEM_PAUSE,
	SYSTEM_FINISH,
    SYSTEM_ERROR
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
/* Velocity-PI gains (spec 2026-12-11 Sec. 2.1/2.2/2.6): shared Kp_v /
   Ki_v pair, default 0.0 (pure-feedforward baseline), setter clamps
   0-0.5. Units: Kp_v duty/(counts/s), Ki_v duty/(counts/s*s), RAW
   units, not normalized. */
float Actuator_Get_Kp_V(void);
void Actuator_Set_Kp_V(float value);
float Actuator_Get_Ki_V(void);
void Actuator_Set_Ki_V(float value);
/* Per-axis velocity-PI enable (spec 2026-12-11 Sec. 2.6, Stage 1):
   bitmask bit0 V, bit1 H, bit2 T; default 2 (H only); setter
   clamps 0-7. T stays held at 0 even if its bit is set (no
   windowed velocity estimate until the Stage 2 estimator). */
uint8_t Actuator_Get_Vel_PI_En_Mask(void);
void Actuator_Set_Vel_PI_En_Mask(uint8_t mask);
/* Velocity-PI form switch (spec 2026-12-11 Sec.11): form 0 parallel
   (default), form 1 standard ISA candidate B (e_n=e_v/K_axis,
   K_V=34/K_H=21); Kp_ISA setter clamps 0-2.0 (1.0 settable, a real
   gain, not neutral), Ti 0-60 s (0 = integral off). Mapping:
   Kp_v=Kp_ISA/K_axis, Ki_v=Kp_ISA/(K_axis*Ti). */
uint8_t Actuator_Get_Vel_PI_Form(void);
void Actuator_Set_Vel_PI_Form(uint8_t form);
float Actuator_Get_Kp_ISA(void);
void Actuator_Set_Kp_ISA(float value);
float Actuator_Get_PI_Ti(void);
void Actuator_Set_PI_Ti(float value);
/* Runtime lead trim (spec 2026-12-11 Sec.16): additive lead shift
   ms for H/T after the iterative solve; default 0/0 = current
   behaviour; setters clamp H -200..800, T -200..400. */
float Actuator_Get_Lead_Trim_H(void);
void Actuator_Set_Lead_Trim_H(float value);
float Actuator_Get_Lead_Trim_T(void);
void Actuator_Set_Lead_Trim_T(float value);
/* Runtime H reference advance (spec 2026-12-11 Sec.17): extra H
   lead ms applied after extend (not into extend), gated to V-up
   with H terminal leg >=1400 counts; default 0 = current
   behaviour; setter clamps 0..800. */
float Actuator_Get_H_Advance(void);
void Actuator_Set_H_Advance(float value);
/* t_done_gate (spec 2026-12-11 Sec.19, revised Sec.21): default 0
   = current behaviour; setter clamps 0..1. tgate=1 non-terminal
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


