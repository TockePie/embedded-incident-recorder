#include "ao_all.h"

Q_DEFINE_THIS_MODULE("health_ao")

typedef struct {
    QActive super;
    QTimeEvt tickEvt;
    uint32_t ticks;
} HealthAO;

static HealthAO l_health;
QActive * const AO_Health = &l_health.super;

static QState HealthAO_initial(HealthAO * const me, void const * const par);
static QState HealthAO_running(HealthAO * const me, QEvt const * const e);

void HealthAO_ctor(void)
{
    HealthAO * const me = &l_health;
    QActive_ctor(&me->super, Q_STATE_CAST(&HealthAO_initial));
    QTimeEvt_ctorX(&me->tickEvt, &me->super, HEALTH_TICK_SIG, 0U);
}

static QState HealthAO_initial(HealthAO * const me, void const * const par)
{
    Q_UNUSED_PAR(par);
    QActive_subscribe(&me->super, SYS_ARMED_SIG);
    QActive_subscribe(&me->super, SYS_DISARMED_SIG);
    return Q_TRAN(&HealthAO_running);
}

static QState HealthAO_running(HealthAO * const me, QEvt const * const e)
{
    switch (e->sig) {
        case Q_ENTRY_SIG: {
            QTimeEvt_armX(&me->tickEvt, MS_TO_TICKS(100U), MS_TO_TICKS(100U));
            return Q_HANDLED();
        }
        case Q_EXIT_SIG: {
            (void)QTimeEvt_disarm(&me->tickEvt);
            return Q_HANDLED();
        }
        case HEALTH_TICK_SIG: {
            ++me->ticks;
            return Q_HANDLED();
        }
        default: {
            return Q_SUPER(&QHsm_top);
        }
    }
}
