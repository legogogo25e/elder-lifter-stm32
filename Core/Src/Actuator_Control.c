// Includes ------------------------------------------------------------------
#include "main.h"
#include "Lifter_Main.h"
#include "Actuator_Control.h"
#include "Encoder.h"
#include "Motor.h"
#include "GPIO.h"
#include "LED_RS485.h"

#define MAX_OUTPUT 100
#define MIN_OUTPUT -100
#define MIN_START_SPEED 20
#define SLOW_DOWN_THRESHOLD 100
#define POSITION_TOLERANCE  100  // 位置误差容限
#define MAX_VERTICAL_ACC	20
#define MAX_VERTICAL_DEC	20	//40

// Variables ---------------------------------------------------------
// 结构体定义
typedef struct {
    // 位置式PID参数
    float kp;
    float ki;
    float kd;
    float integral;

    // 增量式PID参数
    float last_error;
    float prev_error;
    float last_output;
} PID_Controller;

typedef struct {
	uint8_t id;
	uint8_t state;
	uint16_t soft_start_counter;
    float current_position;
    float previous_position;
    float last_position;
    float target_position;
    float target_tolerance;
    float position_error;
    float current_speed;
    uint8_t current_direction;
    float last_speed;
    float max_acceleration;
    float max_speed;
    float min_speed;
    float max_position;
    float min_position;
    PID_Controller speed_pid;
    PID_Controller position_pid;
    float last_update_time;
    float sync_factor;
    float prev_output;
    uint16_t look_ahead_distance;
} Actuator;

typedef struct {
    float vertical;
    float horizontal;
    float tilt;
} TargetPosition;



bool Actuator_debug;

static Actuator vertical_actuator;
static Actuator horizontal_actuator;
static Actuator tilt_actuator;
static SystemState current_state = SYSTEM_IDLE;

/* BEGIN STOP GATE BLOCK (spec Sec.51 stop contract, Refs #4):
   pure authorization state machine, host-extracted verbatim by
   tools/test_stop_contract.py. Invariant: from STOP/Pause/FAULT/
   E-stop effective until the next approved successfully-planned
   motion, no source may write nonzero to V/H/T/LATCH. Zero writes
   always pass. IDLE/FINISH: manual/auto only. RUNNING: plan only.
   PAUSED/STOPPED/FAULT/ESTOP: nothing nonzero. FAULT acknowledge
   only unlocks to STOPPED; E-stop release only to STOPPED. */
enum { SG_IDLE=0, SG_RUNNING, SG_PAUSED, SG_STOPPED, SG_FAULT, SG_ESTOP };
enum { SG_SRC_PLAN=0, SG_SRC_MANUAL, SG_SRC_AUTO };
static uint8_t sg_state=SG_IDLE;
static uint8_t sg_estop_held=0;
static uint8_t sg_resume_armed=0;
static void sg_reset(void){ sg_state=SG_IDLE; sg_estop_held=0; sg_resume_armed=0; }
static uint8_t sg_output_allowed(uint8_t source, int8_t output){
  if(output==0) return 1;
  if(sg_state==SG_RUNNING) return source==SG_SRC_PLAN;
  if(sg_state==SG_IDLE) return source!=SG_SRC_PLAN;
  return 0;
}
static uint8_t sg_can_plan(void){
  if(sg_state==SG_IDLE || sg_state==SG_RUNNING || sg_state==SG_STOPPED) return 1;
  if(sg_state==SG_PAUSED && sg_resume_armed) return 1;
  return 0;
}
static uint8_t sg_plan_started(void){
  if(!sg_can_plan()) return 0;
  sg_state=SG_RUNNING; sg_resume_armed=0; return 1;
}
static void sg_plan_refused(void){
  /* No old plan/state reuse. Pause+armed keeps pause for bounded
     phase retry; FAULT/E-stop keep their latch. */
  if(sg_state==SG_FAULT || sg_state==SG_ESTOP || sg_state==SG_PAUSED) return;
  sg_state=SG_STOPPED;
}
static void sg_stop(void){
  sg_resume_armed=0;
  if(sg_state==SG_FAULT) return;          /* STOP never acks FAULT */
  sg_state=sg_estop_held?SG_ESTOP:SG_STOPPED;
}
static void sg_pause(void){
  if(sg_state==SG_FAULT || sg_state==SG_ESTOP) return;
  sg_resume_armed=0; sg_state=SG_PAUSED;
}
static void sg_resume_arm(void){ if(sg_state==SG_PAUSED) sg_resume_armed=1; }
static void sg_resume_stand(void){
  /* Stand resume returns to waiting; it never auto-starts motion. */
  if(sg_state==SG_PAUSED){ sg_state=SG_IDLE; sg_resume_armed=0; }
}
static void sg_fault(void){ sg_state=SG_FAULT; sg_resume_armed=0; }
static uint8_t sg_fault_ack(void){
  if(sg_state!=SG_FAULT) return 0;
  sg_state=sg_estop_held?SG_ESTOP:SG_STOPPED;  /* unlock only */
  return 1;
}
static void sg_estop_set(uint8_t held){
  sg_estop_held=held?1:0;
  if(held){ sg_resume_armed=0; if(sg_state!=SG_FAULT) sg_state=SG_ESTOP; }
  else if(sg_state==SG_ESTOP) sg_state=SG_STOPPED;  /* no auto-resume */
}
static void sg_finish(void){ if(sg_state==SG_RUNNING) sg_state=SG_IDLE; }
/* END STOP GATE BLOCK */
/* BEGIN FRESH BLOCK (spec Sec.53 freshness, Refs #4): pure
   observation logic, host-extracted verbatim by
   tools/test_freshness.py. No HAL, no printf, writes only its own
   counters/ring; never touches duty/plan/gate state. Time is native
   32-bit CYCCNT cycles: unsigned diff first, then /72 to us.
   Classes: 0 NEVER_SEEN 1 NEW_CHANGED 2 NEW_SAME_VALUE 3 REREAD
   4 STALE (age>250ms, priority over REREAD). Gate codes: 0 accepted
   1-4 reject reason 5 init 6 fault. Driver reject types: 0 framing
   1 M1 range 2 M3 slew. Ring code = evt*16+axis*4+subtype, evt
   1 reject 2 stale 3 pwm-zero 4 voltage 5 diag. */
#define FR_RING_N 32 /* Sec.53.1.4 fallback: RAM headroom 368B<512B */
#define FR_STALE_US 250000u
uint8_t fr_enabled=1;
void fr_set_enabled(uint8_t en){ fr_enabled=en?1:0; }
uint32_t fr_cyc_diff_us(uint32_t now, uint32_t then){ return (uint32_t)(now-then)/72u; }
uint32_t fr_seq_delta(uint32_t prev, uint32_t seq){
  if(prev==0xFFFFFFFFu && seq==1u) return 1u; /* 0 skipped on wrap */
  return (uint32_t)(seq-prev);
}
static uint32_t fr_ring_cyc[FR_RING_N];
static uint16_t fr_ring_code[FR_RING_N];
static int32_t fr_ring_val[FR_RING_N];
static uint8_t fr_ring_head, fr_ring_cnt;
uint32_t fr_ring_ovf;
void fr_ring_push(uint32_t cyc, uint16_t code, int32_t val){
  if(!fr_enabled) return;
  if(fr_ring_cnt>=FR_RING_N) fr_ring_ovf++; else fr_ring_cnt++;
  fr_ring_cyc[fr_ring_head]=cyc; fr_ring_code[fr_ring_head]=code;
  fr_ring_val[fr_ring_head]=val;
  fr_ring_head=(uint8_t)((fr_ring_head+1)%FR_RING_N);
}
int fr_ring_n(void){ return fr_ring_cnt; }
void fr_ring_get(int idx, uint32_t *cyc, uint16_t *code, int32_t *val){
  int start=(fr_ring_head+FR_RING_N-fr_ring_cnt)%FR_RING_N;
  int p=(start+idx)%FR_RING_N;
  *cyc=fr_ring_cyc[p]; *code=fr_ring_code[p]; *val=fr_ring_val[p];
}
static uint32_t fr_prev_seq[3]; static int32_t fr_prev_val[3];
static uint8_t fr_has_prev[3], fr_prev_cls[3];
uint32_t fr_cls_count[3][5], fr_gate_count[3][7], fr_missed[3];
uint32_t fr_stale_events[3], fr_rej_count[3][3];
uint8_t fr_snapshot(int i, uint32_t seq, int32_t val, uint32_t age_us, uint8_t gate){
  uint8_t cls;
  if(gate<=6) fr_gate_count[i][gate]++;
  if(seq==0){ cls=0; }
  else if(!fr_has_prev[i]){ cls=1; }
  else{
    uint32_t d=fr_seq_delta(fr_prev_seq[i], seq);
    if(d==0) cls=(age_us>FR_STALE_US)?4:3;
    else{ if(d>1) fr_missed[i]+=d-1; cls=(val==fr_prev_val[i])?2:1; }
  }
  if(cls==4 && fr_prev_cls[i]!=4) fr_stale_events[i]++;
  fr_cls_count[i][cls]++;
  fr_prev_cls[i]=cls;
  if(seq!=0){ fr_prev_seq[i]=seq; fr_prev_val[i]=val; fr_has_prev[i]=1; }
  return cls;
}
void fr_reject(int i, uint8_t type, uint32_t cyc, int32_t val){
  if(!fr_enabled || i<0 || i>2 || type>2) return;
  fr_rej_count[i][type]++;
  fr_ring_push(cyc, (uint16_t)(16+i*4+type), val);
}
uint32_t fr_pwm_count[4], fr_pwm_cmd_cyc[4], fr_pwm_ccr_cyc[4];
uint8_t fr_pwm_src[4]; int fr_pwm_last_motor=-1;
uint32_t fr_pwm_last_ccr_cyc;
uint8_t fr_pwm_zero(int m, uint8_t prev_nonzero, uint32_t cmd_cyc, uint32_t ccr_cyc, uint8_t src){
  if(!fr_enabled || m<0 || m>3 || !prev_nonzero) return 0;
  fr_pwm_count[m]++; fr_pwm_cmd_cyc[m]=cmd_cyc; fr_pwm_ccr_cyc[m]=ccr_cyc;
  fr_pwm_src[m]=src; fr_pwm_last_motor=m; fr_pwm_last_ccr_cyc=ccr_cyc;
  fr_ring_push(ccr_cyc, (uint16_t)(48+m*4+src), (int32_t)fr_cyc_diff_us(ccr_cyc,cmd_cyc));
  return 1;
}
uint8_t fr_volt_quality(uint32_t seq, uint32_t age_s){
  if(seq==0) return 0;            /* NEVER */
  return (age_s>70u)?2:1;         /* UNTRUSTED_NO_CRC[_STALE], never trusted */
}
uint8_t fr_hist_bucket(uint32_t us){
  static const uint32_t lim[17]={40000u,60000u,80000u,100000u,125000u,150000u,175000u,200000u,225000u,250000u,275000u,300000u,325000u,350000u,400000u,500000u,750000u}; /* Sec.55 fine buckets, 25ms in 100-350ms */
  uint8_t b=0; while(b<17 && us>=lim[b]) b++; return b;
}
uint32_t fr_frames[3], fr_lat_sum[3], fr_lat_max[3];
uint32_t fr_int_n[3], fr_int_sum[3], fr_int_max[3];
uint16_t fr_hist[3][18];
void fr_agg_frame(int i, uint32_t lat_us, uint32_t int_us, uint8_t has_int){
  if(!fr_enabled || i<0 || i>2) return;
  fr_frames[i]++; fr_lat_sum[i]+=lat_us;
  if(lat_us>fr_lat_max[i]) fr_lat_max[i]=lat_us;
  if(has_int){ uint8_t b=fr_hist_bucket(int_us);
    fr_int_n[i]++; fr_int_sum[i]+=int_us;
    if(int_us>fr_int_max[i]) fr_int_max[i]=int_us;
    if(fr_hist[i][b]<0xFFFF) fr_hist[i][b]++; }
}
uint32_t fr_tick_n, fr_tick_sum, fr_tick_max;
void fr_tick_agg(uint32_t int_us){
  if(!fr_enabled) return;
  fr_tick_n++; fr_tick_sum+=int_us;
  if(int_us>fr_tick_max) fr_tick_max=int_us;
}
void fr_reset(void){
  int i,j;
  fr_ring_head=0; fr_ring_cnt=0; fr_ring_ovf=0;
  fr_tick_n=0; fr_tick_sum=0; fr_tick_max=0; fr_pwm_last_motor=-1;
  fr_pwm_last_ccr_cyc=0;
  for(i=0;i<3;i++){ fr_has_prev[i]=0; fr_prev_cls[i]=0; fr_missed[i]=0;
    fr_stale_events[i]=0; fr_frames[i]=0; fr_lat_sum[i]=0; fr_lat_max[i]=0;
    fr_int_n[i]=0; fr_int_sum[i]=0; fr_int_max[i]=0;
    for(j=0;j<5;j++) fr_cls_count[i][j]=0;
    for(j=0;j<7;j++) fr_gate_count[i][j]=0;
    for(j=0;j<3;j++) fr_rej_count[i][j]=0;
    for(j=0;j<18;j++) fr_hist[i][j]=0; }
  for(i=0;i<4;i++){ fr_pwm_count[i]=0; fr_pwm_cmd_cyc[i]=0;
    fr_pwm_ccr_cyc[i]=0; fr_pwm_src[i]=0; }
}
/* END FRESH BLOCK */

static void sg_revoke_plan(void);
static void sg_zero_all(void);
static float total_speed_factor;
// Subroutine -----------------------------------------------------
void ActuatorSystem_Init(void);
void ActuatorSystem_Update(void);
static void gl_init_tick(uint32_t now);
static void gl_snapshot_seg_end(void);
static uint8_t gl_clear_fault(void);
SystemState ActuatorSystem_GetState(void);
static void InitActuator(Actuator* actuator);
static void InitActuator_Nonstop(Actuator* actuator);
static void FinishMotion(void);
static void HandleSystemError(void);
void Actuator_Output_Limiter(Actuator* actuator, int8_t output, uint8_t mode);
void CalculateSyncFactor(void);


// Code -----------------------------------------------------------
void Actuator_Control_Init(void)
{
	Actuator_debug = 0;
	ActuatorSystem_Init();
    current_state = SYSTEM_IDLE;
    sg_reset();
    total_speed_factor = 1;
    gl_init_tick(HAL_GetTick());
}

void Actuator_Set_Debug(uint8_t enable)
{
	if(enable !=0)
		Actuator_debug = 1;
	else
		Actuator_debug = 0;
}

void Actuator_Set_Total_Speed(float speed)
{
	if(speed>1)
		speed = 1;	//Maximum 1
	if(speed < 0)
		speed = 0.1;	//Minimum 0.1
	total_speed_factor = speed;
}

void Actuator_Set_Soft_Start(void)
{
    vertical_actuator.soft_start_counter = 10;	//20;
    tilt_actuator.soft_start_counter = 5;
}

/********************************************************************
 * void Actuator_Control_Handler(void)
 * @brief  use pid control actuator to target position
 * 			should call this function in every main loop
 *
 *******************************************************************/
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

// 位置式PID - 用于位置环
static float PositionPID(PID_Controller* pid, float error, float dt) {
    const float MAX_INTEGRAL = 1000.0f;
    const float DEAD_ZONE = 0.1f;

    // 死区控制
    if (fabsf(error) < DEAD_ZONE) {
        error = 0;
        pid->integral = 0;
    }

    // 积分项计算（带抗饱和）
    if (fabsf(pid->integral) < MAX_INTEGRAL) {
        pid->integral += error * dt;
    }

    // 微分项计算（带低通滤波）
    float derivative = (error - pid->prev_error) / dt;
    static float filtered_derivative = 0;
    filtered_derivative = 0.1f * derivative + 0.9f * filtered_derivative;

    pid->prev_error = error;

    return pid->kp * error +
           pid->ki * pid->integral +
           pid->kd * filtered_derivative;
}

// 增量式PID - 用于速度环
static float IncrementalPID(PID_Controller* pid, float error, float dt) {
    // 计算增量
    float delta_output = pid->kp * (error - pid->last_error) +
                        pid->ki * error +
                        pid->kd * (error - 2 * pid->last_error + pid->prev_error);

    // 更新误差
    pid->prev_error = pid->last_error;
    pid->last_error = error;

    // 累加输出
    pid->last_output += delta_output;

    // 输出限幅
    if (pid->last_output > MAX_OUTPUT) pid->last_output = MAX_OUTPUT;
    if (pid->last_output < MIN_OUTPUT) pid->last_output = MIN_OUTPUT;

    return pid->last_output;
}

// 读取位置传感器
static float ReadPositionSensor(Actuator* actuator) {
    // 实现位置传感器读取逻辑
    return (float)Encoder_Read(actuator->id);
}

// 设置执行器速度
static void SetActuatorSpeed(Actuator* actuator, float speed) {
//    const float MAX_ACCELERATION = 50.0f; // 最大加速度限制
//    float dt = (HAL_GetTick() - actuator->last_update_time) / 1000.0f;
//
//    // 加速度限制
//    float speed_change = speed - actuator->current_speed;
//    float max_speed_change = MAX_ACCELERATION * dt;
//
//    if (fabsf(speed_change) > max_speed_change) {
//        speed = actuator->current_speed +
//                (speed_change > 0 ? max_speed_change : -max_speed_change);
//    }

    // 速度限幅
    speed = fminf(fmaxf(speed, -100), 100);	//maximum 100% duty cycle

//    // 软启动处理
//    if (actuator->current_speed == 0 && fabsf(speed) > 0) {
//        // 从静止启动时使用较小的初始速度
//        speed = (speed > 0) ? MIN_START_SPEED : -MIN_START_SPEED;
//    }
//
//    // 接近目标位置时的减速处理
//    float position_error = fabsf(actuator->target_position - actuator->current_position);
//    if (position_error < SLOW_DOWN_THRESHOLD) {
//        float slow_down_factor = position_error / SLOW_DOWN_THRESHOLD;
//        speed *= slow_down_factor;
//    }

    actuator->prev_output = speed;
    // 更新电机输出
    Motor_Set_Output(actuator->id, speed);
}

// 初始化系统
void ActuatorSystem_Init(void) {
    printf("BUILD elder-batch1-vmaster\n");
    // 初始化垂直执行器
	vertical_actuator.id = VER_MOTOR;
	vertical_actuator.max_acceleration = 5;	//10;	//output delta
    vertical_actuator.max_speed = 3150; //100%,   //1439;	//50%
    vertical_actuator.min_speed = -3150;
    vertical_actuator.max_position = 16223;
    vertical_actuator.min_position = 0;
    vertical_actuator.position_pid.kp = 1.0;	//0.1;	//0.2;
    vertical_actuator.position_pid.ki = 0.0;
    vertical_actuator.position_pid.kd = 0.01;
    vertical_actuator.speed_pid.kp = 1.0;
    vertical_actuator.speed_pid.ki = 0.0;
    vertical_actuator.speed_pid.kd = 0.0;
    vertical_actuator.soft_start_counter = 10;
    vertical_actuator.look_ahead_distance = 600;	//400;
    vertical_actuator.target_tolerance = 100;


    // 初始化水平执行器
    horizontal_actuator.id = HOR_MOTOR;
    horizontal_actuator.max_acceleration = 80;	//output delta
    horizontal_actuator.max_speed = 1700;	//100%		//733;	//50%
    horizontal_actuator.min_speed = -1700;
    horizontal_actuator.max_position = 6077;
    horizontal_actuator.min_position = 0;
    horizontal_actuator.position_pid.kp = 1.2;	//1.0;
    horizontal_actuator.position_pid.ki = 0.0;
    horizontal_actuator.position_pid.kd = 0.01;
    horizontal_actuator.speed_pid.kp = 1.2;
    horizontal_actuator.speed_pid.ki = 0.0;
    horizontal_actuator.speed_pid.kd = 0.0;
    horizontal_actuator.soft_start_counter = 0;
    horizontal_actuator.look_ahead_distance = 100;
    horizontal_actuator.target_tolerance = 30;

    // 初始化倾斜执行器
    tilt_actuator.id = TILT_MOTOR;
    tilt_actuator.max_acceleration = 40;	//output delta
    tilt_actuator.max_speed = 130;	//100%	//60;	//50%
    tilt_actuator.min_speed = -130;
    tilt_actuator.max_position = 513;
    tilt_actuator.min_position = 75;	//0;
    tilt_actuator.position_pid.kp = 1.5;	//1.0;
    tilt_actuator.position_pid.ki = 0.0;
    tilt_actuator.position_pid.kd = 0.01;
    tilt_actuator.speed_pid.kp = 2.0;	//1.5;
    tilt_actuator.speed_pid.ki = 0.0;
    tilt_actuator.speed_pid.kd = 0.0;
    tilt_actuator.soft_start_counter = 5;
    tilt_actuator.look_ahead_distance = 50;
    tilt_actuator.target_tolerance = 20;

    // 初始化硬件定时器和传感器
}

static void sg_zero_all(void)
{
    SetActuatorSpeed(&vertical_actuator, 0);
    SetActuatorSpeed(&horizontal_actuator, 0);
    SetActuatorSpeed(&tilt_actuator, 0);
    Motor_Set_Output(LATCH_MOTOR, 0);   /* LATCH in four-output cut */
}

void ActuatorSystem_Stop(void)
{
    /* Spec Sec.51: STOP revokes the active plan/phase/retry and
       blocks every nonzero write (incl. LATCH, manual, debug,
       auto-lock, timer/late commands) until a new command
       successfully builds a new plan. STOP does NOT clear a FAULT
       latch: faultack is a separate event from the next RUN. */
    sg_stop();
    sg_revoke_plan();
    sg_zero_all();
    current_state = (sg_state==SG_FAULT) ? SYSTEM_ERROR : SYSTEM_STOPPED;
    if((Lifter_Error_Debug!=0) || (Actuator_debug!=0))
    {
    	printf("stop target \n");
    }
	if((GPIO_Get_Sensor() & ESTOP_KEY)==0)
		LED_RS485_Color(LED_GREEN_COLOR,10);
    gl_snapshot_seg_end();
}

void ActuatorSystem_Pause(void)
{
    /* Pause revokes the active plan/output; task data is retained
       by the task layer. Resume replans from fresh position. */
    sg_pause();
    sg_revoke_plan();
    sg_zero_all();
    current_state = (sg_state==SG_FAULT) ? SYSTEM_ERROR : SYSTEM_PAUSE;
    gl_snapshot_seg_end();
}

uint8_t Actuator_Fault_Acknowledge(void)
{
    /* Separate event from RUN (Sec.51.1): unlock only, zero output,
       no motion. A still-bad encoder re-faults on its own. */
    if(!sg_fault_ack()) return 0;
    gl_clear_fault();
    sg_revoke_plan();
    sg_zero_all();
    current_state = SYSTEM_STOPPED;
    printf("FAULT ACK: unlocked, not started\n");
    return 1;
}

void Actuator_Estop_Set(uint8_t held)
{
    uint8_t was = sg_estop_held;
    sg_estop_set(held);
    if(held && !was){
        sg_revoke_plan();
        sg_zero_all();
        current_state = (sg_state==SG_FAULT) ? SYSTEM_ERROR : SYSTEM_STOPPED;
        gl_snapshot_seg_end();
    }
}

void Actuator_Resume_Arm(void){ sg_resume_arm(); }
void Actuator_Resume_Stand(void){
    sg_resume_stand();
    if(sg_state==SG_IDLE) current_state = SYSTEM_IDLE;
}

uint8_t Actuator_Output_Authorized(uint8_t motor, int8_t output)
{
    /* Motor-layer last defense (source unknown there): nonzero
       passes only in IDLE (manual/auto) or RUNNING (plan); source
       separation is enforced at the manual/auto entry points. */
    (void)motor;
    if(output==0) return 1;
    return (sg_state==SG_IDLE || sg_state==SG_RUNNING);
}

void Actuator_Auto_Lock_Output(int8_t output)
{
    if(!sg_output_allowed(SG_SRC_AUTO, output)){
        if(output!=0) printf("auto-lock refused: stop contract\n");
        Motor_Set_Output(LATCH_MOTOR, 0);
        return;
    }
    Motor_Set_Output(LATCH_MOTOR, output);
}


/* Batch1: V-master plan state */
static uint32_t b1_seg_start=0, b1_seg_T=1000;
static float b1_start[3], b1_dist[3], b1_cruise_duty[3], b1_last_pos[3], b1_vel[3]; static float b1_v_duty_prev; static float b1_v_ramp0;
static uint8_t b1_done[3], b1_cut[3], b1_still[3], b1_fault[3], b1_degraded[3];
static uint8_t b1_redrive_budget[3];
static float b1_settle_ms[3], b1_settle_ref[3];
/* T stall window state (tilt landing fix): net-progress window, T only. */
static float b1_t_stall_ref=0;
static uint32_t b1_t_stall_start=0;
static int b1_t_stall_dir=0;
static float b1_t_boost=0;
static float b1_speed_pct=50;
static float b1_clamp(float v,float lo,float hi){return v<lo?lo:(v>hi?hi:v);}
static float b1_v_cruise(float pct,int up){ if(pct<=30.5f) return up?780:1100; if(pct>=99.5f) return up?2700:2900; return up?1400:1600; } /* 30.5: 0.3f*100>30 */
static float b1_h_cruise(float pct){ if(pct<=30.5f) return 550; if(pct>=99.5f) return 1700; return 900; }
/* T speed planning (user correction 2026-12-08 17:57): T is the
   slowest actuator and must chase the others to synchronize, not
   scale down with overall speed%. Planning cap is the calibrated
   safe maximum (direction-specific, speed%-independent); segment
   duration extends only when T at full chase cannot keep up.
   Duty feedforward tracks required vt=|Tdist|/duration.
   Calibrated 2026-12-08 empty load (TF seg 1562, relay capture):
   duty 48-49 -> 49-58 counts/s, 68-74 -> 73-92, 84-91 -> 93-110,
   landing within +/-6 at 154/369; safe planning max 80 both
   directions, FF base12/k0.7 (vt80 -> duty68). */
#ifndef CC_T_MAX_POS_SPEED
#define CC_T_MAX_POS_SPEED 80.0f
#endif
#ifndef CC_T_MAX_NEG_SPEED
#define CC_T_MAX_NEG_SPEED 80.0f
#endif
#ifndef CC_T_FF_BASE
#define CC_T_FF_BASE 12.0f
#endif
#ifndef CC_T_FF_K
#define CC_T_FF_K 0.7f
#endif
/* Anti-stiction duty floor: panel wp2/wp5 (TF seg 1565) showed
   sync-vt feedforward duty ~20-25 cannot break T stiction and the
   stall window degraded T (rem=61/-104). Floor keeps chase duty
   above breakaway; progress-error correction still trims +/-10. */
#ifndef CC_T_DUTY_FLOOR
#define CC_T_DUTY_FLOOR 44.0f
#endif
static float b1_t_max_speed(float dist){ return dist>=0?CC_T_MAX_POS_SPEED:CC_T_MAX_NEG_SPEED; }
/* ---- Tilt landing fix (spec 2026-12-08, user-approved 17:50; RED
   tools/replay_tilt.py commit bf2b7a7): T-only terminal approach cap
   plus window net-progress stall detection. The shared H/T cap
   (rem<700, low=28) always bound on the 312-count T span, holding
   output at 27-33.5 and speed at 8-11 counts/s vs planned 35; the
   per-tick still detector then misclassified ~1 count/tick slow
   motion as stall. T cap now bites only in a short terminal zone
   (direction-specific low/k/zone/floor, monotonic decel, anti-
   stiction floor); H cap formula/params verbatim unchanged, V
   cut/coast untouched. T stall: net progress toward target over
   CC_T_STALL_WIN_MS must exceed CC_T_STALL_MIN_PROGRESS counts,
   else redrive/degraded as before; V/H per-tick still detector
   unchanged. Calibration variants override CC_T_* at compile time
   (-DCC_T_POS_LOW=... etc.); restore = rebuild with defaults. */
