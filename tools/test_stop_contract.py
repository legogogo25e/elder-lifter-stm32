#!/usr/bin/env python3
"""Stop contract authorization gate (spec Sec.51, Refs #4).

User 2026-12-16 21:42 HKT strict two cells: LATCH in four-output cut
(auto-lock cannot self-energize after STOP/FAULT); FAULT acknowledge is
a separate event from next RUN (ack only unlocks, never starts).
Invariant: from STOP/Pause/FAULT/E-stop effective until next approved
successfully-planned motion, no nonzero write to V/H/T/LATCH from any
source (plan/panel-manual/debug-direct/auto-lock/timer/late/queued/
repeat/CUT-redrive-hold residue). Pure gate block extracted verbatim
from Actuator_Control.c, host-compiled, every motor write captured in
order; wiring asserted across task->actuator->output layer sources.
"""
import pathlib, subprocess, tempfile, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
MOTOR = (ROOT / "Core/Src/Motor.c").read_text(encoding="utf-8")
PANEL = (ROOT / "Core/Src/Panel_Serial.c").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")
TASK = (ROOT / "Core/Src/Lifter_Task.c").read_text(encoding="utf-8")
MAIN = (ROOT / "Core/Src/Lifter_Main.c").read_text(encoding="utf-8")

HARNESS = r'''
#include <stdio.h>
#include <stdint.h>
/* captured motor writes: source motor value-after-gate */
static void wr(uint8_t src, int motor, int out){
  int v = sg_output_allowed(src, (int8_t)out) ? out : 0;
  printf("W %d %d %d\n", src, motor, v);
}
static void all_sources(void){
  wr(SG_SRC_PLAN,1,50); wr(SG_SRC_MANUAL,1,40); wr(SG_SRC_MANUAL,4,-100);
  wr(SG_SRC_AUTO,4,-100); wr(SG_SRC_PLAN,2,-30); wr(SG_SRC_PLAN,3,30);
}
int main(void){
  /* legal new motion positive: plan success -> plan duty passes,
     manual/auto blocked while running */
  printf("can_plan_idle %d\n", sg_can_plan());
  printf("started %d\n", sg_plan_started());
  all_sources();
  /* STOP mid-motion (CUT/redrive/hold residue = plan source):
     timer expiry, late manual/debug, auto-lock, later ticks */
  sg_stop(); printf("state_after_stop %d\n", sg_state);
  all_sources(); all_sources();
  sg_stop(); all_sources();              /* duplicate/queued STOP */
  /* planning refusal: no old state reuse, still stopped */
  sg_plan_refused(); all_sources();
  /* legal new command after STOP: successful new plan re-authorizes */
  printf("can_plan_stopped %d\n", sg_can_plan());
  printf("started2 %d\n", sg_plan_started());
  wr(SG_SRC_PLAN,1,50);
  /* pause: plan revoked, all blocked; unarmed plan attempt refused */
  sg_pause(); all_sources();
  printf("can_plan_paused_unarmed %d\n", sg_can_plan());
  sg_plan_refused(); all_sources();      /* refusal keeps pause */
  /* resume: arm + fresh plan success */
  sg_resume_arm();
  printf("can_plan_paused_armed %d\n", sg_can_plan());
  printf("started3 %d\n", sg_plan_started());
  wr(SG_SRC_PLAN,1,50); wr(SG_SRC_MANUAL,4,-100);
  /* FAULT: STOP does not clear; ack only unlocks to STOPPED */
  sg_fault(); all_sources();
  sg_stop(); printf("state_fault_after_stop %d\n", sg_state);
  printf("can_plan_fault %d\n", sg_can_plan());
  printf("started_fault %d\n", sg_plan_started());
  all_sources();
  printf("ack %d\n", sg_fault_ack());
  printf("state_after_ack %d\n", sg_state);
  all_sources();                          /* ack itself starts nothing */
  printf("started4 %d\n", sg_plan_started());
  wr(SG_SRC_PLAN,1,50);
  /* E-stop held: all blocked, plan refused; release -> STOPPED only */
  sg_estop_set(1); all_sources();
  printf("can_plan_estop %d\n", sg_can_plan());
  printf("started_estop %d\n", sg_plan_started());
  sg_estop_set(0);
  printf("state_after_estop_release %d\n", sg_state);
  all_sources();                          /* no auto-resume */
  printf("started5 %d\n", sg_plan_started());
  wr(SG_SRC_PLAN,1,50);
  /* finish -> IDLE: manual/auto allowed, plan source has no plan */
  sg_finish(); all_sources();
  /* stand pause from IDLE, resume to stand: no auto-start */
  sg_pause(); all_sources();
  sg_resume_stand(); all_sources();
  /* zero writes always allowed in every state */
  sg_stop(); wr(SG_SRC_PLAN,1,0); wr(SG_SRC_MANUAL,4,0); wr(SG_SRC_AUTO,4,0);
  return 0;
}
'''

