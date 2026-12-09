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
/* TEMP (Phase 2 step 6, user decision 5): fault-injection hook for Phase 3
   L2 negative controls. Removed in Phase 4 with the hook in
   Actuator_Control.c and the glitch: handler in Debug_Serial.c. */
void Actuator_Glitch_Arm(uint8_t axis, uint16_t count, uint16_t value);
void Actuator_Glitch_Disarm(void);
/* TEMP (L2 I10/I11 software stall simulation): freeze hook,
   removed in Phase 4 with the glitch hook. */
void Actuator_Freeze_Arm(uint8_t axis, uint16_t count,
                         uint16_t burst_at, uint16_t burst_count);
void Actuator_Freeze_Disarm(void);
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
uint8_t Actuator_Get_State(void);
void Actuator_Set_Output(uint8_t motor, int8_t output);
void Actuator_Manual_Output(uint8_t motor, int8_t output);
void Actuator_Set_Total_Speed(float speed);
void Actuator_Set_Soft_Start(void);
SystemState ActuatorSystem_GetState(void);
void Actuator_Set_Debug(uint8_t enable);