#ifndef CC_T_POS_LOW
#define CC_T_POS_LOW 30.0f
#endif
#ifndef CC_T_POS_K
#define CC_T_POS_K 0.25f
#endif
#ifndef CC_T_POS_ZONE
#define CC_T_POS_ZONE 90.0f
#endif
#ifndef CC_T_POS_FLOOR
#define CC_T_POS_FLOOR 26.0f
#endif
#ifndef CC_T_NEG_LOW
#define CC_T_NEG_LOW 30.0f
#endif
#ifndef CC_T_NEG_K
#define CC_T_NEG_K 0.25f
#endif
#ifndef CC_T_NEG_ZONE
#define CC_T_NEG_ZONE 90.0f
#endif
#ifndef CC_T_NEG_FLOOR
#define CC_T_NEG_FLOOR 26.0f
#endif
#ifndef CC_T_STALL_WIN_MS
#define CC_T_STALL_WIN_MS 1000
#endif
#ifndef CC_T_STALL_MIN_PROGRESS
#define CC_T_STALL_MIN_PROGRESS 2.0f
#endif
static float b1_t_cap(float dir,float rem_along,float *zone){
  float low=(dir>0)?CC_T_POS_LOW:CC_T_NEG_LOW;
  float k=(dir>0)?CC_T_POS_K:CC_T_NEG_K;
  float floor_duty=(dir>0)?CC_T_POS_FLOOR:CC_T_NEG_FLOOR;
  float cap=low+rem_along*k;
  if(cap<floor_duty) cap=floor_duty;
  *zone=(dir>0)?CC_T_POS_ZONE:CC_T_NEG_ZONE;
  return cap;
}
/* ---- Done-latch fix, Phase 2 step 1: gated-position layer (spec §3.1) ----
   One glitch-rejected (gated) position per axis, computed once per Update
   tick from the raw encoder reading. Steps 2-5 consume it; this step only
   builds the layer and feeds it (no control decision changes yet).
   Constants are the plan's fixed values, measured on round-6 run 1
   (spec §1.4): max legitimate per-tick |d| V 235 / H 318 / T 8 counts;
   glitch value 1671 (V encoder only: H genuinely passes through
   1661-1681 and H/T never read 1671 in 5,857 + 4,641 BM rows, so the
   1671-specific rules are V-only, matching logic_new in
   tools/replay_gated.py). E4 verdict (step 0): no wrap in range, gate
   deltas are LINEAR, no modular arithmetic.
   Rules, in the order logic_new applies them (any divergence between
   this C code and logic_new on the replay is a bug in one of the two):
   1. frozen-run tracking on the raw stream (|d|<=2 runs);
   2. power-up INIT: 5 mutually consistent samples (each within D0 of
      the previous, all within +-2 of the first) before the gate arms;
      the first sample after boot is never trusted alone;
   3. known-bad value (V only): |raw-1671|<=10 rejected while
      |last_good-1671|>100;
   4. slew gate: |raw-last_good| <= allowance, allowance =
      min(D0(dt) + v_plan*age*dt, 2*D0), D0(dt) =
      max(1.5*max_legit|d|, 2*v_max*dt), dt = measured tick interval;
   5. ambiguous-zone consistency (V only, samples within +-10 of 1671
      while |last_good-1671|<=D0): the sample must agree with the
      extrapolation from the last two good samples within one axis
      tolerance (REVISION 1: scoped to 1671-valued samples only; the
      plan-literal form rejected genuine stale-read recovery jumps);
   6. constant-value suspect (REVISION 3: zone-scoped to
      |last_good-1671|<=D0): a >=3-tick near-identical raw run while a
      non-zero duty is commanded and expected motion exceeds tolerance
      is rejected as "frozen";
   7. candidate resync (NOT "N agreeing samples"): while rejecting,
      track a candidate; 3 consecutive steps each <=D0 from the
      previous candidate, moving in the planned direction, resync
      last_good to the candidate. A constant 1671 run never resyncs
      (zero step, no planned-direction motion).
   7b. known-bad constant exit (spec Sec.46, 2026-12-16 b01a-panel
      TF3038: genuine V coast landing inside 1671+-10, last_good 1802,
      genuine 1672/1671 slew-plausible yet rule 3 rejected every tick
      and rule 7 has no constant exit -> N_FAULT; encoder proven
      following afterwards): reason=1 rejections only, duty_prev==0,
      raw constant within +-2 of the run's first value and
      slew-plausible (|raw-last_good| <= D0, fixed: persistence must
      not manufacture plausibility via the age-growing allowance) for
      GL_KB_CONST_N=10 ticks re-anchor last_good to raw (KBRESYNC
      line). Motion (duty!=0), far jumps (>allowance, cap 2*D0) and
      short bursts keep the old behaviour (far = >D0=580 at 100 ms tick); the known garbage frame
      never reaches here (Encoder.c M1 raw>65535 rejects it before
      Value) and rule 6 still faults a stuck-at-1671 encoder once
      motion is commanded after a re-anchor.
   8. N_FAULT = 15 ticks with no valid sample -> gate fault (latched
      here; the motion-level FAULT terminal state is step 5).
   A rejected sample never updates last_good (rule 7b re-anchor
   excepted); the gated position holds
   the last good value and its age (ticks) is counted. RAM: small
   static state only (~200 B; bss ceiling 17,000 B).
   BEGIN GATE BLOCK -- tools/check_c_gate.py extracts this region
   verbatim and compiles it on host against logic_new; keep it
   self-contained (only <math.h> float ops, no HAL calls). */
#define GL_N_FAULT 15
#define GL_N_INIT 5
#define GL_KB_CONST_N 10
#define GL_GLITCH_VALUE 1671.0f
static float gl_last_good[3], gl_prev_good[3];
static uint8_t gl_age[3];
static uint8_t gl_init_done[3];
static float gl_init_samples[3][GL_N_INIT];
static uint8_t gl_init_n[3];
static uint8_t gl_gate_fault[3];
static uint32_t gl_gate_fault_tick[3];
static float gl_cand[3], gl_cand_prev[3];
static float gl_kb_val[3];
static uint8_t gl_kb_run[3];
static uint8_t gl_cand_run[3], gl_cand_valid[3];
static float gl_prev_raw[3];
static uint8_t gl_frozen_run[3], gl_has_prev_raw[3];
static uint16_t gl_reject_count[3];
static float gl_gated[3];
static uint8_t gl_accepted[3];
static uint8_t gl_last_reason[3]; /* Sec.53 observation only */
static float gl_prev_duty[3];
static uint32_t gl_last_update_tick;
static void gl_init_tick(uint32_t now){ gl_last_update_tick=now; }
static float gl_d0(int i, float dt_s){
  static const float maxlegit[3]={235.0f,318.0f,8.0f};
  static const float vmax2[3]={5800.0f,3400.0f,180.0f};
  float a=1.5f*maxlegit[i], b=vmax2[i]*dt_s;
  return a>b?a:b;
}
/* Feed one raw sample; returns the gated position. Sets gl_accepted[i]
   (1 = sample accepted / resynced, 0 = rejected / init / fault) and
   gl_gated[i]. Mirrors Gate.update() in tools/replay_gated.py. */
static float gl_update(int i, float raw, uint32_t tick, float dt_s, float v_plan, int dir_plan, float duty_prev, float expected_motion){
  float tol=(i==0)?100.0f:((i==1)?30.0f:20.0f);
  float d0v=gl_d0(i,dt_s);
  if(gl_has_prev_raw[i] && fabsf(raw-gl_prev_raw[i])<=2.0f) gl_frozen_run[i]++;
  else gl_frozen_run[i]=1;
  gl_prev_raw[i]=raw; gl_has_prev_raw[i]=1;
  if(!gl_init_done[i]){
    if(gl_init_n[i]==0){ gl_init_samples[i][0]=raw; gl_init_n[i]=1; }
    else{
      float prev=gl_init_samples[i][gl_init_n[i]-1];
      float first=gl_init_samples[i][0];
      if(fabsf(raw-prev)<=d0v && fabsf(raw-first)<=2.0f){ gl_init_samples[i][gl_init_n[i]]=raw; gl_init_n[i]++; }
      else{ gl_init_samples[i][0]=raw; gl_init_n[i]=1; }
    }
    if(gl_init_n[i]>=GL_N_INIT){
      gl_init_done[i]=1;
      gl_prev_good[i]=gl_init_samples[i][GL_N_INIT-2];
      gl_last_good[i]=gl_init_samples[i][GL_N_INIT-1];
      gl_age[i]=0;
      gl_gated[i]=gl_last_good[i];
      gl_accepted[i]=0;
      return gl_gated[i];
    }
    gl_accepted[i]=0;
    gl_gated[i]=raw;
    return gl_gated[i];
  }
  if(gl_gate_fault[i]){ gl_accepted[i]=0; gl_gated[i]=gl_last_good[i]; return gl_gated[i]; }
  uint8_t reason=0;
  float allowance=d0v+v_plan*(float)gl_age[i]*dt_s;
  float cap=2.0f*d0v; if(allowance>cap) allowance=cap;
  if(i==0 && fabsf(raw-GL_GLITCH_VALUE)<=10.0f && fabsf(gl_last_good[i]-GL_GLITCH_VALUE)>100.0f) reason=1;
  if(reason==0 && fabsf(raw-gl_last_good[i])>allowance) reason=2;
  if(reason==0 && i==0 && fabsf(raw-GL_GLITCH_VALUE)<=10.0f && fabsf(gl_last_good[i]-GL_GLITCH_VALUE)<=d0v){
    float pred=gl_last_good[i]+(gl_last_good[i]-gl_prev_good[i]);
    if(fabsf(raw-pred)>tol) reason=3;
  }
  if(reason==0 && gl_frozen_run[i]>=3 && duty_prev!=0.0f && expected_motion>tol && fabsf(gl_last_good[i]-GL_GLITCH_VALUE)<=d0v) reason=4;
  gl_last_reason[i]=reason;
  if(reason!=0){
    if(reason==1 && duty_prev==0.0f && fabsf(raw-gl_last_good[i])<=d0v){
      if(gl_kb_run[i]==0 || fabsf(raw-gl_kb_val[i])>2.0f){ gl_kb_val[i]=raw; gl_kb_run[i]=1; }
      else gl_kb_run[i]++;
      if(gl_kb_run[i]>=GL_KB_CONST_N){
        printf("GLITCH KBRESYNC V tick=%lu from=%.0f to=%.0f\n",(unsigned long)tick,gl_last_good[i],raw);
        gl_prev_good[i]=raw; gl_last_good[i]=raw; gl_age[i]=0;
        gl_cand_valid[i]=0; gl_cand_run[i]=0; gl_kb_run[i]=0;
        gl_last_reason[i]=0; gl_accepted[i]=1; gl_gated[i]=raw; return raw;
      }
    }else gl_kb_run[i]=0;
    gl_age[i]++;
    gl_reject_count[i]++;
    uint8_t resync=0;
    if(!gl_cand_valid[i]){ gl_cand[i]=raw; gl_cand_valid[i]=1; gl_cand_run[i]=1; }
    else{
      float step=raw-gl_cand[i];
      if(fabsf(step)<=d0v && dir_plan!=0 && step*(float)dir_plan>0.0f){
        gl_cand_prev[i]=gl_cand[i]; gl_cand[i]=raw; gl_cand_run[i]++;
        if(gl_cand_run[i]>=3){
          gl_prev_good[i]=gl_cand_prev[i]; gl_last_good[i]=gl_cand[i]; gl_age[i]=0;
          gl_cand_valid[i]=0; gl_cand_run[i]=0; resync=1;
        }
      }else{ gl_cand[i]=raw; gl_cand_run[i]=1; }
    }
    if(gl_age[i]>=GL_N_FAULT && !gl_gate_fault[i]){ gl_gate_fault[i]=1; gl_gate_fault_tick[i]=tick; }
    if(resync){ gl_accepted[i]=1; gl_gated[i]=gl_last_good[i]; return gl_gated[i]; }
    gl_accepted[i]=0; gl_gated[i]=gl_last_good[i]; return gl_gated[i];
  }
  gl_prev_good[i]=gl_last_good[i];
  gl_last_good[i]=raw;
  gl_age[i]=0;
  gl_cand_valid[i]=0; gl_cand_run[i]=0; gl_kb_run[i]=0;
  gl_accepted[i]=1; gl_gated[i]=raw;
  return raw;
}
/* END GATE BLOCK */
/* Freshness snapshot/dump wrappers (spec Sec.53): observation only.
   Load field: load_kg=30 mount=unrecorded posture=unrecorded
   max_kg=80 (user 2026-12-16 22:39; mount/posture not recorded).
   Voltage quality strings: NEVER / UNTRUSTED_NO_CRC /
   UNTRUSTED_NO_CRC_STALE (BMS CRC unimplemented, never trusted).
   Recv stamps are handler-accept proxy, not UART hardware time;
   PWM electrical stop unknown (pin not measured). */
#include "BMS.h"
static uint32_t fr_snap_k, fr_prev_tick_cyc;
static uint8_t fr_snap_cls[3], fr_snap_gate[3];
static uint32_t fr_snap_age[3], fr_tick_int_us;
uint8_t Actuator_Fresh_Enabled(void){ return fr_enabled; }
void Fresh_Pwm_Zero(uint8_t motor_id, uint8_t prev_nonzero, uint32_t cmd_cyc, uint8_t src){
  int m=(motor_id==1)?0:((motor_id==2)?1:((motor_id==3)?2:3));
  fr_pwm_zero(m, prev_nonzero, cmd_cyc, DWT->CYCCNT, src);
}
void Fresh_Volt_Event(uint32_t cyc, int32_t volt_cv){
  fr_ring_push(cyc, 64, volt_cv);
}
static void fr_snapshot_tick(void){
  uint32_t now_cyc=DWT->CYCCNT; int i;
  if(fr_prev_tick_cyc) fr_tick_int_us=fr_cyc_diff_us(now_cyc, fr_prev_tick_cyc);
  fr_prev_tick_cyc=now_cyc;
  if(!fr_enabled) return;
  fr_tick_agg(fr_tick_int_us); fr_snap_k++;
  for(i=0;i<3;i++){
    uint32_t seq=encoder.Fresh_Seq[i];
    uint8_t gate, prev_cls=fr_snap_cls[i];
    fr_snap_age[i]=seq?fr_cyc_diff_us(now_cyc, encoder.Fresh_RecvCyc[i]):0;
    if(!gl_init_done[i]) gate=5;
    else if(gl_gate_fault[i]) gate=6;
    else if(gl_accepted[i]) gate=0;
    else gate=gl_last_reason[i]?gl_last_reason[i]:2;
    fr_snap_gate[i]=gate;
    fr_snap_cls[i]=fr_snapshot(i, seq, (int32_t)encoder.Value[i], fr_snap_age[i], gate);
    if(fr_snap_cls[i]==4 && prev_cls!=4)
      fr_ring_push(now_cyc, (uint16_t)(32+i*4), (int32_t)fr_snap_age[i]);
  }
}
static void fr_print_fr(void){
  uint32_t now_cyc=DWT->CYCCNT; int i;
  int32_t pwm_age=(fr_pwm_last_motor>=0)?(int32_t)fr_cyc_diff_us(now_cyc, fr_pwm_last_ccr_cyc):-1;
  int32_t volt_age=bms.Fresh_Seq?(int32_t)(fr_cyc_diff_us(now_cyc, bms.Fresh_RecvCyc)/1000000u):-1;
  printf("FR,%lu,%lu,%lu", (unsigned long)HAL_GetTick(),
    (unsigned long)fr_snap_k, (unsigned long)fr_tick_int_us);
  for(i=0;i<3;i++)
    printf(",%lu,%lu,%d,%d", (unsigned long)encoder.Fresh_Seq[i],
      (unsigned long)fr_snap_age[i], fr_snap_cls[i], fr_snap_gate[i]);
  printf(",%ld,%d,%ld,%d,%lu\n", (long)pwm_age, bms.Fresh_VoltCv,
    (long)volt_age, fr_volt_quality(bms.Fresh_Seq, volt_age<0?0:(uint32_t)volt_age),
    (unsigned long)fr_ring_ovf);
}
void Actuator_Fresh_Dump(void){
  int i,j; uint32_t now_cyc=DWT->CYCCNT;
  int32_t volt_age=bms.Fresh_Seq?(int32_t)(fr_cyc_diff_us(now_cyc, bms.Fresh_RecvCyc)/1000000u):-1;
  uint8_t vq=fr_volt_quality(bms.Fresh_Seq, volt_age<0?0:(uint32_t)volt_age);
  printf("FRESH en=%d load_kg=30 mount=unrecorded ring=%d ovf=%lu\n",
    fr_enabled, fr_ring_n(), (unsigned long)fr_ring_ovf);
  for(i=0;i<3;i++){
    uint32_t head[8]; head[0]=encoder.Fresh_Seq[i]; head[1]=fr_frames[i];
    head[2]=fr_frames[i]?fr_lat_sum[i]/fr_frames[i]:0; head[3]=fr_lat_max[i];
    head[4]=fr_int_n[i]; head[5]=fr_int_n[i]?fr_int_sum[i]/fr_int_n[i]:0;
    head[6]=fr_int_max[i]; head[7]=fr_missed[i];
    printf("FAX,%d", i);
    for(j=0;j<7;j++) printf(",%lu", (unsigned long)head[j]);
    for(j=0;j<18;j++) printf(",%d", fr_hist[i][j]);
    for(j=0;j<3;j++) printf(",%lu", (unsigned long)fr_rej_count[i][j]);
    for(j=0;j<7;j++) printf(",%lu", (unsigned long)fr_gate_count[i][j]);
    for(j=0;j<5;j++) printf(",%lu", (unsigned long)fr_cls_count[i][j]);
    printf(",%lu,%lu\n", (unsigned long)head[7], (unsigned long)fr_stale_events[i]);
  }
  printf("FTICK,%lu,%lu,%lu\n", (unsigned long)fr_tick_n,
    (unsigned long)(fr_tick_n?fr_tick_sum/fr_tick_n:0), (unsigned long)fr_tick_max);
  for(i=0;i<4;i++)
    printf("FPWM,%d,%lu,%d,%lu,%ld\n", i,
      (unsigned long)fr_pwm_count[i], fr_pwm_src[i],
      (unsigned long)(fr_pwm_count[i]?fr_cyc_diff_us(fr_pwm_ccr_cyc[i],fr_pwm_cmd_cyc[i]):0),
      (long)(fr_pwm_count[i]?(int32_t)fr_cyc_diff_us(now_cyc,fr_pwm_ccr_cyc[i]):-1));
  printf("FVOLT,BMS_UART2,%lu,%d,%ld,%s\n",
    (unsigned long)bms.Fresh_Seq, bms.Fresh_VoltCv, (long)volt_age,
    vq==0?"NEVER":(vq==1?"UNTRUSTED_NO_CRC":"UNTRUSTED_NO_CRC_STALE"));
}
void Actuator_Fresh_Set(int mode){
  if(mode==0) fr_set_enabled(0);
  else if(mode==1) fr_set_enabled(1);
  else if(mode==2){ Actuator_Fresh_Dump(); return; }
  else if(mode==3) fr_reset();
  fr_ring_push(DWT->CYCCNT, 80, mode);
  printf("fresh mode=%d en=%d load_kg=30 mount=unrecorded\n", mode, fr_enabled);
}

/* ---- Cut/coast fix (spec 2026-12-08, user-approved 16:47; RED
   tools/replay_cut.py commit 5713ef6): V-axis only (i==0), H/T
   constants and paths verbatim unchanged. Offline RED proved the
   landing spread (width 92, max |err| 114) is tick-quantization at
   ~1500 counts/s approach speed plus single-tick raw velocity
   aliasing; estimator-alone changes no cut sample. Main fix is
   terminal approach-speed management: direction-specific V approach
   cap low + rem*k (scaled by speed tier) so true speed at rem<=300
   falls to <=700 counts/s at the 50% tier, with duty slew limiting
   in the approach zone and an anti-stiction cap floor. Supporting
   fix: V cut-path velocity from a gated-position 3-interval average;
   age>0 (gate rejection) holds the last credible value and held
   samples never enter the history (denominator spans the burst);
   cut still requires gl_age<=2. Coast/bias recalibrated for the
   decelerated working point (down bias 35 at 50% tier, scaled by
   speed tier; A/B mean +24.6 short-side).
   Calibration variants override the CC_V_* macros at compile time
   (-DCC_V_DOWN_LOW=... etc.); restore = rebuild with defaults. */
#ifndef CC_V_DOWN_LOW
#define CC_V_DOWN_LOW 14.0f
#endif
#ifndef CC_V_DOWN_K
#define CC_V_DOWN_K 0.02f
#endif
#ifndef CC_V_UP_LOW
#define CC_V_UP_LOW 24.0f
#endif
#ifndef CC_V_UP_K
#define CC_V_UP_K 0.03f
#endif
#ifndef CC_V_DOWN_COAST_T
#define CC_V_DOWN_COAST_T 0.12f
#endif
#ifndef CC_V_DOWN_BIAS
#define CC_V_DOWN_BIAS 35.0f
#endif
#ifndef CC_V_UP_COAST_T
#define CC_V_UP_COAST_T 0.05f
#endif
#ifndef CC_V_UP_BIAS
#define CC_V_UP_BIAS 30.0f
#endif
#ifndef CC_V_DUTY_SLEW
#define CC_V_DUTY_SLEW 8.0f
#endif
#ifndef CC_V_DOWN_ZONE
#define CC_V_DOWN_ZONE 1800.0f
#endif
#ifndef CC_V_UP_ZONE
#define CC_V_UP_ZONE 900.0f
#endif
/* a4 start-boost defaults (spec 2026-12-09): direction floors
   above the in-situ breakaway band (V+ ~12, V- ~24-30), window
   and move-exit bounds. See b1_axis_duty. */
#ifndef CC_A4_POS_DUTY
#define CC_A4_POS_DUTY 22.0f
#endif
#ifndef CC_A4_NEG_DUTY
#define CC_A4_NEG_DUTY 34.0f
#endif
#ifndef CC_A4_WINDOW_MS
#define CC_A4_WINDOW_MS 600
#endif
#ifndef CC_A4_MOVE_COUNTS
#define CC_A4_MOVE_COUNTS 3.0f
#endif
/* voltage_scale (spec 2026-12-11 §2.5, Refs #4): startup-delay
   compensation variable. Default 1.0; settable via debug `vscale:`
   (setter clamps 0.85-1.20) and readable via `vscale?` / `pid:`.
   Formula is FIXED, tuning changes only this value, never the
   formula: inside the startup window duty_ff x voltage_scale and
   the a4 floor x the same scale; the instant the window exits the
   effective scale returns to 1.0 and cruise duty_ff is never scaled.
   H axis scaling stays closed (spec §6.2). Live BMS sampling is NOT
   wired here: spec §3 needs separate user approval to touch BMS.c,
   so until then the variable is set explicitly and Stage 0 passive
   data collection keeps it at 1.0. */
#ifndef CC_VOLTAGE_SCALE_MIN
#define CC_VOLTAGE_SCALE_MIN 0.85f
#endif
#ifndef CC_VOLTAGE_SCALE_MAX
#define CC_VOLTAGE_SCALE_MAX 1.20f
#endif
static float cc_voltage_scale = 1.0f;
float Actuator_Get_Voltage_Scale(void){ return cc_voltage_scale; }
void Actuator_Set_Voltage_Scale(float v){
  if(v<CC_VOLTAGE_SCALE_MIN) v=CC_VOLTAGE_SCALE_MIN;
  if(v>CC_VOLTAGE_SCALE_MAX) v=CC_VOLTAGE_SCALE_MAX;
  cc_voltage_scale=v;
}
/* V cruise feedforward per-direction scale (spec Sec.27, Refs #4):
   cruise duty_ff = clamp((8+0.03*v_cmd)*vff_dir,12,95). Defaults
   1.000/1.000 tick-equivalent; setter clamps 0.70-1.10. Debug
   vff_up:/vff_down: + ? reads, pid:1 print. a4 floor, ramp start,
   terminal cap/cut and PI unchanged; voltage_scale semantics
   (startup window only) unchanged. */
#ifndef CC_VFF_MIN
#define CC_VFF_MIN 0.70f
#endif
#ifndef CC_VFF_MAX
#define CC_VFF_MAX 1.10f
#endif
static float cc_vff_up = 0.945f; /* adopted Sec.27 Step2 */
static float cc_vff_down = 0.915f; /* adopted Sec.27 Step2 */
float Actuator_Get_Vff_Up(void){ return cc_vff_up; }
void Actuator_Set_Vff_Up(float v){
  if(v<CC_VFF_MIN) v=CC_VFF_MIN;
  if(v>CC_VFF_MAX) v=CC_VFF_MAX;
  cc_vff_up=v;
}
float Actuator_Get_Vff_Down(void){ return cc_vff_down; }
void Actuator_Set_Vff_Down(float v){
  if(v<CC_VFF_MIN) v=CC_VFF_MIN;
  if(v>CC_VFF_MAX) v=CC_VFF_MAX;
  cc_vff_down=v;
}
/* T duty fall-rate limit (spec Sec.28, Refs #4): phase-path T duty
   magnitude may fall at most cc_t_slew duty/tick (0=off, current
   behaviour). Source of the 40<->0-8 pulsing is the err_along<-5
   duty=0 wait (panelE anti-hard-end protection, kept verbatim)
   retriggered by encoder staircase jumps; the reversal slew cap
   0.8*cruise (~32/tick) does not limit the collapse. Rise,
   reversal, H, seg path and terminal cut (returns 0 upstream)
   are untouched. Setter clamps 0-20. Debug tslew:/tslew?. */
#ifndef CC_T_SLEW_MAX
#define CC_T_SLEW_MAX 20.0f
#endif
static float cc_t_slew = 0.0f;
float Actuator_Get_Tslew(void){ return cc_t_slew; }
void Actuator_Set_Tslew(float v){
  if(v<0.0f) v=0.0f;
  if(v>CC_T_SLEW_MAX) v=CC_T_SLEW_MAX;
  cc_t_slew=v;
}
/* T cutoff staircase immunity (spec Sec.32, Refs #4): cruise
   err_along median -4.9 counts puts the err<-5 anti-hard-end
   cutoff at the distribution median, and required mean duty
   (Chi up 28.9 / down 20.1) is below the feedforward-minus-P
   floor, so the bang-bang cutoff is forced speed regulation
   (duty 40<->0-8 pulsing). cc_tcut default 0=off tick-equivalent.
   tcut=1: (i) T err_along eats the alpha-beta filtered position
   (destep extended to T below; terminal cap/cut/done/stall keep
   raw gated), (ii) cutoff threshold -5 -> -8 (3 counts at T max
   80 counts/s = 37 ms < 1 tick protection delay), (iii) phase T
   cruise feedforward scaled per direction cc_tff_up/cc_tff_down
   (defaults 1.000, clamp 0.50-1.10; candidates 0.72/0.64 from
   required mean duty). Seg-path T feedforward unscaled.
   Debug tcut:/tff_up:/tff_down: + ? reads, pid:1 print. */