def run_harness():
    begin = SRC.index("BEGIN STOP GATE BLOCK")
    end = SRC.index("/* END STOP GATE BLOCK */")
    block = SRC[begin:end]
    block = block[block.index("enum { SG_IDLE"):]
    with tempfile.TemporaryDirectory() as d:
        p = pathlib.Path(d)
        (p / "t.c").write_text("#include <stdint.h>\n" + block + HARNESS)
        subprocess.run(["cc", "-O1", "-std=gnu11", "-Wall", "-o",
                        str(p / "t"), str(p / "t.c")],
                       check=True, capture_output=True, text=True)
        out = subprocess.run([str(p / "t")], capture_output=True,
                             text=True, check=True).stdout
    return out.splitlines()

class TestStopGateBehaviour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines = run_harness()
        cls.writes = [tuple(int(x) for x in ln.split()[1:])
                      for ln in cls.lines if ln.startswith("W ")]
        cls.kv = dict(ln.split() for ln in cls.lines
                      if not ln.startswith("W "))

    def test_write_sequence(self):
        # all_sources = plan V, manual V, manual LATCH, auto LATCH,
        # plan H, plan T. Expected gated values per phase in order.
        A_RUN = [50, 0, 0, 0, -30, 30]     # running: plan only
        A_ZERO = [0, 0, 0, 0, 0, 0]        # stopped/paused/fault/estop
        A_IDLE = [0, 40, -100, -100, 0, 0]  # idle: manual/auto only
        seq = []
        seq += A_RUN            # started
        seq += A_ZERO * 3       # stop, ticks/late, duplicate stop
        seq += A_ZERO           # planning refusal
        seq += [50]             # legal new plan
        seq += A_ZERO           # pause
        seq += A_ZERO           # unarmed refusal keeps pause
        seq += [50, 0]          # resume plan; manual latch blocked
        seq += A_ZERO           # fault
        seq += A_ZERO           # fault: plan attempt refused
        seq += A_ZERO           # after ack: nothing starts
        seq += [50]             # RUN after ack
        seq += A_ZERO           # estop held
        seq += A_ZERO           # estop released: no auto-resume
        seq += [50]             # new RUN after estop
        seq += A_IDLE           # finish
        seq += A_ZERO           # stand pause
        seq += A_IDLE           # stand resume: idle, plan source blocked
        seq += [0, 0, 0]        # zero writes
        got = [v for (_s, _m, v) in self.writes]
        self.assertEqual(got, seq)

    def test_state_transitions(self):
        kv = self.kv
        self.assertEqual(kv["can_plan_idle"], "1")
        self.assertEqual(kv["started"], "1")
        self.assertEqual(kv["can_plan_stopped"], "1")
        self.assertEqual(kv["can_plan_paused_unarmed"], "0")
        self.assertEqual(kv["can_plan_paused_armed"], "1")
        self.assertEqual(kv["can_plan_fault"], "0")
        self.assertEqual(kv["started_fault"], "0")
        self.assertEqual(kv["ack"], "1")
        self.assertNotEqual(kv["state_fault_after_stop"],
                            kv["state_after_ack"])  # fault != stopped
        self.assertEqual(kv["state_after_ack"], kv["state_after_stop"])
        self.assertEqual(kv["can_plan_estop"], "0")
        self.assertEqual(kv["started_estop"], "0")
        self.assertEqual(kv["state_after_estop_release"],
                         kv["state_after_stop"])   # release -> stopped

