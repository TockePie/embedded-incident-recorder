#include "ao_all.h"
#include "drivers/ov7670_dvp_capture.h"
#include "metrics/metrics.h"
#include "main.h"

Q_DEFINE_THIS_MODULE("camera_ao")

typedef struct {
    QActive super;
    QTimeEvt pollEvt;
    QTimeEvt timeoutEvt;
    QEQueue deferQueue;
    QEvtPtr deferSto[4];
    OV7670_DvpCaptureReport_t report;
    uint32_t captureCount;
    uint32_t lastCaptureMs;
} CameraAO;

static CameraAO l_camera;
QActive * const AO_Camera = &l_camera.super;

static QState CameraAO_initial(CameraAO * const me, void const * const par);
static QState CameraAO_idle(CameraAO * const me, QEvt const * const e);
static QState CameraAO_capturing(CameraAO * const me, QEvt const * const e);
static QState CameraAO_waiting_storage(CameraAO * const me, QEvt const * const e);

void CameraAO_ctor(void)
{
    CameraAO * const me = &l_camera;
    Q_REQUIRE(me != (CameraAO *)0);

    QActive_ctor(&me->super, Q_STATE_CAST(&CameraAO_initial));
    QTimeEvt_ctorX(&me->pollEvt, &me->super, CAM_POLL_SIG, 0U);
    QTimeEvt_ctorX(&me->timeoutEvt, &me->super, TIMEOUT_SIG, 0U);
    QEQueue_init(&me->deferQueue, me->deferSto, Q_DIM(me->deferSto));

    me->captureCount = 0U;
    me->lastCaptureMs = 0U;
}

static QState CameraAO_initial(CameraAO * const me, void const * const par)
{
    Q_UNUSED_PAR(par);
    return Q_TRAN(&CameraAO_idle);
}

static QState CameraAO_idle(CameraAO * const me, QEvt const * const e)
{
    switch (e->sig) {
        case Q_ENTRY_SIG: {
            /* Підтримуємо також діагностичні захоплення DVP із CLI кожні 2 мс */
            QTimeEvt_armX(&me->pollEvt, MS_TO_TICKS(2U), MS_TO_TICKS(2U));
            (void)QActive_recall(&me->super, &me->deferQueue);
            return Q_HANDLED();
        }
        case Q_EXIT_SIG: {
            (void)QTimeEvt_disarm(&me->pollEvt);
            return Q_HANDLED();
        }
        case CAM_POLL_SIG: {
            if (OV7670_DvpCapture_IsBusy() != 0U) {
                Metrics_ExecBegin(METRICS_EXEC_FOREGROUND_CAMERA, 0U);
                Metrics_ProbeSet(METRICS_PROBE_CAMERA, true);
                OV7670_DvpCapture_Process();
                Metrics_ProbeSet(METRICS_PROBE_CAMERA, false);
                Metrics_ExecEnd(METRICS_EXEC_FOREGROUND_CAMERA);
            }
            return Q_HANDLED();
        }
        case CAPTURE_REQ_SIG: {
            if (OV7670_DvpCapture_Start(&me->report) == OV7670_DVP_CAPTURE_OK) {
                return Q_TRAN(&CameraAO_capturing);
            }
            return Q_HANDLED();
        }
        default: {
            return Q_SUPER(&QHsm_top);
        }
    }
}

static QState CameraAO_capturing(CameraAO * const me, QEvt const * const e)
{
    switch (e->sig) {
        case Q_ENTRY_SIG: {
            QTimeEvt_armX(&me->pollEvt, MS_TO_TICKS(2U), MS_TO_TICKS(2U));
            QTimeEvt_armX(&me->timeoutEvt, MS_TO_TICKS(500U), 0U);
            return Q_HANDLED();
        }
        case Q_EXIT_SIG: {
            (void)QTimeEvt_disarm(&me->pollEvt);
            (void)QTimeEvt_disarm(&me->timeoutEvt);
            return Q_HANDLED();
        }
        case CAPTURE_REQ_SIG: {
            /* Поки триває захоплення кадру, відкладаємо новий запит */
            (void)QActive_defer(&me->super, &me->deferQueue, e);
            return Q_HANDLED();
        }
        case CAM_POLL_SIG: {
            Metrics_ExecBegin(METRICS_EXEC_FOREGROUND_CAMERA, 0U);
            Metrics_ProbeSet(METRICS_PROBE_CAMERA, true);
            OV7670_DvpCapture_Process();
            Metrics_ProbeSet(METRICS_PROBE_CAMERA, false);
            Metrics_ExecEnd(METRICS_EXEC_FOREGROUND_CAMERA);

            if (OV7670_DvpCapture_IsBusy() == 0U) {
                if ((OV7670_DvpCapture_IsComplete() != 0U)
                    && (OV7670_DvpCapture_GetResult() == OV7670_DVP_CAPTURE_OK)) {
                    uint32_t frame_len = 0U;
                uint8_t const *frame_ptr = OV7670_DvpCapture_GetFrameData(&frame_len);

                if ((frame_ptr != (uint8_t const *)0) && (frame_len > 0U)) {
                    FrameEvt *fe = Q_NEW(FrameEvt, FRAME_READY_SIG);
                    ++me->captureCount;
                    me->lastCaptureMs = HAL_GetTick();

                    fe->buf = (uint8_t *)frame_ptr;
                    fe->len = frame_len;
                    fe->incident_id = me->captureCount;
                    QACTIVE_POST(AO_Storage, &fe->super, &me->super);
                    return Q_TRAN(&CameraAO_waiting_storage);
                }
                    }
                    return Q_TRAN(&CameraAO_idle);
            }
            return Q_HANDLED();
        }
        case TIMEOUT_SIG: {
            return Q_TRAN(&CameraAO_idle);
        }
        default: {
            return Q_SUPER(&QHsm_top);
        }
    }
}

static QState CameraAO_waiting_storage(CameraAO * const me, QEvt const * const e)
{
    switch (e->sig) {
        case Q_ENTRY_SIG: {
            /* Запобіжний таймаут, якщо StorageAO не відповість */
            QTimeEvt_armX(&me->timeoutEvt, MS_TO_TICKS(3000U), 0U);
            return Q_HANDLED();
        }
        case Q_EXIT_SIG: {
            (void)QTimeEvt_disarm(&me->timeoutEvt);
            return Q_HANDLED();
        }
        case CAPTURE_REQ_SIG: {
            /* Буфер зараз у володінні StorageAO — відкладаємо новий запит */
            (void)QActive_defer(&me->super, &me->deferQueue, e);
            return Q_HANDLED();
        }
        case FRAME_SAVED_SIG:
        case TIMEOUT_SIG: {
            /* StorageAO завершив запис у W25Q64 і повернув буфер */
            return Q_TRAN(&CameraAO_idle);
        }
        default: {
            return Q_SUPER(&QHsm_top);
        }
    }
}