static float cc_tcut = 1.0f; /* adopted default 2026-12-14 ABAB, spec Sec.32 */
float Actuator_Get_Tcut(void){ return cc_tcut; }
void Actuator_Set_Tcut(float v){
  if(v<0.0f) v=0.0f;
  if(v>1.0f) v=1.0f;
  cc_tcut=v;
}
static float cc_tff_up = 0.72f; /* adopted */
float Actuator_Get_Tff_Up(void){ return cc_tff_up; }
void Actuator_Set_Tff_Up(float v){
  if(v<0.50f) v=0.50f;
  if(v>1.10f) v=1.10f;
  cc_tff_up=v;
}
static float cc_tff_down = 0.64f; /* adopted */
float Actuator_Get_Tff_Down(void){ return cc_tff_down; }
void Actuator_Set_Tff_Down(float v){
  if(v<0.50f) v=0.50f;
  if(v>1.10f) v=1.10f;
  cc_tff_down=v;
}
/* Feedback de-step estimate (spec Sec.29, Refs #4): H duty 3.3 Hz
   sawtooth source is the position P term (0.05) eating the encoder
   staircase gated position; the V/H velocity estimate is already a
   300 ms endpoint difference (the staircase period), so the PI path
   is largely de-stepped. Alpha-beta (steady-state Kalman) filtered
   position, alpha=0.4 beta=0.1 fixed, blended by runtime strength
   cc_destep (adopted default 1.0 Sec.29; 0=off tick-equivalent; clamp 0-1) into the
   V/H position P term ONLY. Cut/coast, terminal cap, done/settle/
   stall, a4 displacement, boost and T (incl. the err_along<-5
   anti-hard-end wait, which filter lag would delay) keep the raw
   gated position. Filter updates on gate-accepted samples only,
   dt = actual interval; residual >300 counts or dt>0.5 s
   re-initialises (jump/resync cannot drag the estimate). Replay
   (44 batches): H Chi sawtooth 2.90/3.40 -> 0.62/0.75 duty, est
   bias within +-2%, lag ~-5 ms. Debug destep:/destep?. */
#ifndef CC_DESTEP_ALPHA
#define CC_DESTEP_ALPHA 0.4f
#endif
#ifndef CC_DESTEP_BETA
#define CC_DESTEP_BETA 0.1f
#endif
static float cc_destep = 1.0f; /* adopted Sec.29 ABAB */
float Actuator_Get_Destep(void){ return cc_destep; }
void Actuator_Set_Destep(float v){
  if(v<0.0f) v=0.0f;
  if(v>1.0f) v=1.0f;
  cc_destep=v;
}
static float cc_destep_x[3], cc_destep_v[3];
static uint32_t cc_destep_tick[3];
static uint8_t cc_destep_valid[3];
static void cc_destep_update(uint32_t now){
  for(int i=0;i<3;i++){
    if(!gl_accepted[i]) continue;
    float dt_s=(float)(now-cc_destep_tick[i])/1000.0f;
    if(!cc_destep_valid[i] || dt_s>0.5f || dt_s<0.01f ||
       fabsf(gl_gated[i]-(cc_destep_x[i]+cc_destep_v[i]*dt_s))>300.0f){
      cc_destep_x[i]=gl_gated[i]; cc_destep_v[i]=0.0f;
      cc_destep_tick[i]=now; cc_destep_valid[i]=1;
      continue;
    }
    float xp=cc_destep_x[i]+cc_destep_v[i]*dt_s;
    float r=gl_gated[i]-xp;
    cc_destep_x[i]=xp+CC_DESTEP_ALPHA*r;
    cc_destep_v[i]+=CC_DESTEP_BETA/dt_s*r;
    cc_destep_tick[i]=now;
  }
}
static float cc_destep_pos(int i){ if((i==2 && cc_tcut<=0.0f) || cc_destep<=0.0f || !cc_destep_valid[i]) return gl_gated[i]; return gl_gated[i]+cc_destep*(cc_destep_x[i]-gl_gated[i]); }
/* V/H output low-pass (spec Sec.30, Refs #4): first-order
   y=a*y+(1-a)*x on the FINAL signed V/H duty in b1_axis_duty,
   downstream of feedforward/position-P/PI/boost/terminal cap/
   min-duty/H slew (ph_prev_signed/b1_v_duty_prev keep pre-filter
   values, upstream logic unchanged). Runtime cc_outlp default
   0=off tick-equivalent, clamp 0-0.9, candidate 0.5 (7-batch
   destep=1 replay: V/H Chi duty amp -16/-22%, step halved,
   group delay 1 tick). T excluded: tslew (Sec.28, default off)
   and the err_along<-5 anti-hard-end cutoff stay unsmoothed --
   low-pass would delay the protective decay. Cut/done/fault
   return 0 upstream and never reach here; zero command, restart
   after a zero-output tick, reversal and plan-init reset the
   state so the output is instant-zero with no tail.
   Debug outlp:/outlp?. */
static float cc_outlp = 0.0f;
float Actuator_Get_Outlp(void){ return cc_outlp; }
void Actuator_Set_Outlp(float v){
  if(v<0.0f) v=0.0f;
  if(v>0.9f) v=0.9f;
  cc_outlp=v;
}
static float cc_outlp_state[3]; /* T slot unused (i>1 passthrough) */
static float cc_outlp_apply(int i, float x){
  if(i>1 || cc_outlp<=0.0f) return x;
  if(x==0.0f){ cc_outlp_state[i]=0.0f; return 0.0f; }
  if(gl_prev_duty[i]==0 || cc_outlp_state[i]*x<0) cc_outlp_state[i]=0.0f;
  cc_outlp_state[i]=cc_outlp*cc_outlp_state[i]+(1.0f-cc_outlp)*x;
  return cc_outlp_state[i];
}
/* Velocity-PI gains (spec 2026-12-11 Sec. 2.1/2.2/2.6, per-axis
   Sec.22 2026-12-14, Refs #4): per-axis kp/ki arrays (kp_v/kp_h/kp_t, ki_v/ki_h/ki_t)
   (index 0=V, 1=H, 2=T), defaults all 0.0, settable via debug
   `kp_all:` / `ki_all:` (broadcast, writes all three axes) or per-axis
   `kp_v:`..`kp_t:` / `ki_v:`..`ki_t:` (setters clamp 0-0.5),
   readable via `kp_all?` / `ki_all?` (three axes), `kp_v?` etc, `pid:1`.
   Defaults all 0 => PI output identically 0 on every axis,
   tick-equivalent to the shared-pair firmware. T gains are stored
   but never act (no windowed estimate, output forced 0).
   Units are RAW, not normalized: Kp_v duty/(counts/s), Ki_v
   duty/(counts/s*s). Plant DC gain K is ~13-16 counts/s per duty, so
   the modulus-optimum Kp_v is ~0.05; Kp=1.0 is ~20x that (a 10
   counts/s error would demand 10 duty and saturate the authority
   cap) and is NOT neutral. The true neutral value is 0.0: PI output
   identically 0, i.e. the pure-feedforward baseline. 1.0 is only a
   small starting value under a NORMALIZED error law (error / v_ref,
   dimensionless), which this spec does NOT use. Formula is FIXED:
   tuning changes only these values, never the formula. The 0-0.5
   setter clamp is a typo guard (~10x the modulus-optimum Kp), not a
   tuning endorsement; Stage 0 MO recomputation stays the authority
   for any non-zero value. Per-axis gains (Sec.22) sit alongside the
   per-axis ENABLE (cc_vel_pi_en, default V+H -- see below): an
   axis acts only when enabled AND its own gain is non-zero. */
#ifndef CC_VEL_PI_KP_MIN
#define CC_VEL_PI_KP_MIN 0.0f
#endif
#ifndef CC_VEL_PI_KP_MAX
#define CC_VEL_PI_KP_MAX 0.5f
#endif
#ifndef CC_VEL_PI_KI_MIN
#define CC_VEL_PI_KI_MIN 0.0f
#endif
#ifndef CC_VEL_PI_KI_MAX
#define CC_VEL_PI_KI_MAX 0.5f
#endif
#ifndef CC_VEL_PI_INT_MAX
#define CC_VEL_PI_INT_MAX 5.0f
#endif
#ifndef CC_VEL_PI_SLEW
#define CC_VEL_PI_SLEW 1.0f
#endif
/* Adopted defaults (2026-12-14 12:51 HKT user ruling, Refs #4):
   V gains kp_v=0.0028/ki_v=0.0074 adopted from speed-accuracy
   calibration (cruise |err| 11.82->7.64%, 53.46-53.87 V empty
   load); H gains stay 0 (PI worsened H, estimator bias -- fix
   estimator first); T stay 0 (forced 0, no estimator). Per-axis
   adoption: one axis not adopted does not block another; measured
   improvement adopts, safety gates unchanged (AGENTS.md Sec.12).
   Voltage fall / loaded operation must re-verify, not blocking. */
static float cc_kp_axis[3]={0.0028f,0.0f,0.0f};
static float cc_ki_axis[3]={0.0074f,0.0f,0.0f};
float Actuator_Get_Kp_Axis(uint8_t axis){ if(axis>2) axis=2; return cc_kp_axis[axis]; }
void Actuator_Set_Kp_Axis(uint8_t axis, float v){
  if(axis>2) axis=2;
  if(v<CC_VEL_PI_KP_MIN) v=CC_VEL_PI_KP_MIN;
  if(v>CC_VEL_PI_KP_MAX) v=CC_VEL_PI_KP_MAX;
  cc_kp_axis[axis]=v;
}
float Actuator_Get_Ki_Axis(uint8_t axis){ if(axis>2) axis=2; return cc_ki_axis[axis]; }
void Actuator_Set_Ki_Axis(uint8_t axis, float v){
  if(axis>2) axis=2;
  if(v<CC_VEL_PI_KI_MIN) v=CC_VEL_PI_KI_MIN;
  if(v>CC_VEL_PI_KI_MAX) v=CC_VEL_PI_KI_MAX;
  cc_ki_axis[axis]=v;
}
/* Broadcast setters (Sec.22): kp_all:/ki_all: write all three axes.
   Old kpv:/kiv: commands are abolished (kp_v now means V-axis Kp;
   keeping kpv: as broadcast would silently change meaning). */
void Actuator_Set_Kp_All(float v){ for(int k=0;k<3;k++) Actuator_Set_Kp_Axis((uint8_t)k,v); }
void Actuator_Set_Ki_All(float v){ for(int k=0;k<3;k++) Actuator_Set_Ki_Axis((uint8_t)k,v); }
/* Per-axis velocity-PI enable (spec 2026-12-11 Sec. 2.6, Stage 1,
   Refs #4): each axis's own kp/ki acts only when enabled.
   Default {1,1,0} (V on, H on, T off), i.e. mask 3 (bit0 V, bit1 H,
   bit2 T). Was {0,1,0}/mask 2 (Stage 1, H only); bit0 added
   2026-12-14 so the adopted V gains above actually act. Bit1 kept
   as before: inert while H gains are 0, and H optimisation later
   needs no mask change. Survives reboot with no commands. Runtime switch: debug
   `pien:<mask>` (setter clamps 0-7), readable via `pien?` / `pid:1`.
   A disabled axis yields PI output 0 with its integrator held (not
   cleared) and prev_out reset to 0, so re-enabling slews from 0.
   T stays held at 0 even if its bit is set (no windowed velocity
   estimate until the Stage 2 estimator lands). */
static uint8_t cc_vel_pi_en[3]={1,1,0};
uint8_t Actuator_Get_Vel_PI_En_Mask(void){
  uint8_t m=0; for(int k=0;k<3;k++) if(cc_vel_pi_en[k]) m|=(uint8_t)(1<<k); return m;
}
void Actuator_Set_Vel_PI_En_Mask(uint8_t mask){
  if(mask>7) mask=7;
  for(int k=0;k<3;k++) cc_vel_pi_en[k]=(mask&(uint8_t)(1<<k))?1:0;
}
/* Velocity-PI form switch (spec 2026-12-11 Sec.11, Refs #4): two
   forms, one shared integrator/clamp/slew path in cc_vel_pi_output.
   Form 0 (default) parallel: u = Kp_v*e_v + I_v (existing law).
   Form 1 standard (ISA, candidate B plant-gain normalization):
   e_n = e_v/K_axis, u = Kp_ISA*[e_n + (1/Ti)*integral(e_n dt)].
   Exact mapping: Kp_v = Kp_ISA/K_axis, Ki_v = Kp_ISA/(K_axis*Ti);
   at corresponding gains the two forms are tick-identical.
   K_axis is the Stage 0 measured plant DC gain (counts/s per duty):
   V 32-36 -> 34, H 19-23 -> 21; T has no windowed estimate, PI held
   0, K_T unused. Kp_ISA=1.0 is a real gain (parallel ~0.048 H /
   ~0.029 V), NOT neutral; neutral is gain 0 in both forms. Setter
   scales: Kp_ISA 0-2.0 (must admit 1.0), Ti 0-60 s with Ti=0 =
   integral off; parallel kp/ki scale 0-0.5 unchanged. Gains of
   the two forms are stored independently; switching form does not
   rewrite the other form's gains nor reset the integrator. Per-axis
   since Sec.22 (2026-12-14): cc_kp_isa_axis[3]/cc_ti_axis[3], index
   0=V, 1=H, 2=T, defaults all 0; mapping uses the axis's own
   Kp_ISA/Ti, so the two forms stay tick-identical per axis at
   corresponding gains. Runtime: debug `piform:0/1`, `kpisa_all:` /
   `ti_all:` (broadcast) or `kpisa_v:`..`kpisa_t:` / `ti_v:`..`ti_t:`
   (+ `?` reads, `pid:1`). */
#ifndef CC_VEL_PI_K_V
#define CC_VEL_PI_K_V 34.0f
#endif
#ifndef CC_VEL_PI_K_H
#define CC_VEL_PI_K_H 21.0f
#endif
#ifndef CC_VEL_PI_KP_ISA_MAX
#define CC_VEL_PI_KP_ISA_MAX 2.0f
#endif
#ifndef CC_VEL_PI_TI_MAX
#define CC_VEL_PI_TI_MAX 60.0f
#endif
static uint8_t cc_vel_pi_form = 0;
static float cc_kp_isa_axis[3]={0.0f,0.0f,0.0f};
static float cc_ti_axis[3]={0.0f,0.0f,0.0f};
uint8_t Actuator_Get_Vel_PI_Form(void){ return cc_vel_pi_form; }
void Actuator_Set_Vel_PI_Form(uint8_t form){ cc_vel_pi_form=form?1:0; }
float Actuator_Get_Kp_ISA_Axis(uint8_t axis){ if(axis>2) axis=2; return cc_kp_isa_axis[axis]; }
void Actuator_Set_Kp_ISA_Axis(uint8_t axis, float v){
  if(axis>2) axis=2;
  if(v<0.0f) v=0.0f;
  if(v>CC_VEL_PI_KP_ISA_MAX) v=CC_VEL_PI_KP_ISA_MAX;
  cc_kp_isa_axis[axis]=v;
}
float Actuator_Get_Ti_Axis(uint8_t axis){ if(axis>2) axis=2; return cc_ti_axis[axis]; }
void Actuator_Set_Ti_Axis(uint8_t axis, float v){
  if(axis>2) axis=2;
  if(v<0.0f) v=0.0f;
  if(v>CC_VEL_PI_TI_MAX) v=CC_VEL_PI_TI_MAX;
  cc_ti_axis[axis]=v;
}
/* Broadcast setters (Sec.22): kpisa_all:/ti_all: write all three
   axes. Old kpisa:/piti: commands are abolished. */
void Actuator_Set_Kp_ISA_All(float v){ for(int k=0;k<3;k++) Actuator_Set_Kp_ISA_Axis((uint8_t)k,v); }
void Actuator_Set_Ti_All(float v){ for(int k=0;k<3;k++) Actuator_Set_Ti_Axis((uint8_t)k,v); }
static void cc_vel_pi_reset(void); /* defined before b1_axis_duty */
static float cc_v_hist_pos[4];
static uint32_t cc_v_hist_tick[4];
static uint8_t cc_v_hist_n=0;
static float cc_v_vel=0;
/* I5 blind-zone cut state (spec 2026-12-08, RED 849f80d): tick of
   the last gate-accepted V sample, for blind elapsed time. Reset
   with the estimator at plan time; invalid until the first accepted
   sample of the segment. */
static uint32_t cc_v_last_good_tick=0;
static uint8_t cc_v_last_good_valid=0;
#ifndef CC_V_BLIND_ZONE
#define CC_V_BLIND_ZONE 1000.0f
#endif
#ifndef CC_V_BLIND_VMAX
#define CC_V_BLIND_VMAX 700.0f
#endif
#ifndef CC_V_BLIND_BACKSTOP_REM
#define CC_V_BLIND_BACKSTOP_REM 150.0f
#endif
static void cc_v_est_reset(void){ cc_v_hist_n=0; cc_v_vel=0; cc_v_last_good_valid=0; }
static void cc_v_est_update(uint32_t now){
  if(!gl_accepted[0]) return; /* age>0: hold last credible velocity */
  cc_v_last_good_tick=now; cc_v_last_good_valid=1;
  if(cc_v_hist_n==4){
    for(int j=0;j<3;j++){ cc_v_hist_pos[j]=cc_v_hist_pos[j+1]; cc_v_hist_tick[j]=cc_v_hist_tick[j+1]; }
    cc_v_hist_n=3;
  }
  cc_v_hist_pos[cc_v_hist_n]=gl_gated[0];
  cc_v_hist_tick[cc_v_hist_n]=now;
  cc_v_hist_n++;
  if(cc_v_hist_n>=2){
    float dt_s=(float)(cc_v_hist_tick[cc_v_hist_n-1]-cc_v_hist_tick[0])/1000.0f;
    if(dt_s>0.01f) cc_v_vel=(cc_v_hist_pos[cc_v_hist_n-1]-cc_v_hist_pos[0])/dt_s;
  }
}
static float cc_v_scale(void){ return b1_clamp(b1_speed_pct/50.0f,0.6f,2.0f); }
static float cc_v_cap(float dir,float rem_along,float *zone){
  float scale=cc_v_scale();
  /* Tier calibration 2026-12-08: down100 with cap scale 2.0 left
     true speed 1780-1803 at rem300 (proportional target <=1400)
     and landings -70/-95/-67. Halve the cap-scale excess above the
     50% tier for down only; 30/50% paths unchanged. */
  float cap_scale=(dir<0 && scale>1.0f)?1.0f+(scale-1.0f)*0.5f:scale;
  float low=(dir>0)?CC_V_UP_LOW:CC_V_DOWN_LOW;
  float k=(dir>0)?CC_V_UP_K:CC_V_DOWN_K;
  float floor_duty=(dir>0)?16.0f:10.0f;
  float cap=cap_scale*(low+rem_along*k);
  if(cap<floor_duty) cap=floor_duty;
  /* Calibration 2026-12-08: zone 700 gave only ~0.3 s of deceleration
     and true speed at rem300 stayed 1196-1450 counts/s for low/k
     tiers 20/0.04, 14/0.04, 10/0.033 (duty slew 8/tick also bound).
     Down zone widened to 1800 so cap bites near cruise duty and
     decelerates over ~1 s; up keeps 900 (gravity assists stopping). */
  *zone=((dir>0)?CC_V_UP_ZONE:CC_V_DOWN_ZONE)*scale;
  return cap;
}
static float cc_v_slew(void){
  float scale=cc_v_scale();
  return CC_V_DUTY_SLEW*(scale>1.0f?scale:1.0f);
}
/* ---- H landing fix (spec 2026-12-08, user-approved 20:08; RED
   tools/replay_h.py commit 8af0a46): H-axis only (i==1), V/T
   constants and paths verbatim unchanged. RED proved H+ landing
   errs +23..+81 (6/8 outside +/-30, all overshoot side) while H-
   lands +1..+8: terminal duty 17-20 still gives true speed
   300-500 counts/s, the ~300 ms encoder plateau/jump (50-160
   counts per jump) leaps over the tolerance band, the v<=220 gate
   blocks cut on jump ticks, and coast after cut reaches +51.
   Cut-rule-only changes (relaxed v gate / bias / predictive alone)
   replayed insufficient. Main fix: H direction-specific terminal
   approach-speed cap (low + rem*k in zone, anti-stiction floor).
   Supporting fix: H cut on gated-position 3-interval velocity
   (age>0 holds last credible value, held samples never enter
   history) with predictive-stop threshold rem<=v*coast_t+bias and
   no v<=220 gate for H; cut still requires gl_age<=2. H- long
   approaches landed +4..+6 with near-current cap, but seg verify
   (TF seg 1584) short H- 6027->5403 overshot -86 with warn, so
   H- cap defaults match H+ magnitude; H- coast/bias stay smaller
   (RED H- coast 0-21 vs H+ up to +51).
   Calibration variants override CC_H_* at compile time
   (-DCC_H_POS_LOW=... etc.); restore = rebuild with defaults. */
#ifndef CC_H_POS_LOW
#define CC_H_POS_LOW 13.0f
#endif
#ifndef CC_H_POS_K
#define CC_H_POS_K 0.016f
#endif
#ifndef CC_H_POS_ZONE
#define CC_H_POS_ZONE 1400.0f
#endif
#ifndef CC_H_POS_FLOOR
#define CC_H_POS_FLOOR 15.0f
#endif
#ifndef CC_H_POS_COAST_T
#define CC_H_POS_COAST_T 0.12f
#endif
#ifndef CC_H_POS_BIAS
#define CC_H_POS_BIAS 12.0f
#endif
#ifndef CC_H_NEG_LOW
#define CC_H_NEG_LOW 13.0f
#endif
#ifndef CC_H_NEG_K
#define CC_H_NEG_K 0.016f
#endif
#ifndef CC_H_NEG_ZONE
#define CC_H_NEG_ZONE 1400.0f
#endif
#ifndef CC_H_NEG_FLOOR
#define CC_H_NEG_FLOOR 15.0f
#endif
#ifndef CC_H_NEG_COAST_T
#define CC_H_NEG_COAST_T 0.05f
#endif
#ifndef CC_H_NEG_BIAS
#define CC_H_NEG_BIAS 5.0f
#endif
static float cc_h_hist_pos[4];
static uint32_t cc_h_hist_tick[4];
static uint8_t cc_h_hist_n=0;
static float cc_h_vel=0;
static void cc_h_est_reset(void){ cc_h_hist_n=0; cc_h_vel=0; }
static void cc_h_est_update(uint32_t now){
  if(!gl_accepted[1]) return; /* age>0: hold last credible velocity */
  if(cc_h_hist_n==4){
    for(int j=0;j<3;j++){ cc_h_hist_pos[j]=cc_h_hist_pos[j+1]; cc_h_hist_tick[j]=cc_h_hist_tick[j+1]; }
    cc_h_hist_n=3;
  }
  cc_h_hist_pos[cc_h_hist_n]=gl_gated[1];
  cc_h_hist_tick[cc_h_hist_n]=now;
  cc_h_hist_n++;
  if(cc_h_hist_n>=2){
    float dt_s=(float)(cc_h_hist_tick[cc_h_hist_n-1]-cc_h_hist_tick[0])/1000.0f;
    if(dt_s>0.01f) cc_h_vel=(cc_h_hist_pos[cc_h_hist_n-1]-cc_h_hist_pos[0])/dt_s;
  }
}
/* H approach-speed terminal cap lift (2026-12-16, spec
   Sec.45, Refs #4; user observation H slow near anchor).
   Offline: final-segment cruise ~1110 counts/s but last-500
   speed median 204 under cap 13+0.016*rem floor15 zone1400,
   anchor entry +2459 ms late. Runtime happ selects cap curve
   by rem_along geometry only (no trajectory name/ID):
   0=current, 1=low20/k0.028/floor18/zone1000,
   2=low24/k0.040/floor22/zone800,
   3=mid-dose low15/k0.027/floor16/zone1050 (Sec.47: happ1
   overshot err_h beyond +-30 on 10/24 legs; happ3 lift
   fraction vs happ1 0.58/0.45/0.35/0.17 at rem500/200/
   100/30, far lift keeps approach speed, near taper cuts
   cut-entry speed). Hold gain/deadband and
   cut coast/bias unchanged (anti-jitter, Sec.43). */
/* Adopted default happ=5 (spec Sec.60 confirmation ABAB,
   2026-12-17); runtime happ: override unchanged. */
static float cc_h_app = 5.0f;
float Actuator_Get_H_App(void){ return cc_h_app; }
void Actuator_Set_H_App(float v){
  cc_h_app=b1_clamp(v,0.0f,5.0f);
}
/* H loaded terminal stall floor (2026-12-16, spec Sec.50,
   Refs #4). Loaded coverage (Sec.49): H neg terminal stall
   err_h+135..+233, duty pinned by cap max(15,13+0.016rem)
   at 15.2-17.5 while loaded sustain threshold ~20-21
   (moving duty>=21, decay duty20.0-20.8 rem400-500);
   redrive ph_boost+10 is clamped away by the terminal cap.
   Runtime hfloor: stall-latched duty floor, gated by
   geometry/direction/event only (H, dir<0, terminal-eligible,
   rem_along>tol, stall redrive fired this leg); normal
   approach/cut/pos-dir untouched. Default 0 = current
   behaviour tick-equivalent, rollback = runtime 0. */
static float cc_h_floor = 24.0f; /* adopted default 2026-12-16 Sec.50 ABAB: stall 6/6 eliminated, err_h 16/18 in tol */
float Actuator_Get_H_Floor(void){ return cc_h_floor; }
void Actuator_Set_H_Floor(float v){
  cc_h_floor=b1_clamp(v,0.0f,40.0f);
}
static float cc_h_floor_apply(float duty,float dir,float rem_along,float tol,uint8_t rescue,float floor_duty){
  /* Taper (Sec.50.4): flat floor 22-24 overshot err_h -32..-69
     (speed accumulates over rem135-233); effective floor
     min(hfloor,21+0.02rem) decays to the ~20-21 sustain
     threshold near target, capping cut-entry speed. */
  float eff=21.0f+0.02f*rem_along;
  if(eff>floor_duty) eff=floor_duty;
  if(rescue && dir<0.0f && rem_along>tol && duty>0.0f && duty<eff) return eff;
  return duty;
}
/* V delay decouple (2026-12-17, spec Sec.59, Refs #4). Direct test
   on 36 captured rounds: V onset at a segment transition waits on
   stall boost (cruise duty16 < breakaway, mech ~390 ms) and the
   delay_rev host bound is nominal-geometry, so a prior-phase
   landing nearer target shifts the firmware boundary one BM
   quantum late; creep segments (V seg speed <100) run duty ~7.3
   below breakaway ~12 and V stays stuck while ref advances.
   Adopted default vdec=1 (spec Sec.60, 2026-12-17);
   runtime vdec:0 = tick-equivalent legacy. vdec=1: (1) a4 start
   boost window extends to segment start (seg speed>=100, leg
   elapsed<=600 ms, leg disp<3, gate fresh); (2) creep duty floor
   12 while behind ref (seg speed<100, err_along>0), withdrawn at
   err<=0, existing err<-50 wait unchanged. Geometry/speed/event
   gated only, no trajectory name/ID (AGENTS Sec.13). */
static float cc_v_dec = 1.0f;
float Actuator_Get_V_Dec(void){ return cc_v_dec; }
void Actuator_Set_V_Dec(float v){
  cc_v_dec=b1_clamp(v,0.0f,1.0f);
}
static uint8_t cc_vdec_boost_active(float seg_speed,uint32_t leg_elapsed_ms,float leg_disp,int gate_age){
  if(cc_v_dec<0.5f) return 0;
  if(seg_speed<100.0f) return 0;
  if(leg_elapsed_ms>600) return 0;
  if(leg_disp>=3.0f) return 0;
  if(gate_age>2) return 0;
  return 1;
}
static float cc_vdec_creep_floor(float duty,float seg_speed,float err_along){
  if(cc_v_dec<0.5f) return duty;
  if(seg_speed>=100.0f) return duty;
  if(err_along<=0.0f) return duty;
  if(duty<12.0f) return 12.0f;
  return duty;
}
static float cc_h_cap(float dir,float rem_along,float *zone){
  float low=(dir>0)?CC_H_POS_LOW:CC_H_NEG_LOW;
  float k=(dir>0)?CC_H_POS_K:CC_H_NEG_K;
  float floor_duty=(dir>0)?CC_H_POS_FLOOR:CC_H_NEG_FLOOR;
  float zone_base=(dir>0)?CC_H_POS_ZONE:CC_H_NEG_ZONE;
  if(cc_h_app>=3.5f){ low=14.0f; k=0.021f; floor_duty=16.0f; zone_base=1200.0f; }
  else if(cc_h_app>=2.5f){ low=15.0f; k=0.027f; floor_duty=16.0f; zone_base=1050.0f; }
  else if(cc_h_app>=1.5f){ low=24.0f; k=0.040f; floor_duty=22.0f; zone_base=800.0f; }
  else if(cc_h_app>=0.5f){ low=20.0f; k=0.028f; floor_duty=18.0f; zone_base=1000.0f; }
  float cap=low+rem_along*k;
  if(cap<floor_duty) cap=floor_duty;
  /* Calibration 2026-12-08 (TF seg 1582): at 100% tier H cruise
     ~1700 counts/s and encoder jumps ~490 counts/300 ms; zone 1400
     bit too late (rem1430 duty95 -> rem937 duty28 -> rem174 cut on
     estimator spike v1903, stall warn, land -66). Widen zone with
     speed tier above 50% (100% -> zone x2) so deceleration starts
     earlier; cap formula/terminal duty unchanged, 30/50% paths
     verbatim. */
  float scale=b1_clamp(b1_speed_pct/50.0f,1.0f,2.0f);
  *zone=zone_base*scale;
  return cap;
}
/* H age-aware cut (2026-12-17, spec Sec.56, Refs #4): happ=4 only.
   Measurement (B firmware FR, 53 approaches, 30kg): sample age at
   cut modes ~60/160/260 ms, coast/v = age + 0.13..0.18 (aging
   travel + true coast, counted once). Position frozen-run is the
   age proxy in the A-base control path (BM/FR: run1/2/3 age median
   35/159/259 ms). thresh = v_capped*(age_est+coast_true)+bias with
   age_est=0.035+0.11*(run-1) capped 0.30 s, coast_true pos0.17/
   neg0.13, bias pos5/neg3, v capped 320 (estimator spikes).
   happ0-3 return the legacy coast/bias formula tick-equivalent.
   Geometry/speed/event bound only, no trajectory name/ID. */
