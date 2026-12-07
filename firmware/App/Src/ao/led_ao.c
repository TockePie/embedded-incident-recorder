#include "ao_all.h"
#include "services/led_service.h"
#include "main.h"

Q_DEFINE_THIS_MODULE("led_ao")

typedef struct {
    QActive super;
    QTimeEvt tickEvt;
    AppState_t sysState;
} LedAO;

static LedAO l_led;
QActive * const AO_Led = &l_led.super;

static QState LedAO_initial(LedAO * const me, void const * const par);
static QState LedAO_running(LedAO * const me, QEvt const * const e);

void LedAO_ctor(void)
{
    LedAO * const me = &l_led;
    Q_REQUIRE(me != (LedAO *)0);

    QActive_ctor(&me->super, Q_STATE_CAST(&LedAO_initial));
    QTimeEvt_ctorX(&me->tickEvt, &me->super, LED_TICK_SIG, 0U);
    me->sysState = APP_STATE_DISARMED;
}

static QState LedAO_initial(LedAO * const me, void const * const par)
{
    Q_UNUSED_PAR(par);

    QActive_subscribe(&me->super, SYS_DISARMED_SIG);
    QActive_subscribe(&me->super, SYS_ARMED_SIG);
    QActive_subscribe(&me->super, SYS_FAULT_SIG);
    QActive_subscribe(&me->super, INCIDENT_DETECTED_SIG);

    return Q_TRAN(&LedAO_running);
}

static QState LedAO_running(LedAO * const me, QEvt const * const e)
{
    switch (e->sig) {
        case Q_ENTRY_SIG: {
            QTimeEvt_armX(&me->tickEvt, MS_TO_TICKS(10U), MS_TO_TICKS(10U));
            return Q_HANDLED();
        }
        case Q_EXIT_SIG: {
            (void)QTimeEvt_disarm(&me->tickEvt);
            return Q_HANDLED();
        }
        case SYS_DISARMED_SIG: {
            me->sysState = APP_STATE_DISARMED;
            return Q_HANDLED();
        }
        case SYS_ARMED_SIG: {
            me->sysState = APP_STATE_ARMED;
            return Q_HANDLED();
        }
        case SYS_FAULT_SIG: {
            me->sysState = APP_STATE_FAULT;
            return Q_HANDLED();
        }
        case INCIDENT_DETECTED_SIG: {
            LedService_TriggerIncidentPattern(HAL_GetTick());
            return Q_HANDLED();
        }
        case LED_TICK_SIG: {
            LedService_Update(me->sysState, HAL_GetTick());
            return Q_HANDLED();
        }
        default: {
            return Q_SUPER(&QHsm_top);
        }
    }
}
