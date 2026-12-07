#include "ao_all.h"
#include "app/app.h"
#include "app/app_state.h"
#include "bsp/user_button.h"
#include "services/config_service.h"
#include "services/storage_maintenance.h"
#include "services/cli_service.h"
#include "metrics/metrics.h"
#include "main.h"

Q_DEFINE_THIS_MODULE("controller_ao")

typedef struct {
    QActive super;
    QTimeEvt tickEvt;
    AppState_t currentState;
    uint32_t faultCode;
    uint32_t activeIncidentId;
} ControllerAO;

static ControllerAO l_controller;
QActive * const AO_Controller = &l_controller.super;

static QEvt const s_btnPressedEvt  = QEVT_INITIALIZER(BUTTON_PRESSED_SIG);
static QEvt const s_sysDisarmedEvt = QEVT_INITIALIZER(SYS_DISARMED_SIG);
static QEvt const s_sysArmedEvt    = QEVT_INITIALIZER(SYS_ARMED_SIG);
static QEvt const s_sysFaultEvt    = QEVT_INITIALIZER(SYS_FAULT_SIG);
static QEvt const s_captureReqEvt  = QEVT_INITIALIZER(CAPTURE_REQ_SIG);

static QState ControllerAO_initial(ControllerAO * const me, void const * const par);
static QState ControllerAO_operational(ControllerAO * const me, QEvt const * const e);
static QState ControllerAO_disarmed(ControllerAO * const me, QEvt const * const e);
static QState ControllerAO_armed(ControllerAO * const me, QEvt const * const e);
static QState ControllerAO_fault(ControllerAO * const me, QEvt const * const e);

static void ControllerAO_RecordTransition(ControllerAO * const me, AppState_t next_state)
{
    if (me->currentState != next_state) {
        uint32_t const arg = ((uint32_t)me->currentState << 16U) | (uint32_t)next_state;
        me->currentState = next_state;
        (void)Metrics_EventPush(METRICS_EVENT_STATE_CHANGE, arg);
    }
}

static bool ControllerAO_CanArm(void)
{
    return (ConfigService_GetSaveStatus() != CONFIG_SAVE_IN_PROGRESS)
    && (StorageMaintenance_GetStatus() == STORAGE_MAINTENANCE_IDLE)
    && (CliService_IsMaintenanceLocked() == false);
}

void ControllerAO_ctor(void)
{
    ControllerAO * const me = &l_controller;
    Q_REQUIRE(me != (ControllerAO *)0);

    QActive_ctor(&me->super, Q_STATE_CAST(&ControllerAO_initial));
    QTimeEvt_ctorX(&me->tickEvt, &me->super, CTRL_TICK_SIG, 0U);
    me->currentState = APP_STATE_DISARMED;
    me->faultCode = 0U;
    me->activeIncidentId = 0U;
}

static QState ControllerAO_initial(ControllerAO * const me, void const * const par)
{
    Q_UNUSED_PAR(par);

    QActive_subscribe(&me->super, INCIDENT_DETECTED_SIG);

    if (App_GetState() == APP_STATE_FAULT) {
        return Q_TRAN(&ControllerAO_fault);
    }
    return Q_TRAN(&ControllerAO_disarmed);
}

/* Суперстан operational: об'єднує disarmed та armed */
static QState ControllerAO_operational(ControllerAO * const me, QEvt const * const e)
{
    switch (e->sig) {
        case Q_ENTRY_SIG: {
            QTimeEvt_armX(&me->tickEvt, MS_TO_TICKS(5U), MS_TO_TICKS(5U));
            return Q_HANDLED();
        }
        case Q_EXIT_SIG: {
            (void)QTimeEvt_disarm(&me->tickEvt);
            return Q_HANDLED();
        }
        case Q_INIT_SIG: {
            return Q_TRAN(&ControllerAO_disarmed);
        }
        case CTRL_TICK_SIG: {
            uint32_t const now_ms = HAL_GetTick();
            if (UserButton_Process(now_ms)) {
                Metrics_ProbeSet(METRICS_PROBE_BUTTON, true);
                (void)Metrics_EventPush(METRICS_EVENT_BUTTON_PRESS, (uint32_t)me->currentState);
                QACTIVE_POST(&me->super, &s_btnPressedEvt, &me->super);
                Metrics_ProbeSet(METRICS_PROBE_BUTTON, false);
            }
            return Q_HANDLED();
        }
        case FAULT_SIG: {
            FaultEvt const * const fe = Q_EVT_CAST(FaultEvt);
            me->faultCode = fe->fault_code;
            App_EnterFault(me->faultCode);
            return Q_TRAN(&ControllerAO_fault);
        }
        default: {
            return Q_SUPER(&QHsm_top);
        }
    }
}

static QState ControllerAO_disarmed(ControllerAO * const me, QEvt const * const e)
{
    switch (e->sig) {
        case Q_ENTRY_SIG: {
            ControllerAO_RecordTransition(me, APP_STATE_DISARMED);
            QACTIVE_PUBLISH(&s_sysDisarmedEvt, &me->super);
            return Q_HANDLED();
        }
        case BUTTON_PRESSED_SIG: {
            if (ControllerAO_CanArm()) {
                return Q_TRAN(&ControllerAO_armed);
            }
            return Q_HANDLED();
        }
        default: {
            return Q_SUPER(&ControllerAO_operational);
        }
    }
}

static QState ControllerAO_armed(ControllerAO * const me, QEvt const * const e)
{
    switch (e->sig) {
        case Q_ENTRY_SIG: {
            ControllerAO_RecordTransition(me, APP_STATE_ARMED);
            QACTIVE_PUBLISH(&s_sysArmedEvt, &me->super);
            return Q_HANDLED();
        }
        case BUTTON_PRESSED_SIG: {
            return Q_TRAN(&ControllerAO_disarmed);
        }
        case INCIDENT_DETECTED_SIG: {
            ++me->activeIncidentId;
            // if (AO_Camera != (QActive *)0) {
            //     QACTIVE_POST(AO_Camera, &s_captureReqEvt, &me->super);
            // }
            return Q_HANDLED();
        }
        default: {
            return Q_SUPER(&ControllerAO_operational);
        }
    }
}

static QState ControllerAO_fault(ControllerAO * const me, QEvt const * const e)
{
    switch (e->sig) {
        case Q_ENTRY_SIG: {
            ControllerAO_RecordTransition(me, APP_STATE_FAULT);
            QACTIVE_PUBLISH(&s_sysFaultEvt, &me->super);
            return Q_HANDLED();
        }
        default: {
            return Q_SUPER(&QHsm_top);
        }
    }
}