static float cc_h_cut_thresh(float dir,float v_along,uint8_t frozen_run){
  if(cc_h_app<3.5f)
    return v_along*((dir>0)?CC_H_POS_COAST_T:CC_H_NEG_COAST_T)
          +((dir>0)?CC_H_POS_BIAS:CC_H_NEG_BIAS);
  float v=(v_along>320.0f)?320.0f:v_along;
  float age=0.035f+0.11f*(float)((frozen_run>0)?(frozen_run-1):0);
  if(cc_h_app<4.5f){
    if(age>0.30f) age=0.30f;
    return v*(age+((dir>0)?0.17f:0.13f))+((dir>0)?5.0f:3.0f);
  }
  /* happ=5 (spec Sec.57): estimator-credibility gate + age cap.
     51 measured approaches cut-v median160/p75 243/p90 292,
     >320 only 4; age modes ~60/160/260 ms, frozen-run proxy
     median run1/2/3=35/159/259 ms. Age term v capped 260 and
     age capped 0.22 s so a velocity spike at high frozen_run
     cannot inflate thresh into an early undershoot cut
     (happ4 failure rem141/v373 thresh141-155 -> 116.6);
     coast term keeps the 320 cap. Cap curve = happ4. */
  float v_age=(v_along>260.0f)?260.0f:v_along;
  if(age>0.22f) age=0.22f;
  return v_age*age+v*((dir>0)?0.17f:0.13f)+((dir>0)?5.0f:3.0f);
}
#ifndef CC_H_CUT_VMAX
#define CC_H_CUT_VMAX 600.0f
#endif
/* Plan-start bookkeeping (step 2): b1_plan_ok gates the duty loop (no
   successful plan yet -> all outputs 0); gl_seg_end_* snapshots the
   gated position when a segment ends (FinishMotion or Stop) for the
   plan-start jump guard. */
/* ---- Batch 2b phase planning pure functions (spec 2026-12-09,
   user-approved 2026-12-09 11:02 HKT incl. lead extension of
   Tphase; RED tools/replay_phase.py + measurements
   2026-12-09-batch2b-red.md). One phase = one repeat up or down
   waypoint sequence. Tphase_raw = max(dv/Vcap, Hpath/Hcap,
   Tpath/80); V single cruise speed dv/Tphase; H/T constant speed
   magnitude along their anchor polylines. Terminal lead: H/T
   reference completion is shifted earlier by lead_H/lead_T (cap
   approach model mirrored from replay_phase.lead_model, incl.
   its use of the V direction flag for coast/bias selection);
   because panel/Chi are H-set (H slack=0), a positive lead is
   only feasible by extending Tphase (approved D3), so
   Tphase = Tphase_raw + max(0, lead_H-slack_H, lead_T-slack_T)
   and each axis reference duration is Tphase-lead_i (lead_V=0;
   a negative lead delays that axis reference). Lead sensitivity
   is 1.0 ms/ms (pure reference shift; spec section 6.1.4
   "<1" corrected in the RED report). D4 degenerate rule
   (approved): Tphase_raw<2000 ms or dv<1000 or vV_raw<250
   counts/s falls back to the per-sub-segment path; Tmin is a
   threshold, never a stretch. Extra safety fallback: a
   non-monotonic V polyline (Vpath > dv+200) also falls back,
   since the spec phase definition assumes monotonic V.
   T planning cap 80 counts/s never scales with speed%.
   BEGIN PHASE BLOCK -- tools/test_phase_policy.py extracts this
   region verbatim and compiles it on host; keep it self-contained
   apart from b1_clamp/b1_v_cruise/b1_h_cruise and the CC_* cap
   macros above. */
#ifndef CC_PH_TMIN_MS
#define CC_PH_TMIN_MS 2000.0f
#endif
#ifndef CC_PH_DV_MIN
#define CC_PH_DV_MIN 1000.0f
#endif
#ifndef CC_PH_VV_MIN
#define CC_PH_VV_MIN 250.0f
#endif
#ifndef CC_PH_REVERSAL_MS
#define CC_PH_REVERSAL_MS 250.0f
#endif
/* T leg-start breakaway floor (panel1 TF1645: floor 44 moved T
   155->161 then stick at duty 28.5, stall budget exhausted at
   phase start; final-leg T- at duty -44 did not break at all.
   Floor 60 until 20 counts displacement gets T to sustain
   speed before release to feedforward+P. */
#ifndef CC_PH_T_LEG_FLOOR
#define CC_PH_T_LEG_FLOOR 60.0f
#endif
/* Generic lead coefficients (2026-12-09 Chi spread batch,
   tools/replay_lead.py): lead_i = off_i - off_V where off_i is
   the predicted settle offset vs reference completion, a
   function of terminal-leg direction/distance, whole-axis path,
   axis reference speed and speed tier. Terminal cap/cut are
   only eligible in the final leg, so the cap delay scales with
   zone_eff=min(cap zone, terminal-leg distance): panel H legs
   5403/6023 give full-zone delay, Chi up H leg 0 gives ~none
   (the old panel fixed trim over-led Chi up by 2.8-4.3 s).
   No per-trajectory constants or trajectory-name branches. */
#define PH_MAX_WP 10
typedef struct {
  float t_raw_ms, t_phase_ms, extend_ms;
  float lead_ms[3], axis_ms[3], speed[3], path[3];
  float dv;
  uint8_t degenerate;
} PhPlan;
static float ph_clamp_wp(int i, float v){
  static const float lo[3]={0.0f,0.0f,75.0f};
  static const float hi[3]={14733.0f,6023.0f,369.0f};
  return b1_clamp(v,lo[i],hi[i]);
}
/* Runtime lead-trim variables (2026-12-11, spec Sec.16, Refs #4):
   axis-offset alignment correction for the residual settle offsets
   measured after the gated trim below (H late +302..+601 ms median
   across geometries at 49.15-49.75 V; offline decomposition of 168
   legs, spec Sec.15). Default 450/100 adopted 2026-12-14
   (spec Sec.35: experiment common config burned as power-on
   default; runtime override retained);
   positive = lead increases = axis reference completes earlier
   (or phase extends, delaying the other axes -- relative shift is
   the same). Applied after the iterative solve and the gated trim
   as a pure additive shift; off[] is NOT recomputed. Setter clamps
   are typo guards, not tuning endorsements. Runtime: debug
   `htrim:`/`ttrim:` (+ `?` reads, `pid:1`). Values are only
   supported inside the measured voltage bin; see spec Sec.16.2. */
#ifndef CC_LEAD_TRIM_H_MIN
#define CC_LEAD_TRIM_H_MIN (-200.0f)
#endif
#ifndef CC_LEAD_TRIM_H_MAX
#define CC_LEAD_TRIM_H_MAX 800.0f
#endif
#ifndef CC_LEAD_TRIM_T_MIN
#define CC_LEAD_TRIM_T_MIN (-200.0f)
#endif
#ifndef CC_LEAD_TRIM_T_MAX
#define CC_LEAD_TRIM_T_MAX 400.0f
#endif
static float cc_lead_trim_h_ms = 450.0f;
static float cc_lead_trim_t_ms = 100.0f;
float Actuator_Get_Lead_Trim_H(void){ return cc_lead_trim_h_ms; }
void Actuator_Set_Lead_Trim_H(float v){
  cc_lead_trim_h_ms=b1_clamp(v,CC_LEAD_TRIM_H_MIN,CC_LEAD_TRIM_H_MAX);
}
float Actuator_Get_Lead_Trim_T(void){ return cc_lead_trim_t_ms; }
void Actuator_Set_Lead_Trim_T(float v){
  cc_lead_trim_t_ms=b1_clamp(v,CC_LEAD_TRIM_T_MIN,CC_LEAD_TRIM_T_MAX);
}
/* Runtime gated T reference delay (2026-12-14, spec Sec.33, Refs #4):
   L4 rerun panel spread median 799 ms bound by T early arrival
   (T-V up -947/down -651 ms) while Chi50 passes; global ttrim delay
   hurts Chi down (Sec.24). tgtrim is added to T eff lead only for
   long-phase geometry (dv>=8000 counts AND t_raw>=9000 ms: panel
   class dv=12080/t_raw~12766; Chi dv=3921/t_raw~5079, Siu/Moon/
   Small all outside). Default -400 adopted 2026-12-14 (Sec.34
   joint ABAB with hgtrim);
   setter clamp -800..0 (delay only, never advance). Runtime:
   debug `tgtrim:` (+ `?` read, `pid:1`). */
static float cc_t_gated_trim_ms = -400.0f;
float Actuator_Get_T_Gated_Trim(void){ return cc_t_gated_trim_ms; }
void Actuator_Set_T_Gated_Trim(float v){
  cc_t_gated_trim_ms=b1_clamp(v,-800.0f,0.0f);
}
/* Runtime gated H reference delay (2026-12-14, spec Sec.34, Refs #4):
   tgtrim ABAB eliminated panel T-early (T-V -598.5->-22 ms) but
   H-V -603.5 ms became the binding floor (htrim450 over-advances
   long phases, hadv450 adds on panel up). hgtrim is added to H eff
   lead only for the same long-phase geometry as tgtrim
   (dv>=8000 counts AND t_raw>=9000 ms, panel class only).
   Default -400 adopted 2026-12-14 (Sec.34 joint ABAB);
   setter clamp -800..0 (delay only, never advance).
   Runtime: debug `hgtrim:`
   (+ `?` read, `pid:1`). */
static float cc_h_gated_trim_ms = -400.0f;
float Actuator_Get_H_Gated_Trim(void){ return cc_h_gated_trim_ms; }
void Actuator_Set_H_Gated_Trim(float v){
  cc_h_gated_trim_ms=b1_clamp(v,-800.0f,0.0f);
}
/* Runtime gated H reference delay, mid-dv long-H-path class
   (2026-12-15, spec Sec.38, Refs #4): Chi50 H settles early
   systematically across 50.2-51.5 V (up H-V modal -292 ms, down
   median ~-450 ms; htrim450 calibrated at 49.15-49.75 V
   over-advances this class), while Small is scatter-dominated
   (fixed dose falsified offline), panel up is late and
   voltage-drifting, Chi30 up is late. hdelay is added to H eff
   lead AFTER extend is computed (hadv position) only for
   dv<6000 AND H path>=4000 AND pct>=50, so V/T references and
   t_phase are tick-unchanged (V smoothness first; pre-extend
   placement would shrink extend and speed the V reference on
   Chi down). Default -300 adopted 2026-12-15 (0=off tick-equivalent, retained as runtime override); setter clamp
   -600..0 (delay only). Runtime: debug `hdelay:` (+ `?`,
   `pid:1`). */
static float cc_h_delay_ms = -300.0f; /* adopted default 2026-12-15 ABAB, spec Sec.38: Chi50 spread median 401->278 ms, |H-V| median 295->100, panel/Small protection passed, safety gates pass, 49.95-50.15 V no-load */
float Actuator_Get_H_Delay(void){ return cc_h_delay_ms; }
void Actuator_Set_H_Delay(float v){
  cc_h_delay_ms=b1_clamp(v,-600.0f,0.0f);
}
/* Runtime hdelay dose selector (2026-12-15, spec Sec.41, Refs #4):
   0 = Sec.38 cliff gate (dv<6000 AND H path>=4000 AND pct>=50,
   dose=cc_h_delay_ms, tick-equivalent adopted behaviour);
   1 = continuous dose scaling with geometry/speed features only
   (AGENTS Sec.13): dose = clamp(cc_h_delay_ms * scale * f_path *
   f_long * f_pct, -1500, 0), scale = 1 + (slope/300)*max(0,
   dv-3921) with slope 0.10 (V up) / 0.30 (V down) ms per count
   (H-early deepens with dv, direction-asymmetric; offline 1460
   legs, current-default holdout H-V Moon -500/-1052, Siu
   -652/-1753 outside the cliff), f_path=ramp(H path,2000,3500),
   f_long=1-ramp(dv,8500,11500) (long-phase hgtrim class tapers
   to 0, no double delay), f_pct=ramp(pct,30,50). Chi50/100,
   panel, revchi and Chi30 doses are identical to the cliff gate.
   Setter clamp 0..1. Runtime: debug `hdelaycont:` (+ `?`,
   `pid:1`). */
static float cc_h_delay_cont = 0.0f;
float Actuator_Get_H_Delay_Cont(void){ return cc_h_delay_cont; }
void Actuator_Set_H_Delay_Cont(float v){
  cc_h_delay_cont=b1_clamp(v,0.0f,1.0f);
}
/* Runtime down-slope multiplier for continuous hdelay (spec
   Sec.41 Step 2): scales the V-down slope 0.30 only; default
   1.0 = Step 1 dose, Step 2 candidate 1.4. Setter clamp
   0.5..2.0. Runtime: debug `hdelaydn:` (+ `?`, `pid:1`). */
static float cc_h_delay_dn = 1.0f;
float Actuator_Get_H_Delay_Dn(void){ return cc_h_delay_dn; }
void Actuator_Set_H_Delay_Dn(float v){
  cc_h_delay_dn=b1_clamp(v,0.5f,2.0f);
}
/* Runtime speed/geometry-gated T reference delay (2026-12-15,
   spec Sec.39, Refs #4): Chi100 up spread 851-852 ms reproduced
   4 runs (T-V -851/-852, H-V -642..-652); planner recompute
   leadT -954/-152/+567 at pct 30/50/100, axisT 9265/5231/3593 ms,
   vT 22.5/39.8/57.9 counts/s -- T cap 80 never scales with pct
   and the extend soft cap (pathT/50) only guards t_phase, so a
   positive leadT compresses axisT below it. tdelay is added to
   T eff lead AFTER extend (hdelay position) only for V-up AND
   dv<6000 AND H path>=4000 AND T path>=150 AND pct>50, so V/H
   references and t_phase are tick-unchanged (V smoothness
   first). Default 0=off tick-equivalent; setter clamp
   -900..0 (delay only). Runtime: debug `tdelay:` (+ `?`,
   `pid:1`). */
static float cc_t_delay_ms = 0.0f;
float Actuator_Get_T_Delay(void){ return cc_t_delay_ms; }
void Actuator_Set_T_Delay(float v){
  cc_t_delay_ms=b1_clamp(v,-900.0f,0.0f);
}
/* Runtime axis_trim dose scaling selector (2026-12-15, spec
   Sec.42, Refs #4): fixed htrim/ttrim + gated axis H/T trim
   (-68/+484, Chi dv=3921 calibration) over-advance H/T on
   mid/long-dv geometries (panel H-V -295/-346, Moon up
   -500/-500, Siu up -652/-1652 current-default baseline).
   0 = fixed dose tick-equivalent; 1 = scale f, 2 = f*f, with
   f=clamp(3921/dv,0.30,1)*clamp(50/pct,0.5,1) applied
   post-extend as delta on H/T trim components only (V trim
   -416 unscaled, extend/t_phase/V reference unchanged).
   Setter clamp 0..2. Runtime: debug `trimscale:` (+ `?`,
   `pid:1`). */
static float cc_trim_scale = 1.0f; /* adopted default 2026-12-15 ABAB spec Sec.42: panel |H-V| median 373->95, holdout Moon+Siu |H-V| 902->726 |T-V| 1402->1152, err_h up median -170->-138, Chi50 non-inferior, 48.52-48.71 V no-load */
float Actuator_Get_Trim_Scale(void){ return cc_trim_scale; }
void Actuator_Set_Trim_Scale(float v){
  cc_trim_scale=b1_clamp(v,0.0f,2.0f);
}
/* Runtime gated fixed-rem T terminal cut (2026-12-14, spec Sec.36,
   Refs #4): panel T-V left tail is a cut-threshold lottery -- the
   T cut condition rem<=v*0.15+3 uses single-tick v (b1_vel=dx10),
   BM increment quantisation makes v jump 20/30/40/50 and the
   threshold 6-10.5 counts; early-cut legs (cut rem>=7, Tlag<=10)
   settle T-V -546..-847 while coast after cut is median 3 counts.
   tcutrem>0 inside the same long-phase gate as tgtrim/hgtrim
   (dv>=8000 AND t_raw>=9000, panel class only) replaces the T cut
   threshold with fixed rem_along<=tcutrem; outside the gate and
   at tcutrem=0 (off) the formula is tick-equivalent. Default 4
   adopted 2026-12-14 (Sec.36 ABAB: panel T-V IQR 267->105 ms,
   early-cut subgroup 2->0 legs, Chi/safety protection passed).
   Setter clamp 0..8. Runtime: debug `tcutrem:` (+ `?`, `pid:1`). */
static float cc_t_cut_rem = 4.0f; /* adopted default 2026-12-14 ABAB, spec Sec.36 */
float Actuator_Get_T_Cut_Rem(void){ return cc_t_cut_rem; }
void Actuator_Set_T_Cut_Rem(float v){
  cc_t_cut_rem=b1_clamp(v,0.0f,8.0f);
}
/* Runtime short-dv V-down terminal eligibility + cut bias
   (2026-12-15, spec Sec.37, Refs #4): Chi down final leg 88->89
   reverses ph_final_dir to +1, so the down approach (dir<0) is
   never terminal-eligible: cap/cut stay off, V is driven to the
   hard bottom 0 (landing err -89, stall DONE), home then judges
   |89-0|<=100 already-there and the next up starts from V=0 with
   start delay 500-601 ms (start 80-153: <=400, 251/251 legs).
   vdownbias>0 inside the gate (phase, V, dir<0, ph_plan.dv<6000:
   Chi class 3922, panel 12080 outside; rem_along in [-100,2000])
   grants terminal eligibility (cap/cut/blind-cut same path) and
   adds to the V-down cut bias. Default 10 adopted 2026-12-15
   (0=off tick-equivalent, retained as runtime override);
   setter clamp 0..120. Runtime: debug `vdownbias:` (+ `?`,
   `pid:1`). */
static float cc_v_down_bias = 10.0f; /* adopted default 2026-12-15 ABAB, spec Sec.37: 2nd-round Chi50 up delay median 601->350 ms, over-gate 6/6->0/6, start V 0->107-155, down err -89->+22, down/panel spread medians not worsened, safety gates pass, 50.31-50.53 V no-load */
float Actuator_Get_V_Down_Bias(void){ return cc_v_down_bias; }
void Actuator_Set_V_Down_Bias(float v){
  cc_v_down_bias=b1_clamp(v,0.0f,120.0f);
}
/* Runtime vdownbias gate selector (2026-12-15, spec Sec.40, Refs #4):
   0 = Sec.37 dv<6000 cliff gate (tick-equivalent adopted behaviour);
   1 = mechanism gate: V-down approach whose V final-leg delta
   (target - ph_final_leg_start[0]) >= -100 counts (reversed / zero /
   sub-tolerance final leg), where normal terminal eligibility is
   absent during approach regardless of dv (holdout Moon dv=6224 /
   Siu dv=7788 final-leg delta 0 reproduced hard-bottom landing
   err -90/-94 under the cliff gate). Dose unchanged. Setter clamp
   0..1. Runtime: debug `vdownmech:` (+ `?`, `pid:1`). */
static float cc_v_down_mech = 1.0f; /* adopted default 2026-12-15 ABAB spec Sec.40: Moon/Siu down err_v median -92->+43.5, hard-bottom 12/12->0/12, CUT rem median -46->+91, Chi50/panel non-inferior, 49.19-49.44 V no-load */
float Actuator_Get_V_Down_Mech(void){ return cc_v_down_mech; }
void Actuator_Set_V_Down_Mech(float v){
  cc_v_down_mech=b1_clamp(v,0.0f,1.0f);
}
/* Runtime H reference advance (2026-12-11, spec Sec.17, Refs #4):
   panel-up H settle is bound by the terminal cap-zone traversal
   (4.36-4.66 s, cap-bound on every BM sample; zone entry identical
   with/without lead trim because extend absorbs the trim and axisH
   stays = t_raw at the 900 counts/s planning cap). hadv is added to
   eff_lead[1] AFTER extend is computed -- it does NOT enter extend,
   so t_phase and the V/T references are unchanged, axisH shrinks
   and vH rises: the H reference itself advances. Geometry-gated to
   V-up AND H terminal leg >= 1400 counts (full cap-zone traversal);
   ungated it would make H earliest in Chi-up/panel-down/Chi-down,
   which already pass. Default 450 adopted 2026-12-14
   (spec Sec.35);
   setter clamp 0..800 is a typo guard. Runtime: debug `hadv:`
   (+ `?` read, `pid:1`). Dose 450 ms: vH 900->~933, zone entry
   ~390 ms earlier, terminal traversal cap-bound unchanged. */
#ifndef CC_H_ADVANCE_MAX
#define CC_H_ADVANCE_MAX 800.0f
#endif
static float cc_h_advance_ms = 450.0f;
float Actuator_Get_H_Advance(void){ return cc_h_advance_ms; }
void Actuator_Set_H_Advance(float v){
  cc_h_advance_ms=b1_clamp(v,0.0f,CC_H_ADVANCE_MAX);
}
/* Runtime T done gate (2026-12-11, spec Sec.19, Refs #4): panel-up
   T creeping through the final-target tolerance band (261+-20)
   before the terminal leg triggered the 1 s stall window and
   latched b1_done at Tmax 255-280, never reaching the 375
   intermediate anchor (6/10 artifact legs, spread 9.5-11.4 s).
   tgate=1: the T stall/still path may latch done only when
   terminal-eligible (ph_terminal_eligible, same predicate as
   terminal cut); otherwise it falls through to REDRIVE and keeps
   following the reference. Default 1 adopted 2026-12-14
   (spec Sec.35, revised HOLD policy Sec.21);
   setter clamp 0..1 is a typo guard. Runtime: debug `tgate:`
   (+ `?` read, `pid:1`). */
static float cc_t_done_gate = 1.0f;
float Actuator_Get_T_Done_Gate(void){ return cc_t_done_gate; }
void Actuator_Set_T_Done_Gate(float v){
  cc_t_done_gate=b1_clamp(v,0.0f,1.0f);
}
static uint8_t cc_t_done_allowed(uint8_t terminal_eligible){
  return (cc_t_done_gate<0.5f || terminal_eligible)?1:0;
}
/* tgate revision (2026-12-11 22:44 HKT, user-approved, spec Sec.21,
   Refs #4): first tgate fell through to REDRIVE on non-terminal
   stall, burning budget=2 and escalating boost to ~69 duty at
   T=286, then wedging T at the 381 hard limit (err +119, kill).
   Stall-window action: DONE=0 latch done, HOLD=1 non-terminal hold
   (keep driving at cruise+P duty; no done latch, no budget burn,
   no boost rise, no retry-exhausted), REDRIVE=2 existing path.
   tgate=0 or terminal-eligible: within_tol->DONE else REDRIVE
   (current behaviour exactly, terminal recovery preserved).
   tgate=1 non-terminal: always HOLD. Boost is likewise not
   applied while tgate=1 non-terminal. */
#define CC_T_STALL_DONE 0
#define CC_T_STALL_HOLD 1
#define CC_T_STALL_REDRIVE 2
static uint8_t cc_t_stall_action(uint8_t terminal_eligible, uint8_t within_tol){
  if(cc_t_done_gate>=0.5f && !terminal_eligible) return CC_T_STALL_HOLD;
  return within_tol?CC_T_STALL_DONE:CC_T_STALL_REDRIVE;
}
static uint8_t cc_t_boost_allowed(uint8_t terminal_eligible){
  return (cc_t_done_gate<0.5f || terminal_eligible)?1:0;
}
/* Predicted settle offset vs reference completion, ms.
   V/H: P-lag (feedforward vs fitted duty->speed affine
   speed=alpha*(duty-duty0), saturated at the P clamp,
   transient-scaled by path) + cap traversal integral over
   zone_eff=min(zone, terminal-leg distance) with direction-
   specific cap low/k/floor, minus zone_eff/v_ref, plus
   const + c_path*path. T: regression on direction, vT,
   terminal-leg distance and path (stick-slip/ahead-wait does
   not follow the cap integral; fitted RMSE ~300 ms). Fitted
   on panel F/G/H + Chi 50/30/100 + Small 50 relay captures
   (tools/replay_lead.py, leadH mean|err| 187 ms). */
static float ph_approach_offset_ms(int axis, int dir, float path,
                                   float legdist, float v_ref,
                                   float pct){
  float zone, low, k, floor_duty;
  if(v_ref<=0.0f) return 0.0f;
  if(axis==0){
    float scale=b1_clamp(pct/50.0f,0.6f,2.0f);
    float cap_scale=(dir<0 && scale>1.0f)?1.0f+(scale-1.0f)*0.5f:scale;
    low=((dir>0)?CC_V_UP_LOW:CC_V_DOWN_LOW)*cap_scale;
    k=((dir>0)?CC_V_UP_K:CC_V_DOWN_K)*cap_scale;
    zone=((dir>0)?CC_V_UP_ZONE:CC_V_DOWN_ZONE)*scale;
    floor_duty=(dir>0)?16.0f:10.0f;
  }else if(axis==1){
    low=(dir>0)?CC_H_POS_LOW:CC_H_NEG_LOW;
    k=(dir>0)?CC_H_POS_K:CC_H_NEG_K;
    zone=((dir>0)?CC_H_POS_ZONE:CC_H_NEG_ZONE)*
         b1_clamp(pct/50.0f,1.0f,2.0f);
    floor_duty=(dir>0)?CC_H_POS_FLOOR:CC_H_NEG_FLOOR;
  }else{
    float leg_c=legdist>120.0f?120.0f:legdist;
    float path_c=path>350.0f?350.0f:path;
    return 1188.0f-128.0f*(float)dir+32.1f*v_ref
           +13.0f*leg_c-8.58f*path_c;
  }
  float alpha, duty0, konst, cpath, ff, kp, pmax;
  if(axis==0){
    ff=8.0f+0.03f*v_ref; kp=0.006f; pmax=6.0f;
    if(dir>0){ alpha=24.0f; duty0=6.0f; konst=-124.0f; cpath=-0.0326f; }
    else     { alpha=20.0f; duty0=3.0f; konst=-2131.0f; cpath=-0.0039f; }
  }else{
    ff=15.0f+0.045f*v_ref; kp=0.05f; pmax=10.0f;
    if(dir>0){ alpha=22.0f; duty0=7.0f; konst=-73.0f; cpath=0.0486f; }
    else     { alpha=40.0f; duty0=13.0f; konst=95.0f; cpath=0.0234f; }
  }
  float err=(duty0+v_ref/alpha-ff)/kp;
  float err_max=pmax/kp;
  if(err>err_max)err=err_max;
  if(err<-err_max)err=-err_max;
  err*=path/(path+300.0f);
  float ze=zone<legdist?zone:legdist;
  float vmax=alpha*(ff+pmax-duty0);
  float dur=0.0f, rem=ze;
  while(rem>0.0f){
    float duty=low+rem*k;
    if(duty<floor_duty)duty=floor_duty;
    float spd=alpha*(duty-duty0);
    if(spd>vmax)spd=vmax;
    if(spd<3.0f)spd=3.0f;
    float step=rem<10.0f?rem:10.0f;
    dur+=step/spd; rem-=step;
  }
  return err/v_ref*1000.0f+(dur-ze/v_ref)*1000.0f+konst+cpath*path;
}
/* Compute a phase plan. start = gated position, wp[0..n-1] =
   anchors W1..Wn (clamped inside). Returns 1 if the phase path
   applies, 0 if degenerate (fall back to sub-segments). */