class TestStopWiring(unittest.TestCase):
    def test_actuator_stop_revokes_plan_and_latch(self):
        stop = SRC[SRC.index("void ActuatorSystem_Stop(void)"):]
        stop = stop[:stop.index("\n}\n")]
        self.assertIn("sg_revoke_plan()", stop)
        self.assertIn("sg_zero_all()", stop)
        self.assertIn("Motor_Set_Output(LATCH_MOTOR, 0)", SRC)
        self.assertNotIn("gl_clear_fault", stop)  # STOP no longer acks

    def test_update_duty_gated(self):
        upd = SRC[SRC.index("void ActuatorSystem_Update(void)"):]
        self.assertIn("sg_state==SG_RUNNING", upd)
        self.assertIn("b1_plan_ok", upd)

    def test_plan_success_before_moving(self):
        for fn in ("void ActuatorSystem_SetTarget(uint16_t",
                   "void ActuatorSystem_SetTarget_withoutInit(uint16_t"):
            body = SRC[SRC.index(fn):]
            body = body[:body.index("\n}\n")]
            self.assertLess(body.index("b1_plan()"),
                            body.index("current_state = SYSTEM_MOVING"),
                            fn)
            self.assertIn("sg_plan_refused()", body)

    def test_motor_last_defense(self):
        self.assertIn("Actuator_Output_Authorized", MOTOR)
        pwm = MOTOR[MOTOR.index("void Motor_PWM_output"):]
        self.assertIn("Actuator_Output_Authorized(LATCH_MOTOR", pwm)
        self.assertIn("Actuator_Output_Authorized", HDR)

    def test_panel_opcode6_real_stop_opcode2_gated(self):
        op6 = PANEL[PANEL.index("case 6:"):]
        op6 = op6[:op6.index("case 7:")]
        self.assertIn("Task_Move_Stop()", op6)
        self.assertNotIn("Motor_Stop()", op6)
        self.assertIn("Actuator_Manual_Output(LATCH_MOTOR", PANEL)
        self.assertNotIn("Motor_Set_Output", PANEL)

    def test_debug_direct_writes_gated_faultack(self):
        self.assertNotIn("Motor_Set_Output", DBG)
        self.assertIn("Actuator_Manual_Output", DBG)
        self.assertIn('"faultack:"', DBG)

    def test_auto_lock_gated(self):
        self.assertNotIn("Motor_Set_Output", MAIN)
        self.assertIn("Actuator_Auto_Lock_Output", MAIN)

    def test_task_sos_exits_pause_stand_timer(self):
        sos = TASK[TASK.index("void Task_SOS(void)"):]
        sos = sos[:sos.index("\n}\n")]
        self.assertIn("IDLE_STATE", sos)
        self.assertIn("REPEAT_STAND_PAUSE_STATE", TASK)
        timer = TASK[TASK.index("void Task_Repeat_Timer_Handler(void)"):]
        timer = timer[:timer.index("\n}\n")]
        self.assertIn("PAUSE", timer)  # frozen while paused

    def test_defaults_untouched(self):
        self.assertIn("static float cc_seg_plan = 1.0f", SRC)
        self.assertIn("static float cc_h_app = 0.0f", SRC)
        self.assertIn("static float cc_h_floor = 24.0f", SRC)

if __name__ == "__main__":
    unittest.main()
