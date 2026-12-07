#include "ao_all.h"
#include "services/imu_service.h"
#include "services/incident_detector.h"
#include "metrics/metrics.h"
#include "metrics/metrics_config.h"
#include "main.h"

Q_DEFINE_THIS_MODULE("imu_ao")

typedef struct {
    QActive super;
    QTimeEvt tickEvt;
    ConfigData_t cfg;
    bool hasConfig;
    bool isArmed;
    uint32_t eventTotal;
} ImuAO;

static ImuAO l_imu;
QActive * const AO_Imu = &l_imu.super;

static QState ImuAO_initial(ImuAO * const me, void const * const par);
static QState ImuAO_running(ImuAO * const me, QEvt const * const e);

void ImuAO_ctor(void)
{
    ImuAO * const me = &l_imu;
    Q_REQUIRE(me != (ImuAO *)0);

    QActive_ctor(&me->super, Q_STATE_CAST(&ImuAO_initial));
    QTimeEvt_ctorX(&me->tickEvt, &me->super, IMU_TICK_SIG, 0U);
    me->hasConfig = false;
    me->isArmed = false;
    me->eventTotal = 0U;
}

static QState ImuAO_initial(ImuAO * const me, void const * const par)
{
    const ConfigData_t *init_cfg = (const ConfigData_t *)0;
    bool sealed = false;
    uint32_t generation = 0U;

    Q_UNUSED_PAR(par);

    ConfigService_Get(&init_cfg, &sealed, &generation);
    (void)sealed;
    (void)generation;
    if (init_cfg != (const ConfigData_t *)0) {
        me->cfg = *init_cfg;
        me->hasConfig = true;
    }

    QActive_subscribe(&me->super, SYS_ARMED_SIG);
    QActive_subscribe(&me->super, SYS_DISARMED_SIG);
    QActive_subscribe(&me->super, SYS_FAULT_SIG);
    QActive_subscribe(&me->super, CONFIG_UPDATED_SIG);

    return Q_TRAN(&ImuAO_running);
}

static QState ImuAO_running(ImuAO * const me, QEvt const * const e)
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
        case SYS_ARMED_SIG: {
            me->isArmed = true;
            return Q_HANDLED();
        }
        case SYS_DISARMED_SIG:
        case SYS_FAULT_SIG: {
            me->isArmed = false;
            return Q_HANDLED();
        }
        case CONFIG_UPDATED_SIG: {
            ConfigEvt const * const ce = Q_EVT_CAST(ConfigEvt);
            me->cfg = ce->cfg;
            me->hasConfig = true;
            return Q_HANDLED();
        }
        case IMU_TICK_SIG: {
            const MPU6050_Sample_t *sample;
            uint32_t sequence;
            uint32_t sample_tick;

            Metrics_ExecBegin(METRICS_EXEC_FOREGROUND_IMU, 0U);
            Metrics_ProbeSet(METRICS_PROBE_IMU, true);
            ImuService_RunOnce();
            Metrics_ProbeSet(METRICS_PROBE_IMU, false);
            Metrics_ExecEnd(METRICS_EXEC_FOREGROUND_IMU);

            sequence = ImuService_GetSampleSequence();
            sample_tick = ImuService_GetLatestSampleTick();
            Metrics_ImuSampleObserve(sequence, sample_tick, METRICS_IMU_SAMPLE_PERIOD_MS);

            sample = ImuService_GetLatestSample();
            if (me->hasConfig && (sample != (const MPU6050_Sample_t *)0)) {
                const ConfigProfile_t *profile =
                (me->cfg.mode == (uint32_t)CONFIG_MODE_SITE) ? &me->cfg.site : &me->cfg.cargo;
                IncidentDetectorStats_t stats;
                uint32_t new_total;

                Metrics_ExecBegin(METRICS_EXEC_FOREGROUND_DETECTOR, 0U);
                IncidentDetector_ProcessSample(
                    me->isArmed,
                    (ConfigMode_t)me->cfg.mode,
                                               profile,
                                               sample,
                                               sequence,
                                               sample_tick);
                Metrics_ExecEnd(METRICS_EXEC_FOREGROUND_DETECTOR);

                IncidentDetector_GetStats(&stats);
                new_total = stats.shock_events
                + stats.tilt_events
                + stats.temperature_events
                + stats.vibration_events;

                if (new_total != me->eventTotal) {
                    IncidentEvt *ie = Q_NEW(IncidentEvt, INCIDENT_DETECTED_SIG);
                    me->eventTotal = new_total;
                    (void)Metrics_EventPush(METRICS_EVENT_INCIDENT_COUNT_CHANGED, new_total);

                    ie->timestamp_ms = HAL_GetTick();
                    ie->peak_mg = 0U;
                    ie->axis_mask = 0U;
                    QACTIVE_PUBLISH(&ie->super, &me->super);
                }
            }
            return Q_HANDLED();
        }
        default: {
            return Q_SUPER(&QHsm_top);
        }
    }
}