static uint8_t ph_plan_compute(const float start[3], const float wp[][3],
                               int n, float pct, PhPlan *out){
  float prev[3]={start[0],start[1],start[2]};
  float fin[3];
  for(int i=0;i<3;i++){ out->path[i]=0.0f; fin[i]=ph_clamp_wp(i,wp[n-1][i]); }
  for(int k=0;k<n;k++){
    for(int i=0;i<3;i++){
      float w=ph_clamp_wp(i,wp[k][i]);
      out->path[i]+=fabsf(w-prev[i]); prev[i]=w;
    }
  }
  out->dv=fabsf(fin[0]-start[0]);
  int up=(fin[0]>=start[0])?1:0;
  float caps[3];
  caps[0]=b1_v_cruise(pct,up); caps[1]=b1_h_cruise(pct);
  caps[2]=CC_T_MAX_POS_SPEED;
  float need[3]={out->dv, out->path[1], out->path[2]};
  float t_raw=0.0f;
  for(int i=0;i<3;i++){
    float t=need[i]/caps[i]*1000.0f;
    if(t>t_raw)t_raw=t;
  }
  out->t_raw_ms=t_raw;
  float v_raw=(t_raw>0.0f)?out->dv/(t_raw/1000.0f):0.0f;
  out->degenerate=(t_raw<CC_PH_TMIN_MS || out->dv<CC_PH_DV_MIN ||
                   v_raw<CC_PH_VV_MIN ||
                   out->path[0]>out->dv+200.0f)?1:0;
  /* Terminal-leg direction/distance per axis: direction of the
     last leg longer than the axis tolerance (a zero/tiny final
     leg inherits the approach direction), distance = final leg
     length (cap eligibility window). */
  float legdist[3]; int term_dir[3];
  {
    static const float tol[3]={100.0f,30.0f,20.0f};
    float pv[3]={start[0],start[1],start[2]};
    float last_big[3]={0.0f,0.0f,0.0f};
    for(int k2=0;k2<n;k2++){
      for(int i=0;i<3;i++){
        float w=ph_clamp_wp(i,wp[k2][i]);
        if(fabsf(w-pv[i])>tol[i]) last_big[i]=w-pv[i];
        if(k2==n-1) legdist[i]=fabsf(w-pv[i]);
        pv[i]=w;
      }
    }
    for(int i=0;i<3;i++)
      term_dir[i]=(last_big[i]>=0.0f)?1:-1;
  }
  /* Iterative lead solve: lead changes axis speeds, which change
     predicted offsets. Damped update, model input speeds clamped
     to the fitted range, lead clamped; phase extended so H/T
     reference speeds stay within caps and T axis speed stays
     <=50 counts/s soft cap (T planning cap remains 80, never
     scaled by speed%). */
  float lead[3]={0.0f,0.0f,0.0f};
  float extend=0.0f;
  for(int it=0;it<12;it++){
    extend=out->path[2]/50.0f*1000.0f-t_raw;
    if(extend<0.0f)extend=0.0f;
    for(int i=1;i<3;i++){
      float slack=t_raw-need[i]/caps[i]*1000.0f;
      float e=lead[i]-slack;
      if(e>extend)extend=e;
    }
    float t_phase=t_raw+extend;
    float off[3];
    for(int i=0;i<3;i++){
      float axis_ms=t_phase-lead[i];
      if(axis_ms<100.0f)axis_ms=100.0f;
      float v=out->path[i]/(axis_ms/1000.0f);
      float vlo=(i==0)?350.0f:((i==1)?400.0f:15.0f);
      float vhi=(i==0)?1200.0f:((i==1)?1750.0f:50.0f);
      if(v<vlo)v=vlo;
      if(v>vhi)v=vhi;
      off[i]=ph_approach_offset_ms(i,term_dir[i],out->path[i],
                                   legdist[i],v,pct);
    }
    float new1=b1_clamp(off[1]-off[0],-2000.0f,5200.0f);
    float new2=b1_clamp(off[2]-off[0],-1700.0f,1700.0f);
    lead[1]+=0.6f*(new1-lead[1]);
    lead[2]+=0.6f*(new2-lead[2]);
  }
  /* ---- Axis-offset alignment (2026-12-10, user-approved; spec
     2026-12-10-axis-offset-alignment-spec.md; RED
     tools/test_axis_offset_policy.py): fixed per-axis arrival-offset
     trim, applied AFTER the iterative lead solve as a pure shift.
     trim = formal-group Chi50-up mean arrival deviations
     (offline recalc a077642: V -415.7 / H -68.3 / T +484.1 ms,
     rounded). Gate: V up AND zero terminal legs on H (<=30) and T
     (<=20) -- the degenerate geometry the offsets were measured in.
     A global trim is proven wrong offline (formal panel-up spread
     399 -> 1090 ms predicted), so the gate is load-bearing.
     off[] is NOT recomputed after the trim: the lead->speed->offset
     feedback gain (~1.36 at Chi-up-50) would amplify the trim.
     extend is recomputed from the effective leads with the unchanged
     D3 rule so a positive T trim still extends the phase instead of
     pushing T past its cap. This supersedes the v3 start/stop
     compensation (commit 204e4c8, removed with its tables). */
  {
    static const float trim_ms[3]={-416.0f,-68.0f,484.0f};
    static const float tol[3]={100.0f,30.0f,20.0f};
    uint8_t gated=(term_dir[0]>0 && legdist[1]<=tol[1] &&
                   legdist[2]<=tol[2])?1:0;
    float eff[3];
    eff[0]=gated?trim_ms[0]:0.0f;
    eff[1]=b1_clamp(lead[1]+(gated?trim_ms[1]:0.0f)+cc_lead_trim_h_ms+((out->dv>=8000.0f && t_raw>=9000.0f)?cc_h_gated_trim_ms:0.0f),-2000.0f,5200.0f);
    eff[2]=b1_clamp(lead[2]+(gated?trim_ms[2]:0.0f)+cc_lead_trim_t_ms+((out->dv>=8000.0f && t_raw>=9000.0f)?cc_t_gated_trim_ms:0.0f),-1700.0f,1700.0f);
    extend=out->path[2]/50.0f*1000.0f-t_raw;
    if(extend<0.0f)extend=0.0f;
    for(int i=1;i<3;i++){
      float slack=t_raw-need[i]/caps[i]*1000.0f;
      float e=eff[i]-slack;
      if(e>extend)extend=e;
    }
    /* axis_trim dose scaling (spec Sec.42): after extend, delta
       on H/T trim components only; V eff and t_phase unchanged. */
    if(cc_trim_scale>0.5f && out->dv>0.0f){
      float f=b1_clamp(3921.0f/out->dv,0.30f,1.0f)*
              b1_clamp(50.0f/pct,0.5f,1.0f);
      if(cc_trim_scale>1.5f) f=f*f;
      eff[1]=b1_clamp(eff[1]+(f-1.0f)*(cc_lead_trim_h_ms+(gated?trim_ms[1]:0.0f)),-2000.0f,5200.0f);
      eff[2]=b1_clamp(eff[2]+(f-1.0f)*(cc_lead_trim_t_ms+(gated?trim_ms[2]:0.0f)),-1700.0f,1700.0f);
    }
    /* H reference advance (spec Sec.17): after extend, gated. */
    if(term_dir[0]>0 && legdist[1]>=1400.0f)
      eff[1]=b1_clamp(eff[1]+cc_h_advance_ms,-2000.0f,5200.0f);
    /* Gated H delay (spec Sec.38 cliff / Sec.41 continuous):
       after extend; V/T unchanged. */
    if(cc_h_delay_cont>0.5f){
      float slope=(term_dir[0]>0)?0.10f:(0.30f*cc_h_delay_dn);
      float scale=1.0f+(slope/300.0f)*((out->dv>3921.0f)?(out->dv-3921.0f):0.0f);
      float f_path=b1_clamp((out->path[1]-2000.0f)/1500.0f,0.0f,1.0f);
      float f_long=1.0f-b1_clamp((out->dv-8500.0f)/3000.0f,0.0f,1.0f);
      float f_pct=b1_clamp((pct-30.0f)/20.0f,0.0f,1.0f);
      float dose=b1_clamp(cc_h_delay_ms*scale*f_path*f_long*f_pct,-1500.0f,0.0f);
      eff[1]=b1_clamp(eff[1]+dose,-2000.0f,5200.0f);
    }else if(out->dv<6000.0f && out->path[1]>=4000.0f && pct>=50.0f){
      eff[1]=b1_clamp(eff[1]+cc_h_delay_ms,-2000.0f,5200.0f);
    }
    /* Speed/geometry-gated T delay (spec Sec.39): after extend,
       V-up mid-dv long-H/T-path >50% class only; V/H unchanged. */
    if(term_dir[0]>0 && out->dv<6000.0f && out->path[1]>=4000.0f &&
       out->path[2]>=150.0f && pct>50.0f)
      eff[2]=b1_clamp(eff[2]+cc_t_delay_ms,-1700.0f,1700.0f);
    out->lead_ms[0]=eff[0];
    out->lead_ms[1]=eff[1];
    out->lead_ms[2]=eff[2];
    out->extend_ms=extend;
    out->t_phase_ms=t_raw+extend;
  }
  for(int i=0;i<3;i++){
    out->axis_ms[i]=out->t_phase_ms-out->lead_ms[i];
    if(out->axis_ms[i]<100.0f)out->axis_ms[i]=100.0f;
    out->speed[i]=out->path[i]/(out->axis_ms[i]/1000.0f);
  }
  return out->degenerate?0:1;
}
/* Anchor k (0-based into wp) arrival time for one axis, ms from
   phase start, by cumulative path fraction. */
static float ph_anchor_tau_ms(const float start[3], const float wp[][3],
                              int n, int axis, int k, const PhPlan *plan){
  (void)n;
  if(plan->path[axis]<=0.0f) return 0.0f;
  float prev=start[axis], cum=0.0f;
  for(int j=0;j<=k;j++){
    float w=ph_clamp_wp(axis,wp[j][axis]);
    cum+=fabsf(w-prev); prev=w;
  }
  return plan->axis_ms[axis]*cum/plan->path[axis];
}
/* Polyline reference position for one axis at arc length arc
   (counts along the anchor polyline from start). Also reports the
   current leg direction (+1/-1/0) and whether arc is in the
   final leg when the pointers are non-NULL. */
static float ph_ref_pos(const float start[3], const float wp[][3], int n,
                        int axis, float arc, int *dir_out,
                        uint8_t *final_leg_out){
  float prev=start[axis];
  float remain=arc;
  for(int k=0;k<n;k++){
    float w=ph_clamp_wp(axis,wp[k][axis]);
    float leg=fabsf(w-prev);
    int dir=(w>prev)?1:((w<prev)?-1:0);
    if(remain<leg || k==n-1){
      float used=(remain<leg)?remain:leg;
      if(dir_out)*dir_out=dir;
      if(final_leg_out)*final_leg_out=(k==n-1)?1:0;
      return prev+(float)dir*used;
    }
    remain-=leg; prev=w;
  }
  if(dir_out)*dir_out=0;
  if(final_leg_out)*final_leg_out=1;
  return prev;
}
/* ---- Segment planner anchor sync/hold (2026-12-16, spec
   Sec.43, Refs #4; user-approved: H and T equal, all
   trajectories generic geometry semantics, AGENTS Sec.13).
   Runtime segplan: 0 = current polyline planner
   (tick-equivalent), 1 = segment planner (default since
   2026-12-16 oracle revision, spec Sec.44), 2 = segment + Step 2
   intermediate H/T early arrival. Segment k duration
   Dk=max(|dV|/vVplan, |dH|/Hcap(pct), |dT|/80) ms (floor
   300 ms), vVplan=dv/t_raw (current V cruise, <= Vcap);
   T cap 80 counts/s never scales with pct, segment time is
   set by the slowest axis. All axis references are linear
   within the segment and reach the anchor together at the
   segment end; an axis with |delta|<=tolerance holds the
   anchor value for the whole segment. Final segment adds
   the existing extend_ms and each axis reference duration
   is D_last-lead_i (existing lead/trim model), early axes
   hold the final anchor. Mode 2: intermediate H/T axis
   duration Dk-clamp(0.15*Dk,0,500) (arrive early, hold);
   V segment timing unchanged. No trajectory-name/ID
   branches: pure function of segment deltas and caps. */
static float cc_seg_plan = 1.0f; /* default adopted 2026-12-16 oracle revision (spec Sec.44, user-approved burn); 0=current polyline tool, 2=Step2 tool */
float Actuator_Get_Seg_Plan(void){ return cc_seg_plan; }
void Actuator_Set_Seg_Plan(float v){
  cc_seg_plan=b1_clamp(v,0.0f,2.0f);
}
typedef struct {
  float seg_ms[PH_MAX_WP];
  float axis_ms[PH_MAX_WP][3];
  float speed_seg[PH_MAX_WP][3];
  float total_ms;
  uint8_t n;
} PhSegPlan;
static uint8_t ph_seg_hold(float delta, int axis){
  static const float tol[3]={100.0f,30.0f,20.0f};
  return (fabsf(delta)<=tol[axis])?1:0;
}
static uint8_t ph_seg_compute(const float start[3], const float wp[][3],
                              int n, float pct, const PhPlan *plan,
                              int mode, PhSegPlan *out){
  if(n<=0 || n>PH_MAX_WP || plan->t_raw_ms<=0.0f) return 0;
  float v_vplan=plan->dv/(plan->t_raw_ms/1000.0f);
  if(v_vplan<=0.0f) return 0;
  int up=(ph_clamp_wp(0,wp[n-1][0])>=start[0])?1:0;
  float caps[3]={b1_v_cruise(pct,up), b1_h_cruise(pct), 80.0f};
  float seg_caps[3]={v_vplan, caps[1], 80.0f};
  float prev[3]={start[0],start[1],start[2]};
  out->n=(uint8_t)n; out->total_ms=0.0f;
  for(int k=0;k<n;k++){
    float d[3];
    for(int i=0;i<3;i++) d[i]=ph_clamp_wp(i,wp[k][i])-prev[i];
    float dk=300.0f;
    for(int i=0;i<3;i++){
      float t=fabsf(d[i])/seg_caps[i]*1000.0f;
      if(t>dk)dk=t;
    }
    /* final segment: no extend added; axis lo clamp below
       enforces cap feasibility against lead (Sec.43). */
    out->seg_ms[k]=dk;
    for(int i=0;i<3;i++){
      float axis_ms=dk;
      if(k==n-1 && ph_seg_hold(d[i],i)){
        axis_ms=dk; /* hold axis already at anchor: lead n/a */
      }else if(k==n-1){
        /* H reference may exceed planning cap in final segment:
           lead must enter terminal cap zone early (physical cap
           traversal is the delay lead compensates); V/T caps hard. */
        float lo=(i==1)?fabsf(d[i])/1100.0f*1000.0f:fabsf(d[i])/caps[i]*1000.0f;
        if(lo<500.0f)lo=500.0f;
        axis_ms=b1_clamp(dk-plan->lead_ms[i],lo,dk+2500.0f);
      }else if(mode>=2 && i>0 && !ph_seg_hold(d[i],i)){
        float early=b1_clamp(0.15f*dk,0.0f,500.0f);
        axis_ms=dk-early;
        if(i==2){ /* T safe cap 80 hard: no early beyond cap */
          float lo=fabsf(d[i])/caps[i]*1000.0f;
          if(axis_ms<lo)axis_ms=lo;
        }
      }
      out->axis_ms[k][i]=axis_ms;
      out->speed_seg[k][i]=ph_seg_hold(d[i],i)?0.0f:
        fabsf(d[i])/(axis_ms/1000.0f);
      prev[i]=ph_clamp_wp(i,wp[k][i]);
    }
    out->total_ms+=dk;
  }
  float last_axis=0.0f;
  for(int i=0;i<3;i++)
    if(out->axis_ms[n-1][i]>last_axis)last_axis=out->axis_ms[n-1][i];
  if(last_axis>out->seg_ms[n-1])
    out->total_ms+=last_axis-out->seg_ms[n-1];
  return 1;
}
/* Segment index at elapsed ms; also segment-local elapsed. */
static int ph_seg_index(const PhSegPlan *seg, float elapsed,
                        float *seg_elapsed_ms){
  float tau=0.0f;
  for(int k=0;k<seg->n;k++){
    if(elapsed<tau+seg->seg_ms[k] || k==seg->n-1){
      if(seg_elapsed_ms)*seg_elapsed_ms=elapsed-tau;
      return k;
    }
    tau+=seg->seg_ms[k];
  }
  if(seg_elapsed_ms)*seg_elapsed_ms=0.0f;
  return seg->n-1;
}
/* Segment reference position for one axis at elapsed ms. */
static float ph_seg_ref_pos(const float start[3], const float wp[][3],
                            int n, int axis, float elapsed,
                            const PhSegPlan *seg, int *dir_out,
                            uint8_t *final_leg_out, int *seg_out){
  float seg_el=0.0f;
  int k=ph_seg_index(seg,elapsed,&seg_el);
  float prev=(k==0)?start[axis]:ph_clamp_wp(axis,wp[k-1][axis]);
  float anchor=ph_clamp_wp(axis,wp[k][axis]);
  float d=anchor-prev;
  float prog=(seg->axis_ms[k][axis]>0.0f)?
    b1_clamp(seg_el/seg->axis_ms[k][axis],0.0f,1.0f):1.0f;
  if(dir_out)*dir_out=(d>0.0f)?1:((d<0.0f)?-1:0);
  if(final_leg_out)*final_leg_out=(k==n-1)?1:0;
  if(seg_out)*seg_out=k;
  return prev+d*prog;
}
/* END PHASE BLOCK */
#define GL_REDRIVE_BUDGET 2
static uint8_t b1_plan_ok=0;
static float gl_dt_ms=100.0f;
static float gl_seg_end_gated[3];
static uint8_t gl_seg_end_valid=0, gl_seg_ended=0;
static const char *gl_axis_name(int i){ return i==0?"V":((i==1)?"H":"T"); }
static void gl_snapshot_seg_end(void){
  for(int i=0;i<3;i++){ if(!gl_init_done[i]){ gl_seg_end_valid=0; gl_seg_ended=0; return; } }
  for(int i=0;i<3;i++) gl_seg_end_gated[i]=gl_gated[i];
  gl_seg_end_valid=1; gl_seg_ended=1;
}
/* FAULT terminal state (step 5, user decision 2; narrowed by user
   decision 2026-12-08 17:38): only position-unknown NO_SYNC / N_FAULT
   stops the WHOLE machine -- all three axes output 0, each axis
   SYSTEM_PAUSE, current_state = SYSTEM_ERROR -- prints
   FAULT <axis> <reason> <rem_filtered> <tick>, and latches until an
   explicit stop:1 (Task_Move_Stop -> ActuatorSystem_Stop) or a power
   cycle. A new SetTarget / SetTarget_withoutInit / run:1 while latched
   prints "REFUSED: fault latched" and does not move. Terminal
   overshoot / retry-exhausted are NOT faults any more: see
   b1_terminal_warn below. */
static uint8_t gl_fault_latched=0;
uint8_t Actuator_Fault_Latched(void){ return gl_fault_latched; }
/* Boot-sync gate (step-7 smoke fix, Refs #4): the gate feed in
   ActuatorSystem_Update runs only while Encoder_Ready() is true, so
   INIT can never complete on five pre-sync 0s (Encoder_Read returns
   encoder.Value[], zero-initialised until each axis's first Modbus
   response). While !Encoder_Ready(), last_good / gate age / INIT are
   untouched. Boot-sync timeout (same "rejection is never silent
   forever" principle): if no axis has ever synced within 50 Update
   ticks (5 s at 10 Hz) after boot, enter FAULT on the first axis whose
   Raw_Value is still 0, reason NO_SYNC, via gl_enter_fault (same
   format: FAULT <axis> NO_SYNC <rem> <tick>, rem = target - gated,
   0 at boot with no plan active). Normal sync completes ~1.2 s after
   boot (1 s boot encoder pause + ~200 ms poll of 3 axes), so 5 s
   cannot misfire in normal operation. Once any sync has been seen
   (gl_sync_seen) the timeout is permanently disarmed; later loss of
   sync is the gate's N_FAULT business, not this path's. The counter
   is boot-anchored and is NOT reset by stop:1, so a still-unsynced
   encoder re-faults on the next tick after a clear -- the condition
   persists, and silence would be a lie. */
#define GL_NOSYNC_TICKS 50
static uint8_t gl_sync_seen=0;
static uint8_t gl_nosync_ticks=0;
static void gl_enter_fault(int i, const char *reason, float rem){
  if(gl_fault_latched) return;
  gl_fault_latched=1;
  sg_fault();
  sg_revoke_plan();
  HandleSystemError();
  Actuator* aa[3]={&vertical_actuator,&horizontal_actuator,&tilt_actuator};
  for(int j=0;j<3;j++){ b1_fault[j]=1; aa[j]->state=SYSTEM_PAUSE; }
  printf("FAULT %s %s %.0f %lu\n", gl_axis_name(i), reason, rem, (unsigned long)HAL_GetTick());
}
/* Clearing path (confirmed in Task_Move_Stop / stop:1 handling):
   stop:1 calls Task_Move_Stop() -> ActuatorSystem_Stop(), which calls
   this helper. Clearing also resets the per-axis gate faults so the
   next accepted sample can re-anchor the gate; a still-bad encoder
   re-faults after 15 more rejected ticks. Power cycle clears
   everything (static zero-init). Returns 1 if a latch was cleared. */
static uint8_t gl_clear_fault(void){
  if(!gl_fault_latched) return 0;
  gl_fault_latched=0;
  for(int i=0;i<3;i++){ b1_fault[i]=0; gl_gate_fault[i]=0; gl_gate_fault_tick[i]=0; gl_age[i]=0; gl_cand_valid[i]=0; gl_cand_run[i]=0; gl_kb_run[i]=0; }
  return 1;
}
/* Terminal tolerance error (user decision 2026-12-08 17:38): overshoot
   and retry-exhausted no longer stop/latch the machine. The axis is
   done/degraded for this segment, output 0, never auto-reverses, and
   the segment / repeat trajectory may continue. Recorded once per
   axis per segment; b1_plan resets b1_degraded. Position-unknown
   NO_SYNC / N_FAULT above remain whole-machine FAULTs because the
   axis position itself cannot be trusted. */
static void b1_terminal_warn(int i, const char *reason, float rem, const char *path){
  if(!b1_degraded[i]){
    b1_degraded[i]=1;
    printf("TERMINAL WARN %s %s rem=%.0f tick=%lu %s\n", gl_axis_name(i), reason, rem, (unsigned long)HAL_GetTick(), path);
  }
  b1_done[i]=1; b1_cut[i]=1; b1_still[i]=0;
}



/* Hybrid SCORE: advisory on-device segment metrics (debug-gated).
   Read-only w.r.t. control state; host panel_score.py is authoritative.
   Per-tick raw history is stored; at segment close the metrics are
   computed from the history with the same definitions as the host:
   run-based glitch cleaning, 300 ms forward-window velocity, frozen
   settle definition. */
static uint32_t sc_seg=0, sc_open_tick=0, sc_fin_tick=0;
static int sc_fin_idx=-1; /* history index of the FinishMotion sample */
static uint8_t sc_active=0, sc_fin=0;
/* Set by ActuatorSystem_SetTarget (init variant) before b1_plan():
   the segment it opens is out of test scope -- the repeat home
   return (REPEAT_HOME_STATE), a single panel move, or a seg:
   diagnostic -- so no SCORE line is emitted for it (user decision
   2026-12-07: home phase not in test scope). The up/down repeat
   segments all open via the withoutInit variant and are unaffected.
   Consumed by sc_open(); sc_seg still increments so device segment
   numbers stay aligned with host set-target indices. */
static uint8_t sc_suppress_next=0;
static float sc_start[3], sc_tgt[3], sc_pos[3], sc_fin_pos[3];
static float sc_prev_raw[3]; static uint8_t sc_prev_init[3];
static int16_t sc_hist_pos[3][320]; static uint32_t sc_hist_t[320]; static int sc_hist_n=0;
static int sc_glitch=0;
static float sc_cleaned[320];
static int16_t sc_vel[320]; static uint16_t sc_vel_idx[320]; static uint8_t sc_vel_cruise[320]; static int16_t sc_vel_err[320];
static int16_t sc_cruise[320]; static int16_t sc_tmp[320];
static uint16_t sc_rs[320]; static uint16_t sc_re[320];
static void sc_clean(int ax){
  int n=sc_hist_n;
  for(int k=0;k<n;k++) sc_cleaned[k]=sc_hist_pos[ax][k];
  float tol=(ax==0)?100:((ax==1)?30:20);
  int nr=0;
  for(int k=0;k<n;k++){ if(nr>0 && sc_hist_pos[ax][k]==sc_hist_pos[ax][sc_rs[nr-1]]) sc_re[nr-1]=k; else { sc_rs[nr]=k; sc_re[nr]=k; nr++; } }
  for(int r=1;r+1<nr;r++){
    if(sc_re[r]-sc_rs[r]+1>16) continue;
    float c=sc_hist_pos[ax][sc_rs[r]];
    float a=sc_cleaned[sc_re[r-1]];
    float b=sc_hist_pos[ax][sc_rs[r+1]];
    float dev=fabsf(c-(a+b)/2);
    float flank=fabsf(b-a);
    float lim=(2*tol>dev)?2*tol:dev;
    if(dev>tol && flank<=lim){
      for(int k=sc_rs[r];k<=sc_re[r];k++){ float frac=(float)(k-(sc_rs[r]-1))/(sc_re[r]-sc_rs[r]+2); sc_cleaned[k]=a+(b-a)*frac; }
    }
  }
  /* Trailing glitch anchor (FinishMotion position): a trailing run
     (<=16 samples) that deviates from the FinishMotion position by
     >1 tolerance while the run before it agrees with FinishMotion
     within tolerance is a glitch. Round 4 showed the V encoder
     returning 1671 for up to 9 consecutive samples (~900 ms) after
     the axis settled, which the <=4 cap could not clean and which
     then became final_pos / a fake settle (run 2 seg 5 err -12287,
     run 1 seg 10 err -207, run 2 seg 0/10). The discriminator is the
     fin anchor, not the deviation size: the 1671 value sits only
     ~200-300 counts from positions near 1900, so a glitch-scale
     threshold would miss it. Genuine post-fin creep observed so far
     is <=76 counts (<1 tolerance), so it never trips this rule. Only
     when sc_fin is set; at next-open emits without FinishMotion
     there is no anchor. */
  if(sc_fin && nr>=2){
    int r=nr-1;
    if(sc_re[r]-sc_rs[r]+1<=16){
      float c=sc_hist_pos[ax][sc_rs[r]];
      float prev=sc_cleaned[sc_re[r-1]];
      if(fabsf(c-sc_fin_pos[ax])>tol && fabsf(prev-sc_fin_pos[ax])<=tol){
        for(int k=sc_rs[r];k<=sc_re[r];k++) sc_cleaned[k]=prev;
      }
    }
  }
}
/* Median of the first 3 cleaned samples: the segment-start estimator
   shared with the host (panel_score.seg_start). Robust to a glitch on
   the first sample (e.g. V=1671); the host's first BM row is this
   history's first sample, so both sides compute identical progress
   windows. Call only right after sc_clean(ax). */
static float sc_med3(void){
  float v[3]; int m=(sc_hist_n<3)?sc_hist_n:3;
  for(int k=0;k<m;k++) v[k]=sc_cleaned[k];
  for(int i=0;i<m;i++) for(int j=i+1;j<m;j++) if(v[j]<v[i]){float t=v[i];v[i]=v[j];v[j]=t;}
  return (m>0)?v[m/2]:0;
}
static void sc_emit(void){
  if(!sc_active) return;
  /* No-op segment (e.g. the duplicate WP1 set-target at repeat up
     start: the axis is already there, the next set-target follows
     within ~1 tick, so the host sees no BM rows in its window).
     With <2 history samples there is no velocity or settle
     information; emitting an instant-position SCORE line only
     creates a host "segment present / host missing" mismatch
     (round 5 run 1, device seg 2). Skip the emit. */
  if(sc_hist_n<2){ sc_active=0; return; }
  Actuator* a[3]={&vertical_actuator,&horizontal_actuator,&tilt_actuator};
  int n=sc_hist_n;
  /* (b) FinishMotion anchor from history median (round 6): the raw
     FinishMotion reading can itself be the 1671 glitch (run 3 seg 7:
     fin V=1671, board err -6351 vs host +5882; run 1 seg 6 fin_err
     -12287; run 3 seg 28 fin_err -12287). When the anchor is the
     glitch value the trailing fixup in sc_clean cannot fire (the
     genuine settled run disagrees with the glitch anchor), so the
     glitch run becomes final_pos / a fake settle. Mirror the host
     round-4 fin check: replace the anchor with the median of
     history samples +-10 around the fin sample when it differs by
     >50 counts. A <=9-sample burst cannot dominate the 21-sample
     median. Only the SCORE anchor is corrected; control state is
     untouched. Runs before any sc_clean call so both the trailing
     fixup and fin_err use the corrected anchor. */
  if(sc_fin && sc_fin_idx>=0 && n>0){
    int lo=sc_fin_idx-10; if(lo<0) lo=0;
    int hi=sc_fin_idx+10; if(hi>n-1) hi=n-1;
    if(hi-lo+1>=3){
      for(int i=0;i<3;i++){
        int16_t w[21]; int m=0;
        for(int k=lo;k<=hi;k++) w[m++]=sc_hist_pos[i][k];
        for(int x=0;x<m;x++) for(int y=x+1;y<m;y++) if(w[y]<w[x]){int16_t t=w[x];w[x]=w[y];w[y]=t;}
        float med=(m%2)?w[m/2]:(w[m/2-1]+w[m/2])/2.0f;
        if(fabsf(sc_fin_pos[i]-med)>50) sc_fin_pos[i]=med;
      }
    }
  }
  /* V smoothness from cleaned history, forward 300 ms window */
  sc_clean(0);
  float start0=sc_med3();
  float dist0=fabsf(sc_tgt[0]-start0); float sign0=(sc_tgt[0]>=start0)?1:-1;
  int vel_n=0;
  int j=0;
  for(int i=0;i<n;i++){
    if(j<=i) j=i+1;
    while(j<n && sc_hist_t[j]-sc_hist_t[i]<300) j++;
    if(j>=n) break;
    float dt=(sc_hist_t[j]-sc_hist_t[i])/1000.0f;
    if(dt>0 && vel_n<320){
      sc_vel[vel_n]=(int16_t)((sc_cleaned[j]-sc_cleaned[i])/dt*sign0);
      sc_vel_idx[vel_n]=(uint16_t)i;
      sc_vel_err[vel_n]=(int16_t)fabsf(sc_cleaned[i]-sc_tgt[0]);
      float prog=(dist0>0)?((sc_cleaned[i]-start0)*sign0/dist0):0;
      sc_vel_cruise[vel_n]=(dist0>=500 && prog>=0.2f && prog<=0.8f && sc_vel_err[vel_n]>100)?1:0;
      vel_n++;
    }
  }
  int cn=0;
  for(int k=0;k<vel_n;k++) if(sc_vel_cruise[k]) sc_cruise[cn++]=sc_vel[k];
  float med=0, cv=0, jerk=0; int pauses=0; long pause_ms=0;
  if(cn>0){
    for(int k=0;k<cn;k++) sc_tmp[k]=sc_cruise[k];
    for(int i=0;i<cn;i++) for(int jj=i+1;jj<cn;jj++) if(sc_tmp[jj]<sc_tmp[i]){int16_t t=sc_tmp[i];sc_tmp[i]=sc_tmp[jj];sc_tmp[jj]=t;}
    med=(cn%2)?sc_tmp[cn/2]:(sc_tmp[cn/2-1]+sc_tmp[cn/2])/2;
    float mean=0; for(int k=0;k<cn;k++) mean+=sc_cruise[k]; mean/=cn;
    if(mean>0){ float var=0; for(int k=0;k<cn;k++){float d=sc_cruise[k]-mean; var+=d*d;} cv=sqrtf(var/cn)/mean; }
    float js=0; int jn=0;
    for(int k=1;k<vel_n;k++) if(sc_vel_cruise[k]&&sc_vel_cruise[k-1]){ float dt=(sc_hist_t[sc_vel_idx[k]]-sc_hist_t[sc_vel_idx[k-1]])/1000.0f; if(dt>0){ float jk=(sc_vel[k]-sc_vel[k-1])/dt; js+=jk*jk; jn++; } }
    if(jn>0) jerk=sqrtf(js/jn);
    if(med>0){ float thr=0.1f*med; int started=0; uint32_t rf=0, rl=0; int inrun=0;
      for(int k=0;k<vel_n;k++){ float v=sc_vel[k]; if(v>=thr) started=1; int low=started && sc_vel_err[k]>100 && v<thr;
        if(low){ if(!inrun){rf=sc_hist_t[sc_vel_idx[k]]; inrun=1;} rl=sc_hist_t[sc_vel_idx[k]]; }
        else if(inrun){ long dur=(long)(rl-rf)+100; if(dur>=300){pauses++; pause_ms+=dur;} inrun=0; } }
      if(inrun){ long dur=(long)(rl-rf)+100; if(dur>=300){pauses++; pause_ms+=dur;} }
    }
  }
  long v_delay=-1;
  if(dist0>=100 && n>0){ for(int k=0;k<n;k++) if(fabsf(sc_cleaned[k]-start0)>=3){ v_delay=(long)(sc_hist_t[k]-sc_hist_t[0]); break; } }
  long err[3], settle_ms[3]; int settled[3]; long smin=-1, smax=-1; int ntr=0;
  for(int i=0;i<3;i++){
    sc_clean(i);
    float final_pos=(n>0)?sc_cleaned[n-1]:sc_pos[i];
    settled[i]=0; settle_ms[i]=-1;
    int run_start=-1;
    for(int k=0;k<n;k++){
      if(fabsf(sc_cleaned[k]-final_pos)<=2){ if(run_start<0) run_start=k;
        if(sc_hist_t[k]-sc_hist_t[run_start]>=500){ settled[i]=1; settle_ms[i]=(long)(sc_hist_t[run_start]-sc_open_tick); break; } }
      else run_start=-1;
    }
    /* Landing error is the settle position when settled (frozen
       definition, as the host scores it), else the final position. */
    float err_pos=settled[i]?sc_cleaned[run_start]:final_pos;
    err[i]=(long)(err_pos-sc_tgt[i]);
    float dist=fabsf(sc_tgt[i]-sc_med3());
    if(dist>=5*a[i]->target_tolerance && settled[i]){ ntr++; if(smin<0||settle_ms[i]<smin)smin=settle_ms[i]; if(settle_ms[i]>smax)smax=settle_ms[i]; }
  }
  long spread=(ntr>=2)?(smax-smin):-1;
  long fin_err[3]; for(int i=0;i<3;i++) fin_err[i]=sc_fin?(long)(sc_fin_pos[i]-sc_tgt[i]):9999;
  if(Actuator_debug!=0) printf("SCORE,seg=%lu,tgt=%d/%d/%d,v_delay=%ld,v_cv=%ld,v_jerk=%ld,v_pauses=%d,v_pause_ms=%ld,v_n=%d,err=%ld/%ld/%ld,settle=%ld/%ld/%ld,spread=%ld,fin_err=%ld/%ld/%ld,settled=%d%d%d,glitch=%d\n",
    (unsigned long)sc_seg,(int)sc_tgt[0],(int)sc_tgt[1],(int)sc_tgt[2],v_delay,(long)(cv*1000),(long)jerk,pauses,pause_ms,cn,
    err[0],err[1],err[2],settle_ms[0],settle_ms[1],settle_ms[2],spread,fin_err[0],fin_err[1],fin_err[2],settled[0],settled[1],settled[2],sc_glitch);
  sc_active=0;
}
static void sc_open(void){
  if(sc_active) sc_emit();
  Actuator* a[3]={&vertical_actuator,&horizontal_actuator,&tilt_actuator};
  sc_seg++;
  if(sc_suppress_next){ sc_suppress_next=0; sc_active=0; sc_fin=0; sc_fin_idx=-1; sc_hist_n=0; return; }
  sc_active=1; sc_fin=0; sc_fin_idx=-1; sc_open_tick=HAL_GetTick(); sc_glitch=0; sc_hist_n=0;
  for(int i=0;i<3;i++){ sc_start[i]=b1_start[i]; sc_tgt[i]=a[i]->target_position; sc_pos[i]=a[i]->current_position; sc_prev_raw[i]=a[i]->current_position; sc_prev_init[i]=1; }
}
static void sc_finish(void){
  if(!sc_active) return;
  sc_fin=1; sc_fin_tick=HAL_GetTick();
  /* The fin sample is the last history sample: sc_update records the
     current tick before IsTargetReached runs in the same Update. */
  sc_fin_idx=(sc_hist_n>0)?(sc_hist_n-1):-1;
  for(int i=0;i<3;i++) sc_fin_pos[i]=sc_pos[i];
}
static void sc_update(void){
  if(!sc_active) return;
  Actuator* a[3]={&vertical_actuator,&horizontal_actuator,&tilt_actuator};
  uint32_t now=HAL_GetTick();
  for(int i=0;i<3;i++){
    float raw=a[i]->current_position;
    if(sc_prev_init[i] && fabsf(raw-sc_prev_raw[i])>=600) sc_glitch++;
    sc_prev_raw[i]=raw; sc_prev_init[i]=1;
    sc_pos[i]=raw;
  }
  if(sc_hist_n<320){ for(int i=0;i<3;i++) sc_hist_pos[i][sc_hist_n]=(int16_t)sc_pos[i]; sc_hist_t[sc_hist_n]=now; sc_hist_n++; }
  if(sc_fin){
    int all=1, ntr=0;
    for(int i=0;i<3;i++){ sc_clean(i); float dist=fabsf(sc_tgt[i]-sc_med3()); if(dist<5*a[i]->target_tolerance) continue;
      ntr++;
      /* Trailing stability only, on the cleaned history: an earlier
         stable run must not close the segment before later creep (H
         crept -21 counts after FinishMotion in round 3, seg 0). The
         stable run must reach the last sample and span >=500 ms. */
      float final_pos=(sc_hist_n>0)?sc_cleaned[sc_hist_n-1]:sc_pos[i]; int ok=0;
      int k=sc_hist_n-1;
      while(k>=0 && fabsf(sc_cleaned[k]-final_pos)<=2) k--;
      if(sc_hist_n>0 && sc_hist_t[sc_hist_n-1]-sc_hist_t[k+1]>=500) ok=1;
      if(!ok) all=0; }
    /* A segment with no traveled axis must not emit on the vacuous
       all-settled path: the home segment (all planned distances below
       5x tolerance) emitted 62 ms after FinishMotion in round 4,
       before the H creep finished, so err used the pre-creep value.
       It must not emit on the 3000 ms timeout either: the timeout
       instant is arbitrary against stale-read excursions (round 4
       run 3 seg 0: H blipped back to its pre-creep value 6061 for
       ~400 ms straddling fin+3000 ms), so the emit-time final is a
       random sample of the stand period. It instead emits at the next
       segment open, with the same full stand history the host window
       sees. The 3000 ms timeout only applies when at least one axis
       traveled (the terminal segment). */
    if((all && ntr>0) || (ntr>0 && now-sc_fin_tick>3000)) sc_emit();
  }
}

/* Plan from the GATED position (step 2, spec §3.2/§3.5). Returns 1 on
   success, 0 on refusal. On refusal the caller revokes any previous plan
   (Sec.51, old-plan continuation abolished) -- the refused target is restored from b1_start+b1_dist and
   no new segment opens -- exactly as Replica.do_plan returns early in
   tools/replay_gated.py. "Do not move" means: never act on the refused
   target; stopping the whole machine on a transient glitch at replan
   time would strand it mid-trajectory (the task layer has no timeout
   to recover), while the old plan keeps the machine moving toward a
   target the task layer will advance past on look-ahead / FINISH.
   Refusal cases: gate not armed (INIT), gated stale (age>2), or the
   plan-start jump guard (below). The jump guard applies ONLY when the
   previous segment ended (gl_seg_ended): a mid-motion replan
   legitimately finds the axis far from the previous segment's end, so
   guarding there would refuse every look-ahead replan. Its threshold
   is D0 at the nominal 100 ms tick. */
static uint8_t ph_active=0;
static uint8_t ph_seg_active=0; /* Sec.43, cleared by b1_plan */
static uint8_t b1_plan(void){
  ph_active=0; ph_seg_active=0;
  Actuator* a[3]={&vertical_actuator,&horizontal_actuator,&tilt_actuator};
  float lim[3]={14733,6023,369};
  b1_speed_pct = total_speed_factor*100; if(b1_speed_pct<30) b1_speed_pct=30; if(b1_speed_pct>100) b1_speed_pct=100;
  int init_ok=1, max_age=0;
  for(int i=0;i<3;i++){ if(!gl_init_done[i]) init_ok=0; if(gl_age[i]>max_age) max_age=gl_age[i]; }
  if(!init_ok){
    for(int i=0;i<3;i++) a[i]->target_position=b1_start[i]+b1_dist[i];
    printf("PLAN REFUSED: no gated start\n");
    return 0;
  }
  if(max_age>2){
    for(int i=0;i<3;i++) a[i]->target_position=b1_start[i]+b1_dist[i];
    printf("PLAN REFUSED: stale gated start age=%d\n", max_age);
    return 0;
  }
  if(gl_seg_end_valid && gl_seg_ended){
    for(int i=0;i<3;i++){
      if(fabsf(gl_gated[i]-gl_seg_end_gated[i])>gl_d0(i,0.1f)){
        for(int j=0;j<3;j++) a[j]->target_position=b1_start[j]+b1_dist[j];
        printf("PLAN REFUSED: start jump %s gated=%.0f prev_end=%.0f\n", gl_axis_name(i), gl_gated[i], gl_seg_end_gated[i]);
        return 0;
      }
    }
  }
  for(int i=0;i<3;i++){ a[i]->target_position=b1_clamp(a[i]->target_position, a[i]->min_position, lim[i]); b1_start[i]=gl_gated[i]; b1_dist[i]=a[i]->target_position-gl_gated[i]; b1_done[i]=(fabsf(b1_dist[i])<=a[i]->target_tolerance); b1_cut[i]=0; b1_still[i]=0; b1_degraded[i]=0; b1_redrive_budget[i]=GL_REDRIVE_BUDGET; b1_fault[i]=0; b1_settle_ms[i]=0; b1_settle_ref[i]=gl_gated[i]; b1_last_pos[i]=gl_gated[i]; b1_vel[i]=0; }
  b1_t_stall_start=0; b1_t_stall_dir=0; b1_t_stall_ref=gl_gated[2]; b1_t_boost=0;
  float Tv=fabsf(b1_dist[0])/b1_v_cruise(b1_speed_pct,b1_dist[0]>=0)*1000;
  float Th=fabsf(b1_dist[1])/b1_h_cruise(b1_speed_pct)*1000;
  float Tt=fabsf(b1_dist[2])/b1_t_max_speed(b1_dist[2])*1000;
  float T=Tv; if(Th>T)T=Th; if(Tt>T)T=Tt; if(T<800)T=800;
  b1_seg_T=(uint32_t)T; b1_seg_start=HAL_GetTick();
  { float vv=fabsf(b1_dist[0])/(T/1000); b1_cruise_duty[0]=b1_clamp((8+vv*0.03f)*((b1_dist[0]>=0)?cc_vff_up:cc_vff_down),12,95); b1_v_ramp0=((b1_v_duty_prev>0)==(b1_dist[0]>=0))?fabsf(b1_v_duty_prev):0; }
  float vh=fabsf(b1_dist[1])/(T/1000); b1_cruise_duty[1]=b1_clamp(15+vh*0.045,18,95);
  float vt=fabsf(b1_dist[2])/(T/1000); b1_cruise_duty[2]=b1_clamp(CC_T_FF_BASE+vt*CC_T_FF_K,CC_T_DUTY_FLOOR,95);
  gl_seg_ended=0; b1_plan_ok=1; cc_v_est_reset(); cc_h_est_reset(); cc_vel_pi_reset(); sc_open();
  return 1;
}

/* ---- Batch 2b phase execution (spec step 4, user-approved
   2026-12-09 11:02 HKT D1-D4): repeat up/down hand the whole
   waypoint sequence to the control layer; seg:/home/single moves
   keep the per-sub-segment b1_plan path verbatim (ph_active=0).
   Reference: per-axis polyline at constant speed magnitude over
   axis_ms[i]=Tphase-lead_i. Terminal cap/cut/done act only in
   the final leg; intermediate anchors never trigger done/cut.
   H/T reversal duty crosses zero slew-limited over
   CC_PH_REVERSAL_MS (250 ms); stall detection is exempt in that
   window. T low-speed (step 3 calibration, TF seg 1643): duty
   ~30 cannot break stiction from rest (two stall boosts to
   53/73 needed), once moving duty 30-32 sustains 36-41
   counts/s; so the anti-stiction floor 44 applies only at leg
   start until displacement >=3 counts (max 1.5 s) and on stall
   boost, cruise duty is feedforward+P and may fall to 0 while
   T is ahead of reference by more than tolerance (no reverse).
   V progress P uses along-track error in phase (segment code
   is direction-blind: down-phase V ahead of reference got more
   duty, panelC down settle offset -1832 ms). Redrive in phase
   = duty boost + budget, never replan (would
   change vV). stop:1 fault clear keeps the phase plan, so the
   known old-plan continuation continues the whole phase. */
static PhPlan ph_plan;
static float ph_start[3];
static float ph_wp[PH_MAX_WP][3];
static int ph_n=0;
static int ph_dir[3], ph_final_dir[3];
static uint8_t ph_final_leg[3];
static float ph_ref[3], ph_prev_signed[3], ph_boost[3];
static uint8_t b1_h_stall_rescue=0; /* Sec.50 hfloor latch */
static float ph_leg_start_pos[3];
/* Segment planner execution state (spec Sec.43). */
static PhSegPlan ph_segplan;
static int ph_seg_cur=0;
static float ph_seg_speed[3];
static uint8_t ph_seg_hold_axis[3];
static float ph_final_leg_start[3];
static uint32_t ph_dir_change_tick[3], ph_leg_start_tick[3];
/* Revoke every active/pending plan artifact (Sec.51): duty loop,
   phase/segment planner, CUT/redrive/hold residue, stall latch. */
static void sg_revoke_plan(void){
  b1_plan_ok=0; ph_active=0; ph_seg_active=0;
  for(int i=0;i<3;i++){ b1_cut[i]=0; b1_still[i]=0;
    b1_redrive_budget[i]=0; ph_boost[i]=0; gl_prev_duty[i]=0; }
  b1_h_stall_rescue=0; b1_t_boost=0;
}
/* Returns 1 phase started, 0 degenerate (caller falls back to
   sub-segments), -1 fault latched, -2 gate not ready/stale/jump
   (retryable: panelD TF1651, V 1671 burst age=10 at phase start
   aborted the whole repeat). vht = n anchor triples W1..Wn. */
int8_t ActuatorSystem_SetPhase(const uint16_t *vht, uint8_t n){
  Actuator* a[3]={&vertical_actuator,&horizontal_actuator,&tilt_actuator};
  if(gl_fault_latched){ printf("REFUSED: fault latched\n"); return -1; }
  if(!sg_can_plan()){ printf("REFUSED: stop contract\n"); return -1; }
  if(n==0 || n>PH_MAX_WP) return 0;
  b1_speed_pct = total_speed_factor*100; if(b1_speed_pct<30) b1_speed_pct=30; if(b1_speed_pct>100) b1_speed_pct=100;
  int init_ok=1, max_age=0;
  for(int i=0;i<3;i++){ if(!gl_init_done[i]) init_ok=0; if(gl_age[i]>max_age) max_age=gl_age[i]; }
  if(!init_ok){ printf("PLAN REFUSED: no gated start\n"); sg_plan_refused(); sg_revoke_plan(); sg_zero_all(); return -2; }
  if(max_age>2){ printf("PLAN REFUSED: stale gated start age=%d\n", max_age); sg_plan_refused(); sg_revoke_plan(); sg_zero_all(); return -2; }
  if(gl_seg_end_valid && gl_seg_ended){
    for(int i=0;i<3;i++){
      if(fabsf(gl_gated[i]-gl_seg_end_gated[i])>gl_d0(i,0.1f)){
        printf("PLAN REFUSED: start jump %s gated=%.0f prev_end=%.0f\n", gl_axis_name(i), gl_gated[i], gl_seg_end_gated[i]);
        sg_plan_refused(); sg_revoke_plan(); sg_zero_all(); return -2;
      }
    }
  }
  float start[3]={gl_gated[0],gl_gated[1],gl_gated[2]};
  float wp[PH_MAX_WP][3];
  for(int k=0;k<n;k++) for(int i=0;i<3;i++) wp[k][i]=(float)vht[k*3+i];
  PhPlan plan;
  if(!ph_plan_compute(start,wp,n,b1_speed_pct,&plan)){
    printf("PHASE degenerate fallback t_raw=%.0f dv=%.0f\n", plan.t_raw_ms, plan.dv);
    return 0;
  }
  ph_plan=plan; ph_n=n;
  ph_seg_active=0; ph_seg_cur=0;
  if(cc_seg_plan>=0.5f &&
     ph_seg_compute(start,wp,n,b1_speed_pct,&plan,
                    (cc_seg_plan>=1.5f)?2:1,&ph_segplan))
    ph_seg_active=1;
  for(int i=0;i<3;i++){
    ph_start[i]=start[i];
    a[i]->target_position=ph_clamp_wp(i,wp[n-1][i]);
    b1_start[i]=start[i];
    b1_dist[i]=a[i]->target_position-start[i];
    b1_done[i]=(plan.path[i]<=a[i]->target_tolerance);
    b1_cut[i]=0; b1_still[i]=0; b1_degraded[i]=0;
    b1_redrive_budget[i]=GL_REDRIVE_BUDGET; b1_fault[i]=0;
    b1_settle_ms[i]=0; b1_settle_ref[i]=start[i];
    b1_last_pos[i]=start[i]; b1_vel[i]=0;
    ph_boost[i]=0; ph_prev_signed[i]=0; cc_outlp_state[i]=0; if(i==1)b1_h_stall_rescue=0;
    ph_leg_start_pos[i]=start[i];
    ph_dir_change_tick[i]=HAL_GetTick()-1000;
    ph_leg_start_tick[i]=HAL_GetTick();
    float prev=(n>=2)?ph_clamp_wp(i,wp[n-2][i]):start[i];
    ph_final_leg_start[i]=prev;
    float fin=a[i]->target_position;
    ph_final_dir[i]=(fin>prev)?1:((fin<prev)?-1:((b1_dist[i]>0)?1:-1));
    if(ph_seg_active){
      ph_ref[i]=ph_seg_ref_pos(start,wp,n,i,0,&ph_segplan,&ph_dir[i],&ph_final_leg[i],0);
      ph_seg_speed[i]=ph_segplan.speed_seg[0][i];
      ph_seg_hold_axis[i]=(ph_seg_speed[i]<=0.0f)?1:0;
    }else{
      ph_ref[i]=ph_ref_pos(start,wp,n,i,0,&ph_dir[i],&ph_final_leg[i]);
      ph_seg_speed[i]=plan.speed[i]; ph_seg_hold_axis[i]=0;
    }
    if(ph_dir[i]==0) ph_dir[i]=ph_final_dir[i];
  }
  for(int k=0;k<n;k++) for(int i=0;i<3;i++) ph_wp[k][i]=wp[k][i];
  b1_t_stall_start=0; b1_t_stall_dir=0; b1_t_stall_ref=start[2]; b1_t_boost=0;
  b1_seg_T=(uint32_t)(ph_seg_active?ph_segplan.total_ms:plan.t_phase_ms);
  b1_seg_start=HAL_GetTick();
  b1_cruise_duty[0]=b1_clamp((8+plan.speed[0]*0.03f)*((ph_dir[0]>=0)?cc_vff_up:cc_vff_down),12,95);
  b1_v_ramp0=((b1_v_duty_prev>0)==(b1_dist[0]>=0))?fabsf(b1_v_duty_prev):0;
  b1_cruise_duty[1]=b1_clamp(15+plan.speed[1]*0.045f,18,95);
  b1_cruise_duty[2]=b1_clamp((CC_T_FF_BASE+plan.speed[2]*CC_T_FF_K)*(cc_tcut>0.0f?(ph_dir[2]>=0?cc_tff_up:cc_tff_down):1.0f),0,95);
  gl_seg_ended=0; b1_plan_ok=1; cc_v_est_reset(); cc_h_est_reset(); cc_vel_pi_reset();
  ph_active=1;
  sg_plan_started();
  current_state=SYSTEM_MOVING;
  for(int i=0;i<3;i++) a[i]->state=SYSTEM_MOVING;
  sc_open();
  printf("PHASE plan n=%d t_raw=%.0f extend=%.0f t_phase=%.0f leadV=%.0f leadH=%.0f leadT=%.0f vV=%.0f vH=%.0f vT=%.1f speed=%.0f segplan=%.0f seg_total=%.0f\n",
         n, plan.t_raw_ms, plan.extend_ms, plan.t_phase_ms,
         plan.lead_ms[0], plan.lead_ms[1], plan.lead_ms[2], plan.speed[0],
         plan.speed[1], plan.speed[2], b1_speed_pct, cc_seg_plan,
         ph_seg_active?ph_segplan.total_ms:0.0f);
  printf("set target ver:%d, hor:%d, tilt:%d, speed:%.1f\n",
         (int)a[0]->target_position,(int)a[1]->target_position,
         (int)a[2]->target_position,total_speed_factor);
  LED_RS485_Color(LED_YELLOW_COLOR,10);
  return 1;
}
/* Per-tick phase reference update; called before the gate feed so
   gate vplan/dirp eat the current leg direction. */
static void ph_update_ref(uint32_t now){
  if(!ph_active) return;
  float elapsed=(float)(now-b1_seg_start);
  if(ph_seg_active){
    float seg_el=0.0f;
    int k=ph_seg_index(&ph_segplan,elapsed,&seg_el);
    uint8_t seg_changed=(k!=ph_seg_cur)?1:0;
    ph_seg_cur=k;
    for(int i=0;i<3;i++){
      int dir=0; uint8_t fin=0;
      ph_ref[i]=ph_seg_ref_pos(ph_start,ph_wp,ph_n,i,elapsed,
                               &ph_segplan,&dir,&fin,0);
      ph_final_leg[i]=fin;
      ph_seg_speed[i]=ph_segplan.speed_seg[k][i];
      ph_seg_hold_axis[i]=(ph_seg_speed[i]<=0.0f)?1:0;
      /* final hold axis outside tolerance must keep driving:
         terminal cut/done/degraded latches from the moving
         segment must not zero hold duty (chi down T stuck
         err57-64 out0). Cut re-arms inside tolerance. */
      if(ph_seg_hold_axis[i] && fin &&
         fabsf(ph_clamp_wp(i,ph_wp[ph_n-1][i])-gl_gated[i])>
           ((i==0)?100.0f:((i==1)?30.0f:20.0f))){
        b1_cut[i]=0; b1_degraded[i]=0; b1_done[i]=0;
      }
      if(seg_changed){
        /* new segment = new leg: clear terminal latch so a
           cut/degraded axis can drive to its next anchor */
        b1_cut[i]=0; b1_degraded[i]=0; b1_settle_ms[i]=0;
        ph_leg_start_pos[i]=gl_gated[i];
        ph_leg_start_tick[i]=now;
        b1_redrive_budget[i]=GL_REDRIVE_BUDGET;
        ph_boost[i]=0;
        if(i==1) b1_h_stall_rescue=0;
        if(i==2) b1_t_boost=0;
        if(dir!=0 && dir!=ph_dir[i]) ph_dir_change_tick[i]=now;
      }
      if(dir!=0) ph_dir[i]=dir;
      /* Per-segment cruise duty (hold axis: 0, position hold
         branch in b1_axis_duty drives drift correction). */
      if(ph_seg_hold_axis[i]) b1_cruise_duty[i]=0.0f;
      else if(i==0 && ph_seg_speed[i]<100.0f)
        /* plant-inverse creep FF (alpha/duty0 Stage0): up
           6+v/24, down 3+v/20; generic FF overdrives creep. */
        b1_cruise_duty[i]=(ph_dir[i]>=0)?
          (6.0f+ph_seg_speed[i]/24.0f):(3.0f+ph_seg_speed[i]/20.0f);
      else if(i==0) b1_cruise_duty[i]=b1_clamp(
        (8.0f+ph_seg_speed[i]*0.03f)*
        ((ph_dir[i]>=0)?cc_vff_up:cc_vff_down),12.0f,95.0f);
      else if(i==1) b1_cruise_duty[i]=b1_clamp(
        15.0f+ph_seg_speed[i]*0.045f,18.0f,95.0f);
      else b1_cruise_duty[i]=b1_clamp(
        (CC_T_FF_BASE+ph_seg_speed[i]*CC_T_FF_K)*
        (cc_tcut>0.0f?(ph_dir[i]>=0?cc_tff_up:cc_tff_down):1.0f),
        0.0f,95.0f);
    }
    if(seg_changed) printf("SEG k=%d ref=%.0f/%.0f/%.0f spd=%.0f/%.0f/%.0f hold=%d%d%d dir=%d%d%d\n",
      k,ph_ref[0],ph_ref[1],ph_ref[2],ph_seg_speed[0],ph_seg_speed[1],ph_seg_speed[2],
      ph_seg_hold_axis[0],ph_seg_hold_axis[1],ph_seg_hold_axis[2],
      ph_dir[0],ph_dir[1],ph_dir[2]);
    return;
  }
  for(int i=0;i<3;i++){
    float arc=ph_plan.speed[i]*elapsed/1000.0f;
    if(arc>ph_plan.path[i]) arc=ph_plan.path[i];
    int dir=0; uint8_t fin=0;
    ph_ref[i]=ph_ref_pos(ph_start,ph_wp,ph_n,i,arc,&dir,&fin);
    ph_final_leg[i]=fin;
    if(dir!=0 && dir!=ph_dir[i]){
      ph_dir[i]=dir;
      ph_dir_change_tick[i]=now;
      ph_leg_start_pos[i]=gl_gated[i];
      ph_leg_start_tick[i]=now;
      /* New leg, new redrive budget (panel1: budget exhausted at
         phase start left the final leg no stall recovery). */
      b1_redrive_budget[i]=GL_REDRIVE_BUDGET;
      ph_boost[i]=0;
      if(i==1) b1_h_stall_rescue=0;
      if(i==2) b1_t_boost=0;
    }
  }
}
/* Terminal cap/cut eligibility in phase: reference final leg, or
   the actual axis already past the final-leg start anchor moving
   in the final direction with small rem (panel1 down: V ahead of
   reference reached the target before the reference final leg
   and drove to the 0 limit because cap/cut were leg-gated). */
/* Sec.37/40 shared vdownbias gate (eligibility + cut bias sites):
   gate type by cc_v_down_mech; rem window checked by caller for
   eligibility, bias site is rem-independent as in Sec.37. */
static uint8_t cc_v_down_gate_open(void){
  if(cc_v_down_mech>=0.5f)
    return (vertical_actuator.target_position-ph_final_leg_start[0]>=-100.0f)?1:0;
  return (ph_plan.dv<6000.0f)?1:0;
}
static uint8_t ph_terminal_eligible(int i, float dir, float rem_along){
  if(!ph_active) return 1;
  /* Sec.43: segment planner terminal cap/cut/done only in the
     final segment (intermediate hold must not latch done). */
  if(ph_seg_active) return ph_final_leg[i]?1:0;
  /* Sec.37/40: gated V-down eligibility (final-leg reversal / zero
     leg otherwise blocks cap/cut for the whole approach). */
  if(i==0 && dir<0 && cc_v_down_bias>0.0f && cc_v_down_gate_open()
     && rem_along>=-100.0f && rem_along<=2000.0f) return 1;
  if(ph_final_leg[i]) return 1;
  if((int)dir!=ph_final_dir[i]) return 0;
  if((gl_gated[i]-ph_final_leg_start[i])*(float)ph_final_dir[i]<0) return 0;
  return (rem_along>=-100.0f && rem_along<=2000.0f)?1:0;
}
/* Startup-window predicate (spec §2.5, aligned with the a4 window):
   per leg/phase start until first motion >=3 counts or 600 ms timeout,
   whichever comes first, gate fresh. V uses the verbatim a4 condition
   inside b1_axis_duty; this predicate serves T and the PI freeze.
   H axis scaling is closed (spec §6.2): always 0 here. */
static uint8_t cc_startup_window_active(int i){
  if(i==1) return 0;
  uint32_t start_tick=ph_active?ph_leg_start_tick[i]:b1_seg_start;
  float start_pos=ph_active?ph_leg_start_pos[i]:b1_start[i];
  uint32_t el=HAL_GetTick()-start_tick;
  float disp=fabsf(gl_gated[i]-start_pos);
  return (el<=(uint32_t)CC_A4_WINDOW_MS && disp<CC_A4_MOVE_COUNTS && gl_age[i]<=2)?1:0;
}
/* Velocity PI (spec Sec. 2.1/2.2, Refs #4): position-form PI, no D.
   e_v = v_cmd - v_est_along; u = Kp_v*e_v + I_v, computed at the 10 Hz
   tick (dt = gl_dt_ms, ~0.1 s). v_est is the windowed fixed-window
   difference (V: cc_v_vel, H: cc_h_vel). T has no windowed estimate
   yet, so its PI output is held at 0 until the Stage 2 estimator
   lands; the single-tick b1_vel diff is forbidden from entering the
   velocity loop (spec Sec. 2.1). No dead-code PID is revived: this is
   a new function with new per-axis state.
   Freeze rules (output 0, integrator held unless noted):
   - startup window: output 0, integrator untouched; on window exit
     the integrator starts from 0 (prev_window transition), no
     feedforward compensation preloaded;
   - frozen flag from the call site (terminal cut active / stale gate
     gl_age>0 / reversal window / terminal tolerance band / stall):
     output 0, integrator held, output state reset to 0 so a later
     resume slews from 0 instead of a stale value;
   - error reversal (e_v sign opposite the accumulated integral):
     integrator cleared;
   - integral deadband |e_v| < 5 (V/H) / 8 (T) counts/s: integration
     frozen, P term still applies;
   - integral clamp +/-5 duty; authority cap V +/-6, H/T +/-10 duty;
   - output slew +/-1 duty/tick;
   - duty saturation (duty_ff at 95 asking for more, or at 0 asking
     for less) or authority saturation in the error direction: that
     tick's integration is reverted (conditional integration).
   Terminal cap/cut/coast stay downstream of the PI sum (call site),
   only reduce, never add. At Kp_v=Ki_v=0 the output is identically
   0, i.e. the pure-feedforward baseline. */
static float cc_vel_pi_int[3]={0.0f,0.0f,0.0f};
static float cc_vel_pi_prev[3]={0.0f,0.0f,0.0f};
static uint8_t cc_vel_pi_prev_window[3]={0,0,0};
static void cc_vel_pi_reset(void){ for(int k=0;k<3;k++){ cc_vel_pi_int[k]=0.0f; cc_vel_pi_prev[k]=0.0f; cc_vel_pi_prev_window[k]=0; } }
/* Terminal-cut / done-redrive PI park (Stage 1, Refs #4): while
   b1_cut[i] is set, b1_axis_duty returns 0 BEFORE reaching the PI
   call, so cc_vel_pi_output() is never invoked during a cut and
   cc_vel_pi_prev[i] would keep its pre-cut value; the first redrive
   tick would then slew from that stale value. Same for the
   done-axis redrive fall-through. Reset prev_out to 0 (integrator
   HELD, mirroring the frozen branch -- cut freezes the integrator,
   it does not clear it). Called at the top of the cut block and on
   the done-redrive fall-through. */
static void cc_vel_pi_cut_reset(int i){ cc_vel_pi_prev[i]=0.0f; }
static float cc_vel_pi_output(int i, float e_v, float duty_ff, uint8_t frozen){
  if(!cc_vel_pi_en[i]){ cc_vel_pi_prev[i]=0.0f; return 0.0f; } /* disabled axis: output 0, integrator held, prev reset so re-enable slews from 0 */
  if(i==2) return 0.0f; /* T: no windowed velocity estimate yet (Stage 2) */
  if(cc_startup_window_active(i)){ cc_vel_pi_prev_window[i]=1; cc_vel_pi_prev[i]=0.0f; return 0.0f; } /* frozen in window */
  if(cc_vel_pi_prev_window[i]){ cc_vel_pi_int[i]=0.0f; cc_vel_pi_prev_window[i]=0; } /* window exit: integrator starts from 0 */
  if(frozen){ cc_vel_pi_prev[i]=0.0f; return 0.0f; }
  if(e_v*cc_vel_pi_int[i]<0.0f) cc_vel_pi_int[i]=0.0f; /* error reversed: clear integrator */
  /* Effective gains by form (spec Sec.11, per-axis Sec.22): this
     axis's own gains only. Standard form maps
     kp[i]=kpisa[i]/K_axis, ki[i]=kpisa[i]/(K_axis*ti[i]) (Ti=0:
     integral off); parallel form uses kp[i]/ki[i] directly.
     Everything below (conditional integration, clamps, slew) is
     shared, so at corresponding gains the forms are tick-identical
     per axis. All gains 0 (defaults) => output identically 0. */
  float kp_eff=cc_kp_axis[i], ki_eff=cc_ki_axis[i];
  if(cc_vel_pi_form){
    float k_axis=(i==0)?CC_VEL_PI_K_V:CC_VEL_PI_K_H;
    kp_eff=cc_kp_isa_axis[i]/k_axis;
    ki_eff=(cc_ti_axis[i]>0.0f)?cc_kp_isa_axis[i]/(k_axis*cc_ti_axis[i]):0.0f;
  }
  float int_before=cc_vel_pi_int[i];
  float dt_s=gl_dt_ms/1000.0f;
  float dead=(i==2)?8.0f:5.0f;
  if(fabsf(e_v)>=dead){
    cc_vel_pi_int[i]+=ki_eff*e_v*dt_s;
    cc_vel_pi_int[i]=b1_clamp(cc_vel_pi_int[i],-CC_VEL_PI_INT_MAX,CC_VEL_PI_INT_MAX);
  }
  float u=kp_eff*e_v+cc_vel_pi_int[i];
  float auth=(i==0)?6.0f:10.0f;
  uint8_t saturated=((fabsf(u)>auth && u*e_v>0.0f) || (duty_ff>=95.0f && e_v>0.0f) || (duty_ff<=0.0f && e_v<0.0f))?1:0;
  if(saturated){ cc_vel_pi_int[i]=int_before; u=kp_eff*e_v+cc_vel_pi_int[i]; } /* revert this tick's integration */
  u=b1_clamp(u,-auth,auth);
  u=cc_vel_pi_prev[i]+b1_clamp(u-cc_vel_pi_prev[i],-CC_VEL_PI_SLEW,CC_VEL_PI_SLEW);
  cc_vel_pi_prev[i]=u;
  return u;
}
static float b1_axis_duty(int i, float progress){
  Actuator* a[3]={&vertical_actuator,&horizontal_actuator,&tilt_actuator};
  Actuator* x=a[i];
  if(b1_fault[i]) return 0;
  if(b1_degraded[i]) return 0;
  if(b1_done[i]){
    /* Recoverable done (step 4, spec §3.4): a done axis keeps evaluating
       its gated position each tick. Re-drive only on a SIGNED
       undershoot in the planned direction (rem_along > tolerance);
       a genuine overshoot never re-drives and never auto-reverses. */
    float rem0=x->target_position-gl_gated[i];
    int dir0=ph_active?ph_final_dir[i]:((b1_dist[i]>0)?1:((b1_dist[i]<0)?-1:0));
    float rem_along0=(dir0!=0)?rem0*(float)dir0:rem0;
    if(fabsf(rem0)>x->target_tolerance){
      if(rem_along0>x->target_tolerance && b1_redrive_budget[i]>0){
        b1_redrive_budget[i]--;
        b1_done[i]=0; b1_cut[i]=0; b1_still[i]=0; b1_settle_ms[i]=0; if(i==2)b1_t_stall_start=0;
        cc_vel_pi_cut_reset(i); /* PI was not called while done: prev would be stale */
        printf("GLITCH REDRIVE %s tick=%lu rem=%.0f budget=%d done\n", gl_axis_name(i), (unsigned long)HAL_GetTick(), rem0, b1_redrive_budget[i]);
        /* fall through to the drive computation below */
      }else if(rem_along0>x->target_tolerance){
        b1_terminal_warn(i, "retry-exhausted", rem0, "done");
        return 0;
      }else{
        b1_terminal_warn(i, "overshoot", rem0, "done");
        return 0;
      }
    }else{
      return 0;
    }
  }
  float rem=x->target_position-gl_gated[i];
  uint8_t seg_hold=(ph_active && ph_seg_active && ph_seg_hold_axis[i])?1:0;
  float dir=ph_active?(seg_hold?(ph_final_leg[i]?(float)ph_final_dir[i]:((ph_ref[i]>=gl_gated[i])?1.0f:-1.0f)):(float)ph_dir[i]):((b1_dist[i]>=0)?1:-1);
  float rem_along=rem*dir;
  float v_along=((i==0)?cc_v_vel:((i==1)?cc_h_vel:b1_vel[i]))*dir; if(v_along<0)v_along=0;
  /* PI velocity (spec Sec.26): unclamped estimator value. The H cut
     clamp below must not feed the PI error: H cruise ref 773-933
     counts/s vs clamp 600 made e_v permanently +174..+333, the
     integrator saturated and H cruise error worsened 1.50%->7.85%
     (spec Sec.25). V has no clamp, so its PI path is unchanged. */
  float v_pi_along=((i==0)?cc_v_vel:((i==1)?cc_h_vel:b1_vel[i]))*dir; if(v_pi_along<0)v_pi_along=0;
  /* H estimator-spike guard: cruise-speed gated velocity (TF seg
     1582 v1903 at rem174, 100% tier) must not inflate the cut
     threshold into an early stop-short cut. Cut path only. */
  if(i==1 && v_along>CC_H_CUT_VMAX) v_along=CC_H_CUT_VMAX;
  float coast_t=(i==0)?(dir>0?CC_V_UP_COAST_T:CC_V_DOWN_COAST_T):((i==1)?((dir>0)?CC_H_POS_COAST_T:CC_H_NEG_COAST_T):0.15f);
  float bias=(i==0)?(dir>0?CC_V_UP_BIAS:CC_V_DOWN_BIAS*cc_v_scale()):((i==1)?((dir>0)?CC_H_POS_BIAS:CC_H_NEG_BIAS):3);
  /* Sec.37: gated V-down extra cut bias (same gate as eligibility;
     outside the gate and at 0 the formula is tick-equivalent). */
  if(i==0 && dir<0 && cc_v_down_bias>0.0f && ph_active && cc_v_down_gate_open()) bias+=cc_v_down_bias;
  float cut_thresh=v_along*coast_t+bias;
  if(i==1) cut_thresh=cc_h_cut_thresh(dir,v_along,gl_frozen_run[1]);
  /* Sec.36: gated fixed-rem T cut replaces the v-lottery threshold
     only for T inside the long-phase geometry; else formula. */
  if(i==2 && cc_t_cut_rem>0.0f && ph_active && ph_plan.dv>=8000.0f && ph_plan.t_raw_ms>=9000.0f) cut_thresh=cc_t_cut_rem;
  if(!b1_cut[i] && ph_terminal_eligible(i,dir,rem_along) && (i!=2 || v_along<=220) &&
     (seg_hold ? (fabsf(rem)<=x->target_tolerance) : (rem_along<=cut_thresh)) && gl_age[i]<=2){ b1_cut[i]=1; b1_settle_ms[i]=0; b1_settle_ref[i]=gl_gated[i]; printf("GLITCH CUT %s tick=%lu rem_along=%.0f v_along=%.0f age=%d\n", gl_axis_name(i), (unsigned long)HAL_GetTick(), rem_along, v_along, gl_age[i]); }
  /* I5 blind-zone predictive cut (V only, spec 2026-12-08, RED
     849f80d): age>2 means the gated position is frozen; continuing
     to drive on the frozen rem near the target pushed the true
     position through it (TF1592 landing -126). Extrapolate the
     current rem from the last credible position/velocity over the
     measured blind elapsed time and stop driving when the predicted
     rem enters the normal predictive-stop threshold. The frozen-rem
     zone gate keeps cruise bursts (rem in the thousands) driving;
     velocity is clamped against estimator spikes. Extrapolation is
     used only for this stop-drive decision, never written back to
     the gated position or the normal cut. Age is not reset: at
     GL_N_FAULT the gate still faults the whole machine. */
  if(i==0 && !b1_cut[i] && ph_terminal_eligible(i,dir,rem_along) && gl_age[i]>2 && rem_along<=CC_V_BLIND_ZONE){
    float v_blind=v_along; float vmax=CC_V_BLIND_VMAX*cc_v_scale();
    if(v_blind>vmax) v_blind=vmax;
    float blind_s=cc_v_last_good_valid?((float)(HAL_GetTick()-cc_v_last_good_tick)/1000.0f):((float)gl_age[i]*gl_dt_ms/1000.0f);
    float rem_pred=rem_along-v_blind*blind_s;
    if(rem_pred<=v_blind*coast_t+bias || rem_along<=CC_V_BLIND_BACKSTOP_REM){
      b1_cut[i]=1; b1_settle_ms[i]=0; b1_settle_ref[i]=gl_gated[i];
      printf("GLITCH BLIND CUT V tick=%lu rem_along=%.0f rem_pred=%.0f v_along=%.0f age=%d\n", (unsigned long)HAL_GetTick(), rem_along, rem_pred, v_blind, gl_age[i]);
    }
  }
  if(b1_cut[i]){
    cc_vel_pi_cut_reset(i); /* PI is not called while cut: prev would stay stale into redrive */
    /* Settle freeze in the blind zone (V only): output stays 0 but
       settle timing/judgement waits for a fresh gated sample, so a
       burst during coast (I6) or a blind cut is never judged done/
       warn on the frozen position. H/T settle paths unchanged. */
    if(i==0 && gl_age[i]>2) return 0;
    if(fabsf(gl_gated[i]-b1_settle_ref[i])<=2) b1_settle_ms[i]+=gl_dt_ms;
    else { b1_settle_ms[i]=0; b1_settle_ref[i]=gl_gated[i]; }
    if(b1_settle_ms[i]>=500){
      if(fabsf(rem)<=x->target_tolerance){ b1_done[i]=1; printf("GLITCH DONE %s tick=%lu rem=%.0f settled\n", gl_axis_name(i), (unsigned long)HAL_GetTick(), rem); }
      else if(rem_along>x->target_tolerance && b1_redrive_budget[i]>0){ b1_redrive_budget[i]--; b1_cut[i]=0; b1_still[i]=0; b1_settle_ms[i]=0; if(i==2)b1_t_stall_start=0; if(i==1&&dir<0)b1_h_stall_rescue=1; printf("GLITCH REDRIVE %s tick=%lu rem=%.0f budget=%d settle\n", gl_axis_name(i), (unsigned long)HAL_GetTick(), rem, b1_redrive_budget[i]); }
      else if(rem_along<-x->target_tolerance){ b1_terminal_warn(i, "overshoot", rem, "settle"); }
      else { b1_terminal_warn(i, "retry-exhausted", rem, "settle"); }
    }
    return 0;
  }
  float duty;
  if(seg_hold){
    /* Sec.43 position hold: deadband + P + min duty, signed. */
    float err_h=ph_ref[i]-gl_gated[i]; /* gated, not destep estimate: estimate can run to anchor while axis lagging, zeroing hold duty */
    float dead=(i==0)?30.0f:((i==1)?30.0f:10.0f); /* H dead=tolerance */
    float mind_h=(i==0)?10.0f:((i==1)?15.0f:20.0f);
    duty=0.0f;
    if(fabsf(err_h)>dead){
      duty=b1_clamp(err_h*0.15f,-30.0f,30.0f); /* hold P: gain0.8/clamp45 oscillated H +-300 counts period~10s (user observed 2026-12-16 11:45, siu up hold); min duty below still exceeds breakaway */
      if(duty>0.0f && duty<mind_h)duty=mind_h;
      if(duty<0.0f && duty>-mind_h)duty=-mind_h;
    }
    /* magnitude+dir convention (T clamp zeroes negative duty) */
    dir=(err_h>=0.0f)?1.0f:-1.0f; duty=fabsf(duty);
  }
  else if(i==0){ float ramp=(float)(HAL_GetTick()-b1_seg_start)/((b1_dist[0]>=0)?300:600); if(ramp>1)ramp=1; float ref=ph_active?ph_ref[0]:b1_start[0]+progress*b1_dist[0]; float err=ref-cc_destep_pos(i); if(ph_active) err*=(ph_seg_active?(float)ph_dir[0]:((b1_dist[0]>=0)?1.0f:-1.0f)); duty=b1_v_ramp0+(b1_cruise_duty[0]-b1_v_ramp0)*ramp+b1_clamp(err*0.006f,-6,6); if(duty<0)duty=0;
    if(ph_active && ph_seg_active && ph_seg_speed[0]<100.0f && err<-50.0f) duty=0.0f; /* ahead of creep ref: wait */
    /* a4 start boost (spec 2026-12-09, user-approved 10:24; RED
       tools/replay_a4.py): static-start V delay reached 401 ms
       (up wp2, cruise duty 12) / 500 ms (down wp4, duty -24
       still unmoved) vs the <=300 ms gate, because the ramp +
       low cruise dwell below the in-situ breakaway band
       (V+ ~12, V- ~24-30). Bounded duty floor, V only: while
       segment elapsed <= CC_A4_WINDOW_MS, gated displacement
       along plan < CC_A4_MOVE_COUNTS and gate fresh
       (gl_age[0]<=2, never boost blind), duty is floored at
       the direction-specific CC_A4_POS_DUTY/CC_A4_NEG_DUTY.
       Exit is immediate on first motion or window expiry,
       back to the unchanged ramp/cruise (ramp is timed from
       segment start, so no duty step back to the ramp foot).
       Terminal cap + duty slew below still apply after the
       boost, so short segments stay cap-limited. H/T paths,
       V cruise/ramp/P, cap/cut/coast and gate untouched.
       Calibration variants override CC_A4_* at compile time;
       restore = rebuild with defaults. */
    { uint32_t el=HAL_GetTick()-b1_seg_start;
      float disp_along=(gl_gated[0]-b1_start[0])*dir;
      /* Sec.59 vdec: same a4 floor re-armed at segment start when
         V was hold/creep in the previous segment (leg elapsed/disp
         from ph_leg_start_*), so onset mech time no longer waits
         on stall boost. vdec=0: predicate identically 0. */
      uint8_t vdec_boost=(ph_active && ph_seg_active &&
        cc_vdec_boost_active(ph_seg_speed[0],
          HAL_GetTick()-ph_leg_start_tick[0],
          (gl_gated[0]-ph_leg_start_pos[0])*dir,gl_age[0]))?1:0;
      if(((el<=(uint32_t)CC_A4_WINDOW_MS && disp_along<CC_A4_MOVE_COUNTS && gl_age[0]<=2) || vdec_boost) &&
         !(ph_active && ph_seg_active && ph_seg_speed[0]<100.0f)){
        /* voltage_scale (spec §2.5): window duty_ff x scale, a4 floor
           x the same scale. Default 1.0 leaves this block identical
           to the pre-scale behaviour. */
        float s=cc_voltage_scale;
        duty*=s;
        float floor_duty=((dir>0)?CC_A4_POS_DUTY:CC_A4_NEG_DUTY)*s;
        if(duty<floor_duty)duty=floor_duty;
      } }
    /* Sec.59 vdec creep floor: err is along-dir in segplan branch;
       floor only while behind ref, err<-50 wait above unchanged. */
    if(ph_active && ph_seg_active)
      duty=cc_vdec_creep_floor(duty,ph_seg_speed[0],err); }
  else if(ph_active){ float err_along=(ph_ref[i]-cc_destep_pos(i))*dir; duty=b1_cruise_duty[i]+b1_clamp(err_along*0.05f,-10,10);
    if(ph_active && ph_seg_active && ph_seg_speed[i]<200.0f && err_along<-((i==1)?30.0f:20.0f)) duty=0.0f;
    if(i==2){
      if(err_along<(cc_tcut>0.0f?-8.0f:-5.0f)) duty=0; /* panelE TF1654: T pressed into 379 hard end at duty 26 while ref flat at 369, then -80 could not reverse; wait earlier */
      else if(duty>0 && !seg_hold && fabsf(gl_gated[i]-ph_leg_start_pos[i])<20.0f && HAL_GetTick()-ph_leg_start_tick[i]<2000 && duty<CC_PH_T_LEG_FLOOR) duty=CC_PH_T_LEG_FLOOR;
    } }
  else { float ref=b1_start[i]+progress*b1_dist[i]; float err=ref-cc_destep_pos(i); duty=b1_cruise_duty[i]+b1_clamp(err*0.05f,-10,10); }
  if(ph_active && i<2 && !seg_hold){
    if(fabsf(gl_gated[i]-b1_last_pos[i])>2.0f) ph_boost[i]=0;
    duty+=ph_boost[i];
  }
  /* Velocity-PI error (spec Sec. 2.1): e_v = v_cmd - v_est_along.
     v_cmd is the planned speed (phase: ph_plan.speed, seg:
     |dist|/T_seg -- the same vplan the gate feed uses); v_est is
     v_pi_along, the unclamped windowed velocity along the plan
     (V: cc_v_vel, H: cc_h_vel; T falls back to b1_vel here but its PI output is
     held at 0 until the Stage 2 windowed estimator lands). Frozen
     while terminal cut is active, the gate is stale, a reversal
     window is open, the axis is inside its terminal tolerance band,
     or a stall/redrive is pending; the startup window is handled
     inside cc_vel_pi_output. The terminal cap / slew / min-duty /
     95 clamps below stay downstream of the PI sum: only reduce. */
  float v_cmd=ph_active?(ph_seg_active?ph_seg_speed[i]:ph_plan.speed[i]):fabsf(b1_dist[i])/((float)b1_seg_T/1000.0f);
  float e_v=v_cmd-v_pi_along;
  uint8_t pi_frozen=(b1_cut[i] || gl_age[i]>0 || seg_hold || (ph_active && ph_seg_active && ph_seg_speed[i]<100.0f) || (ph_active && HAL_GetTick()-ph_dir_change_tick[i]<(uint32_t)CC_PH_REVERSAL_MS) || fabsf(rem)<=x->target_tolerance || b1_still[i]>=3)?1:0;
  duty+=cc_vel_pi_output(i,e_v,duty,pi_frozen);
  if(i==0 && !seg_hold && ph_terminal_eligible(i,dir,rem_along)){
    float zone; float cap=cc_v_cap(dir,rem_along,&zone);
    if(rem_along<zone){
      if(duty>cap)duty=cap;
      if(b1_v_duty_prev*dir>0){
        float prev=fabsf(b1_v_duty_prev); float slew=cc_v_slew();
        if(duty>prev+slew)duty=prev+slew;
        if(duty<prev-slew)duty=prev-slew;
      }
    }
  }else if(i==1 && !seg_hold && ph_terminal_eligible(i,dir,rem_along)){ float zone; float cap=cc_h_cap(dir,rem_along,&zone); if(rem_along<zone && duty>cap)duty=cap; duty=cc_h_floor_apply(duty,dir,rem_along,x->target_tolerance,b1_h_stall_rescue,cc_h_floor); }
  else if(i==2){ if(!seg_hold && ph_terminal_eligible(i,dir,rem_along)){ float zone; float cap=b1_t_cap(dir,rem_along,&zone); if(rem_along<zone && duty>cap)duty=cap; } if(duty>0 && cc_t_boost_allowed(ph_terminal_eligible(i,dir,rem_along))) duty+=b1_t_boost; }
  if(ph_active && i==2){ if(duty<0)duty=0; }
  else { float mind=(i==0)?10:((i==1)?15:20);
    /* Sec.43 low segment speed: continuous creep duty below
       min (burst-to-anchor + wait would fake V pauses). */
    if(duty>0&&duty<mind&&!(ph_active&&ph_seg_active&&ph_seg_speed[i]<100.0f))duty=mind; }
  /* voltage_scale, T axis only (spec §2.5; H stays closed): inside the
     startup window duty_ff x scale; window exit returns scale to 1.0. */
  if(i==2 && cc_startup_window_active(2)) duty*=cc_voltage_scale;
  if(duty>95)duty=95;
  if(i==2){
    /* T stall: window net progress toward target. Slow legitimate
       motion (~1 count/tick) accumulates >CC_T_STALL_MIN_PROGRESS
       over the window and never consumes redrive budget; a true
       stall degrades after budget+1 bounded windows. */
    if(seg_hold) b1_t_stall_start=0;
    else if(ph_active && HAL_GetTick()-ph_dir_change_tick[i]<(uint32_t)CC_PH_REVERSAL_MS) b1_t_stall_start=0;
    else if(duty!=0.0f && gl_accepted[i]){
      uint32_t now=HAL_GetTick(); int sdir=(dir>0)?1:-1;
      if(b1_t_stall_start==0 || b1_t_stall_dir!=sdir){
        b1_t_stall_start=now; b1_t_stall_dir=sdir; b1_t_stall_ref=gl_gated[i];
      }else if(now-b1_t_stall_start>=(uint32_t)CC_T_STALL_WIN_MS){
        float progress=(gl_gated[i]-b1_t_stall_ref)*(float)sdir;
        b1_t_stall_start=now; b1_t_stall_ref=gl_gated[i];
        if(progress>CC_T_STALL_MIN_PROGRESS) b1_t_boost=0;
        if(progress<=CC_T_STALL_MIN_PROGRESS){
          uint8_t act=cc_t_stall_action(ph_terminal_eligible(i,dir,rem_along), (fabsf(rem)<=x->target_tolerance)?1:0);
          if(act==CC_T_STALL_DONE){ b1_done[i]=1; printf("GLITCH DONE %s tick=%lu rem=%.0f still\n", gl_axis_name(i), (unsigned long)HAL_GetTick(), rem); }
          else if(act==CC_T_STALL_HOLD){ /* spec Sec.21: non-terminal stall keeps driving; window already rolled above, budget/boost untouched */ printf("GLITCH HOLD %s tick=%lu rem=%.0f stall-nonterm\n", gl_axis_name(i), (unsigned long)HAL_GetTick(), rem); }
          else if(b1_redrive_budget[i]>0){ b1_redrive_budget[i]--; b1_cut[i]=0; b1_still[i]=0; b1_settle_ms[i]=0; b1_t_stall_start=0; b1_t_boost+=20.0f; printf("GLITCH REDRIVE %s tick=%lu rem=%.0f budget=%d stall\n", gl_axis_name(i), (unsigned long)HAL_GetTick(), rem, b1_redrive_budget[i]); }
          else { b1_terminal_warn(i, "retry-exhausted", rem, "stall"); return 0; }
        }
      }
    }else b1_t_stall_start=0;
  }else if(ph_active && i==1 && HAL_GetTick()-ph_dir_change_tick[i]<(uint32_t)CC_PH_REVERSAL_MS){ b1_still[i]=0; }
  else if(duty!=0.0f && gl_accepted[i] && !seg_hold &&
          !(ph_active && ph_seg_active && ph_seg_speed[i]<60.0f)){
    if(fabsf(gl_gated[i]-b1_last_pos[i])<=2) b1_still[i]++; else b1_still[i]=0;
    /* Sec.43: encoder staircase at segment speed >900 counts/s
       holds gated pos 2-3 ticks between polls; still window
       lengthens so staircase is not misread as stall. */
    if(b1_still[i]>=((ph_active&&ph_seg_active&&ph_seg_speed[i]>900.0f)?6:3)){
      if(fabsf(rem)<=x->target_tolerance){ b1_done[i]=1; printf("GLITCH DONE %s tick=%lu rem=%.0f still\n", gl_axis_name(i), (unsigned long)HAL_GetTick(), rem); }
      else if(b1_redrive_budget[i]>0){ b1_redrive_budget[i]--; b1_cut[i]=0; b1_still[i]=0; b1_settle_ms[i]=0; if(ph_active && ph_boost[i]<30) ph_boost[i]+=10; if(i==1&&dir<0)b1_h_stall_rescue=1; printf("GLITCH REDRIVE %s tick=%lu rem=%.0f budget=%d stall\n", gl_axis_name(i), (unsigned long)HAL_GetTick(), rem, b1_redrive_budget[i]); }
      else { b1_terminal_warn(i, "retry-exhausted", rem, "stall"); return 0; }
    }
  }
  if(i==0) b1_v_duty_prev=duty*dir;
  { float signed_duty=duty*dir;
    if(ph_active && i>0){
      float cruise_slew=b1_cruise_duty[i];
      if(seg_hold && cruise_slew<25.0f)cruise_slew=25.0f;
      float max_delta=2.0f*cruise_slew*(gl_dt_ms/CC_PH_REVERSAL_MS);
      if(signed_duty>ph_prev_signed[i]+max_delta) signed_duty=ph_prev_signed[i]+max_delta;
      if(signed_duty<ph_prev_signed[i]-max_delta) signed_duty=ph_prev_signed[i]-max_delta;
      if(i==2 && cc_t_slew>0.0f && signed_duty*dir<ph_prev_signed[i]*dir-cc_t_slew) signed_duty=ph_prev_signed[i]-dir*cc_t_slew;
      ph_prev_signed[i]=signed_duty;
    }
    return cc_outlp_apply(i,signed_duty); }
}
void ActuatorSystem_SetTarget(uint16_t vertical, uint16_t horizontal, uint16_t tilt)
{
    /* Sec.51: MOVING only after a successfully built new plan;
       refusal revokes any old plan/state and keeps outputs 0. */
    if(!sg_can_plan()){ printf("REFUSED: stop contract\n"); return; }
    vertical_actuator.target_position = (float)vertical;
    horizontal_actuator.target_position = (float)horizontal;
    tilt_actuator.target_position = (float)tilt;

    InitActuator(&vertical_actuator);
    InitActuator(&horizontal_actuator);
    InitActuator(&tilt_actuator);

    CalculateSyncFactor();
    /* The init variant opens the repeat home segment (plus single
       moves and seg: diagnostics); its SCORE is suppressed, see
       sc_suppress_next. Repeat up/down segments use withoutInit. */
    sc_suppress_next=1;
    if(!b1_plan()){ sc_suppress_next=0; sg_plan_refused(); sg_revoke_plan(); sg_zero_all();
        current_state = (sg_state==SG_PAUSED) ? SYSTEM_PAUSE : SYSTEM_STOPPED; return; }
    sg_plan_started();
    current_state = SYSTEM_MOVING;
    vertical_actuator.state = SYSTEM_MOVING;
    horizontal_actuator.state = SYSTEM_MOVING;
    tilt_actuator.state = SYSTEM_MOVING;
    if((Lifter_Error_Debug!=0) || (Actuator_debug!=0))
    {
    	printf("set target ver:%d, hor:%d, tilt:%d, speed:%.1f\n", vertical, horizontal, tilt, total_speed_factor);
    }
	LED_RS485_Color(LED_YELLOW_COLOR,10);
}

void ActuatorSystem_SetTarget_withoutInit(uint16_t vertical, uint16_t horizontal, uint16_t tilt)
{
    if(!sg_can_plan()){ printf("REFUSED: stop contract\n"); return; }
    vertical_actuator.target_position = (float)vertical;
    horizontal_actuator.target_position = (float)horizontal;
    tilt_actuator.target_position = (float)tilt;

    InitActuator_Nonstop(&vertical_actuator);
    InitActuator_Nonstop(&horizontal_actuator);
    InitActuator_Nonstop(&tilt_actuator);

    CalculateSyncFactor();
    if(!b1_plan()){ sg_plan_refused(); sg_revoke_plan(); sg_zero_all();
        current_state = (sg_state==SG_PAUSED) ? SYSTEM_PAUSE : SYSTEM_STOPPED; return; }
    sg_plan_started();
    current_state = SYSTEM_MOVING;
    vertical_actuator.state = SYSTEM_MOVING;
    horizontal_actuator.state = SYSTEM_MOVING;
    tilt_actuator.state = SYSTEM_MOVING;

    if((Lifter_Error_Debug!=0) || (Actuator_debug!=0))
    {
    	printf("set target ver:%d, hor:%d, tilt:%d, speed:%.1f\n", vertical, horizontal, tilt, total_speed_factor);
    }
	LED_RS485_Color(LED_YELLOW_COLOR,10);
}

void ActuatorSystem_ToggleTarget(uint16_t vertical, uint16_t horizontal, uint16_t tilt)
{
	if (current_state != SYSTEM_MOVING)
		ActuatorSystem_SetTarget(vertical, horizontal, tilt);
	else
		ActuatorSystem_Stop();
}


// 计算同步速度因子
void CalculateSyncFactor(void)
{
float v_distance=0, h_distance=0, t_distance=0;
	if(vertical_actuator.state == SYSTEM_MOVING)
		v_distance = fabsf(vertical_actuator.target_position - vertical_actuator.current_position);
    if(horizontal_actuator.state == SYSTEM_MOVING)
    	h_distance = fabsf(horizontal_actuator.target_position - horizontal_actuator.current_position);
    if(tilt_actuator.state == SYSTEM_MOVING)
    	t_distance = fabsf(tilt_actuator.target_position - tilt_actuator.current_position);


    // 计算每个轴到达目标位置所需的时间
    float v_time = v_distance / vertical_actuator.max_speed;
    float h_time = h_distance / horizontal_actuator.max_speed;
    float t_time = t_distance / tilt_actuator.max_speed;

    // 找出最长运动时间
    float max_time = fmaxf(fmaxf(v_time, h_time), t_time);

    // 计算同步因子
    if (max_time > 0) {
        // 为每个轴计算单独的同步因子
        vertical_actuator.sync_factor = v_time / max_time;
        horizontal_actuator.sync_factor = h_time / max_time;
        tilt_actuator.sync_factor = t_time / max_time;
    }
}

// 检查是否到达目标位置
/* Segment close on the GATED position (step 2, spec §3.2): all three
   axes done, normally within gated tolerance and with the same
   freshness rule (age<=2) as the cut. A degraded axis (terminal
   overshoot / retry-exhausted warning, user decision 2026-12-08) is
   done out of tolerance and must not block segment close. The old
   per-axis pause-on-raw blocks could pause an axis on a glitch reading
   past its target, and the all-outputs-0 clause fired while an axis
   was merely cut (or faulted, or retrying); both are removed -- this
   function is now a pure check with no side effects (FinishMotion
   zeroes the outputs). */
static bool IsTargetReached(void) {
    if(current_state != SYSTEM_MOVING) return 0;
    if(gl_fault_latched) return 0;
    if(!b1_plan_ok) return 0;
    Actuator* a[3]={&vertical_actuator,&horizontal_actuator,&tilt_actuator};
    for(int i=0;i<3;i++){
        if(!b1_done[i]) return 0;
        if(!b1_degraded[i] && fabsf(gl_gated[i]-a[i]->target_position) > a[i]->target_tolerance) return 0;
        if(gl_age[i]>2) return 0;
    }
    return 1;
}

static void InitActuator(Actuator* actuator) {
    // 读取当前位置
    actuator->current_position = ReadPositionSensor(actuator);
    actuator->last_position = actuator->current_position;
    actuator->position_error = actuator->target_position - actuator->current_position;
    if(actuator->position_error>=0)
    	actuator->current_direction = 1;
    else
    	actuator->current_direction = 0;

    // 位置环PID参数(位置式)
    actuator->position_pid.integral = 0;
    actuator->position_pid.prev_error = 0;

    // 速度环PID参数(增量式)
    actuator->speed_pid.last_error = 0;
    actuator->speed_pid.prev_error = 0;
    actuator->speed_pid.last_output = 0;

    actuator->last_update_time = HAL_GetTick();
    actuator->prev_output = 0;

}

static void InitActuator_Nonstop(Actuator* actuator) {
    // 读取当前位置
    actuator->current_position = ReadPositionSensor(actuator);
    actuator->last_position = actuator->current_position;
    actuator->position_error = actuator->target_position - actuator->current_position;
    if(actuator->position_error>=0)
    	actuator->current_direction = 1;
    else
    	actuator->current_direction = 0;
    // 位置环PID参数(位置式)
    actuator->position_pid.integral = 0;
    actuator->position_pid.prev_error = 0;

    // 速度环PID参数(增量式)
    actuator->speed_pid.last_error = 0;
    actuator->speed_pid.prev_error = 0;
    actuator->speed_pid.last_output = 0;

    actuator->last_update_time = HAL_GetTick();
//    actuator->prev_output = 0;

}

// 更新单个执行器
static void UpdateActuator(Actuator* actuator, float speed_factor) {
float control_output, delta_ouput,desired_speed;
    uint32_t current_time = HAL_GetTick();
    float dt = (current_time - actuator->last_update_time) / 1000.0f;

    // 更新当前位置和速度
    actuator->current_position = ReadPositionSensor(actuator);
    actuator->last_speed = actuator->current_speed;
    actuator->current_speed = (actuator->current_position - actuator->last_position) / dt;

    // 1. 位置环 - 使用位置式PID
    actuator->position_error = actuator->target_position - actuator->current_position;
//    desired_speed = PositionPID(&actuator->position_pid, actuator->position_error, dt);
    if(fabsf(actuator->position_error) < (actuator->look_ahead_distance*0.7))
    	desired_speed = (actuator->position_error / actuator->look_ahead_distance) * actuator->speed_pid.kp * 100;
    else
    	desired_speed = actuator->position_error;

    // 更新历史数据
    actuator->last_position = actuator->current_position;
    actuator->last_update_time = current_time;

    desired_speed = fminf(fmaxf(desired_speed, -100), 100);	//maximum 100% duty cycle
    // 应用同步因子
    control_output = desired_speed * actuator->sync_factor * speed_factor;

    // soft start
    if((actuator->soft_start_counter > 0)&&(fabsf(control_output)>1))
    {
    	actuator->soft_start_counter--;
	    delta_ouput = fabsf(control_output - actuator->prev_output);
	    if((control_output>0)&&(delta_ouput>actuator->max_acceleration))
	    {
	    	control_output = actuator->prev_output + actuator->max_acceleration;
//	    	printf("%d acc limit, prev:%.1f, delta:%.1f, out:%.1f\n", actuator->id, actuator->prev_output, delta_ouput, control_output);
	    }
	    if((control_output<0)&&(delta_ouput>actuator->max_acceleration))
	    {
	    	control_output = actuator->prev_output - actuator->max_acceleration;
//	    	printf("%d dec limit, prev:%.1f, delta:%.1f, out:%.1f\n", actuator->id, actuator->prev_output, delta_ouput, control_output);
	    }

    }

    // 设置执行器输出
//    if(actuator->id == 3)
//    	printf("UpdateActuator%d, pos=%.1f, error=%.1f, sync=%.2f, out=%.1f\n", actuator->id, actuator->current_position, actuator->position_error, actuator->sync_factor, control_output);
    Actuator_Set_Output(actuator->id, (int8_t)control_output);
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
			if(Actuator_debug!=0)
				printf("Actuator%d acceleration limit, pre_out=%.1f\n",actuator->id, actuator->prev_output);
		}
		if((actuator->prev_output-output)>MAX_VERTICAL_DEC)
		{
			output = actuator->prev_output - MAX_VERTICAL_DEC;
			if(Actuator_debug!=0)
				printf("Actuator%d deceleration limit, pre_out=%.1f\n",actuator->id, actuator->prev_output);
		}
	}
	//	if(abs(output)<=5)	//minimum speed limit
//		output = 0;
    actuator->prev_output = output;
    Motor_Set_Output(actuator->id, (int8_t)output);
}

void Actuator_Set_Output(uint8_t motor, int8_t output)
{
    if(!sg_output_allowed(SG_SRC_PLAN, output)) output=0;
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
    /* Panel manual + debug direct writes share this gated entry
       (Sec.51), LATCH included. Zero always passes. */
    if(!sg_output_allowed(SG_SRC_MANUAL, output)){
        printf("manual output refused: stop contract\n");
        output=0;
    }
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
		case LATCH_MOTOR:
			Motor_Set_Output(LATCH_MOTOR, output);
			break;
		default:
			break;
	}
}

void Show_Actuator_Speed(void)
{
    uint32_t current_time = HAL_GetTick();
    float dt = (current_time - vertical_actuator.last_update_time) / 1000.0f;
    vertical_actuator.last_update_time = current_time;

    // 更新当前位置和速度
    vertical_actuator.current_position = ReadPositionSensor(&vertical_actuator);
    vertical_actuator.current_speed = (vertical_actuator.current_position - vertical_actuator.last_position) / dt;
    vertical_actuator.last_position = vertical_actuator.current_position;

    horizontal_actuator.current_position = ReadPositionSensor(&horizontal_actuator);
    horizontal_actuator.current_speed = (horizontal_actuator.current_position - horizontal_actuator.last_position) / dt;
    horizontal_actuator.last_position = horizontal_actuator.current_position;

    tilt_actuator.current_position = ReadPositionSensor(&tilt_actuator);
    tilt_actuator.current_speed = (tilt_actuator.current_position - tilt_actuator.last_position) / dt;
    tilt_actuator.last_position = tilt_actuator.current_position;

    printf("Speed ver=%.1f, hor=%.1f, tilt=%.1f\n", vertical_actuator.current_speed, horizontal_actuator.current_speed, tilt_actuator.current_speed);
}

// 系统主更新函数
void ActuatorSystem_Update(void) {
float progress;
    /* E-stop level poll (Sec.51): held revokes plan + zeroes four
       outputs; release only reaches STOPPED, never auto-resumes. */
    Actuator_Estop_Set((GPIO_Get_Sensor() & ESTOP_KEY)!=0);
    {
        Actuator* aa[3]={&vertical_actuator,&horizontal_actuator,&tilt_actuator};
        uint32_t el=HAL_GetTick()-b1_seg_start; progress=(float)el/(float)b1_seg_T; if(progress>1)progress=1;
        for(int i=0;i<3;i++){ float prev=aa[i]->current_position; aa[i]->current_position=ReadPositionSensor(aa[i]);
          float dv=aa[i]->current_position-prev; if(fabsf(dv)<600) b1_vel[i]=dv*10; aa[i]->position_error=aa[i]->target_position-aa[i]->current_position; }        ph_update_ref(HAL_GetTick());
        { uint32_t now=HAL_GetTick(); float dt_s=(float)(now-gl_last_update_tick)/1000.0f; if(dt_s<0.01f)dt_s=0.01f; if(dt_s>0.5f)dt_s=0.5f; gl_last_update_tick=now;
          gl_dt_ms=dt_s*1000.0f;
          if(Encoder_Ready()){
            /* Gate feed: only on live encoder data. While !Encoder_Ready()
               the raw positions are pre-sync 0s; feeding them would let
               INIT anchor last_good=0 and fault the first real reading. */
            gl_sync_seen=1; gl_nosync_ticks=0;
            for(int i=0;i<3;i++){ float vplan=ph_active?ph_plan.speed[i]:fabsf(b1_dist[i])/((float)b1_seg_T/1000.0f); int dirp=ph_active?ph_dir[i]:((b1_dist[i]>0)?1:((b1_dist[i]<0)?-1:0)); gl_update(i,aa[i]->current_position,now,dt_s,vplan,dirp,gl_prev_duty[i],vplan*dt_s); }
            cc_v_est_update(now); cc_h_est_update(now); cc_destep_update(now);
          }else if(!gl_sync_seen){
            /* Boot-sync timeout: never silent forever. */
            if(gl_nosync_ticks<GL_NOSYNC_TICKS) gl_nosync_ticks++;
            if(gl_nosync_ticks>=GL_NOSYNC_TICKS){
              for(int i=0;i<3;i++) if(encoder.Raw_Value[i]==0){ gl_enter_fault(i, "NO_SYNC", aa[i]->target_position-gl_gated[i]); break; }
            }
          } }

        for(int i=0;i<3;i++){ if(gl_gate_fault[i] && !b1_fault[i]) gl_enter_fault(i, "N_FAULT", aa[i]->target_position-gl_gated[i]); }
        /* Duty writes only under a live authorized plan (Sec.51);
           otherwise Update senses but writes no duty at all, so a
           stopped/paused/faulted machine cannot be re-energized by
           a later tick, timer, or CUT/redrive/hold residue. */
        if(sg_state==SG_RUNNING && b1_plan_ok){
          for(int i=0;i<3;i++){ float d=b1_axis_duty(i,progress); gl_prev_duty[i]=d; SetActuatorSpeed(aa[i],d); if(b1_done[i]) aa[i]->state=SYSTEM_PAUSE; else if(!b1_fault[i]) aa[i]->state=SYSTEM_MOVING; }
        }else{
          for(int i=0;i<3;i++) gl_prev_duty[i]=0;
        }
        for(int i=0;i<3;i++) b1_last_pos[i]=gl_gated[i];
        fr_snapshot_tick(); /* Sec.53 observation only */
        if(Actuator_debug!=0) printf("BM,%lu,%d,%d,%.1f,%.1f,%d,%d,%.1f,%.1f,%d,%d,%.1f,%.1f\n", (unsigned long)HAL_GetTick(), (int)vertical_actuator.current_position, (int)vertical_actuator.target_position, vertical_actuator.prev_output, vertical_actuator.position_error, (int)horizontal_actuator.current_position, (int)horizontal_actuator.target_position, horizontal_actuator.prev_output, horizontal_actuator.position_error, (int)tilt_actuator.current_position, (int)tilt_actuator.target_position, tilt_actuator.prev_output, tilt_actuator.position_error); sc_update(); if(Actuator_debug!=0 && fr_enabled) fr_print_fr();
    }
    // 检查是否到达目标位置
    if (IsTargetReached()) {
        FinishMotion();
    }
}

SystemState ActuatorSystem_GetState(void) {
    return current_state;
}

// 运动完成处理
static void FinishMotion(void) {
    sg_revoke_plan();
    sg_finish();
    gl_snapshot_seg_end();
//    // 平滑停止所有执行器
//    SmoothStop(&vertical_actuator);
//    SmoothStop(&horizontal_actuator);
//    SmoothStop(&tilt_actuator);
    SetActuatorSpeed(&vertical_actuator, 0);
    SetActuatorSpeed(&horizontal_actuator, 0);
    SetActuatorSpeed(&tilt_actuator, 0);
    current_state = SYSTEM_FINISH;	//SYSTEM_IDLE;
    if((Lifter_Error_Debug!=0) || (Actuator_debug!=0))
    	printf("FinishMotion "); sc_finish();
    Encoder_Show_Value();
	if((GPIO_Get_Sensor() & ESTOP_KEY)==0)
		LED_RS485_Color(LED_GREEN_COLOR,10);
    // 清除所有PID控制器的积分项
//    ResetPIDControllers();
}


static void HandleSystemError(void) {
    // 紧急停止所有执行器
    SetActuatorSpeed(&vertical_actuator, 0);
    SetActuatorSpeed(&horizontal_actuator, 0);
    SetActuatorSpeed(&tilt_actuator, 0);
    Motor_Set_Output(LATCH_MOTOR, 0);

    current_state = SYSTEM_ERROR;
	LED_RS485_Color(LED_RED_COLOR,10);
}

void Set_vkp(float value)
{
    vertical_actuator.speed_pid.kp = value;
}
void Set_vki(float value)
{
    vertical_actuator.speed_pid.ki = value;
}
void Set_vkd(float value)
{
    vertical_actuator.speed_pid.kd = value;
}

void Show_PID(void)
{
//	printf("Vkp=%.3f, Vki=%.3f, Vkd=%.3f\n",vertical_actuator.position_pid.kp, vertical_actuator.position_pid.ki, vertical_actuator.position_pid.kd);
	printf("Vkp=%.3f, Vki=%.3f, Vkd=%.3f\n",vertical_actuator.speed_pid.kp, vertical_actuator.speed_pid.ki, vertical_actuator.speed_pid.kd);
	printf("voltage_scale=%.3f\n", Actuator_Get_Voltage_Scale());
	printf("vff_up=%.3f vff_down=%.3f\n", Actuator_Get_Vff_Up(), Actuator_Get_Vff_Down());
	printf("tslew=%.1f\n", Actuator_Get_Tslew());
	printf("destep=%.3f\n", Actuator_Get_Destep());
	printf("outlp=%.3f\n", Actuator_Get_Outlp());
	printf("tcut=%.0f tff_up=%.3f tff_down=%.3f\n", Actuator_Get_Tcut(), Actuator_Get_Tff_Up(), Actuator_Get_Tff_Down());
	printf("kp_v=%.4f ki_v=%.4f kp_h=%.4f ki_h=%.4f kp_t=%.4f ki_t=%.4f\n", Actuator_Get_Kp_Axis(AXIS_V), Actuator_Get_Ki_Axis(AXIS_V), Actuator_Get_Kp_Axis(AXIS_H), Actuator_Get_Ki_Axis(AXIS_H), Actuator_Get_Kp_Axis(AXIS_T), Actuator_Get_Ki_Axis(AXIS_T));
	printf("lead_trim_h=%.0f lead_trim_t=%.0f h_advance=%.0f t_done_gate=%.0f tgtrim=%.0f hgtrim=%.0f tcutrem=%.0f vdownbias=%.0f vdownmech=%.0f hdelay=%.0f hdelaycont=%.0f hdelaydn=%.2f tdelay=%.0f trimscale=%.0f segplan=%.0f happ=%.0f hfloor=%.0f vdec=%.0f\n", Actuator_Get_Lead_Trim_H(), Actuator_Get_Lead_Trim_T(), Actuator_Get_H_Advance(), Actuator_Get_T_Done_Gate(), Actuator_Get_T_Gated_Trim(), Actuator_Get_H_Gated_Trim(), Actuator_Get_T_Cut_Rem(), Actuator_Get_V_Down_Bias(), Actuator_Get_V_Down_Mech(), Actuator_Get_H_Delay(), Actuator_Get_H_Delay_Cont(), Actuator_Get_H_Delay_Dn(), Actuator_Get_T_Delay(), Actuator_Get_Trim_Scale(), Actuator_Get_Seg_Plan(), Actuator_Get_H_App(), Actuator_Get_H_Floor(), Actuator_Get_V_Dec());
}
