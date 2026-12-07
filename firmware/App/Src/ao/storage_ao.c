#include "ao_all.h"
#include "app/app.h"
#include "drivers/ov7670_dvp_capture.h"
#include "services/config_service.h"
#include "services/storage_maintenance.h"
#include "services/incident_journal.h"
#include "services/photo_store.h"
#include "services/cli_service.h"
#include "metrics/metrics.h"
#include "main.h"

Q_DEFINE_THIS_MODULE("storage_ao")

#define APP_FAULT_CONFIG_SAVE         0x00030002UL
#define APP_FAULT_STORAGE_MAINTENANCE 0x00030003UL

typedef struct {
    QActive super;
    QTimeEvt tickEvt;
    uint32_t lastConfigGen;
    uint32_t activeIncidentId;
} StorageAO;

static StorageAO l_storage;
QActive * const AO_Storage = &l_storage.super;

static QState StorageAO_initial(StorageAO * const me, void const * const par);
static QState StorageAO_idle(StorageAO * const me, QEvt const * const e);
static QState StorageAO_writing_photo(StorageAO * const me, QEvt const * const e);

static void StorageAO_PostFault(StorageAO * const me, uint32_t code)
{
    FaultEvt *fe = Q_NEW(FaultEvt, FAULT_SIG);
    fe->fault_code = code;
    QACTIVE_POST(AO_Controller, &fe->super, &me->super);
}

static void StorageAO_ServiceBackground(StorageAO * const me)
{
    const ConfigData_t *cfg = (const ConfigData_t *)0;
    bool sealed = false;
    uint32_t gen = 0U;

    Metrics_ExecBegin(METRICS_EXEC_TASK_CONFIG, 5U);
    ConfigService_Process();
    StorageMaintenance_Process();

    if (ConfigService_GetSaveStatus() == CONFIG_SAVE_ERROR) {
        StorageAO_PostFault(me, APP_FAULT_CONFIG_SAVE);
    }
    if (StorageMaintenance_GetStatus() == STORAGE_MAINTENANCE_ERROR) {
        StorageAO_PostFault(me, APP_FAULT_STORAGE_MAINTENANCE);
    }

    /* Якщо конфігурація оновилася через CLI — публікуємо її для ImuAO */
    ConfigService_Get(&cfg, &sealed, &gen);
    (void)sealed;
    if ((cfg != (const ConfigData_t *)0) && (gen != me->lastConfigGen)) {
        ConfigEvt *ce = Q_NEW(ConfigEvt, CONFIG_UPDATED_SIG);
        me->lastConfigGen = gen;
        ce->cfg = *cfg;
        QACTIVE_PUBLISH(&ce->super, &me->super);
    }
    Metrics_ExecEnd(METRICS_EXEC_TASK_CONFIG);

    Metrics_ExecBegin(METRICS_EXEC_TASK_JOURNAL, 5U);
    IncidentJournal_Process();
    PhotoStore_Process();
    CliService_ProcessStorage();
    Metrics_ExecEnd(METRICS_EXEC_TASK_JOURNAL);
}

void StorageAO_ctor(void)
{
    StorageAO * const me = &l_storage;
    Q_REQUIRE(me != (StorageAO *)0);

    QActive_ctor(&me->super, Q_STATE_CAST(&StorageAO_initial));
    QTimeEvt_ctorX(&me->tickEvt, &me->super, STORAGE_TICK_SIG, 0U);
    me->lastConfigGen = 0U;
    me->activeIncidentId = 0U;
}

static QState StorageAO_initial(StorageAO * const me, void const * const par)
{
    const ConfigData_t *cfg = (const ConfigData_t *)0;
    bool sealed = false;
    uint32_t gen = 0U;

    Q_UNUSED_PAR(par);

    ConfigService_Get(&cfg, &sealed, &gen);
    (void)cfg;
    (void)sealed;
    me->lastConfigGen = gen;

    return Q_TRAN(&StorageAO_idle);
}

static QState StorageAO_idle(StorageAO * const me, QEvt const * const e)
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
        case STORAGE_TICK_SIG: {
            StorageAO_ServiceBackground(me);
            return Q_HANDLED();
        }
        case FRAME_READY_SIG: {
            FrameEvt const * const fe = Q_EVT_CAST(FrameEvt);
            PhotoStore_Status_t st = PhotoStore_BeginWrite(
                fe->incident_id,
                HAL_GetTick(),
                                                           OV7670_DVP_CAPTURE_WIDTH,
                                                           OV7670_DVP_CAPTURE_HEIGHT,
                                                           PHOTO_STORE_PIXEL_FORMAT_RGB565,
                                                           OV7670_DVP_CAPTURE_BYTES_PER_PIXEL,
                                                           fe->buf,
                                                           fe->len);

            if ((st == PHOTO_STORE_STATUS_OK)
                && (PhotoStore_GetState() == PHOTO_STORE_STATE_WRITING)) {
                me->activeIncidentId = fe->incident_id;
            return Q_TRAN(&StorageAO_writing_photo);
                } else {
                    /* Не вдалося почати запис — негайно повертаємо буфер CameraAO */
                    FrameSavedEvt *se = Q_NEW(FrameSavedEvt, FRAME_SAVED_SIG);
                    se->incident_id = fe->incident_id;
                    se->status = (uint8_t)st;
                    QACTIVE_POST(AO_Camera, &se->super, &me->super);
                    return Q_HANDLED();
                }
        }
        case CLI_CMD_REQ_SIG: {
            TextMsgEvt const * const msg = Q_EVT_CAST(TextMsgEvt);
            CliService_ExecuteStorageCommand(msg->text);
            return Q_HANDLED();
        }
        default: {
            return Q_SUPER(&QHsm_top);
        }
    }
}

static QState StorageAO_writing_photo(StorageAO * const me, QEvt const * const e)
{
    switch (e->sig) {
        case Q_ENTRY_SIG: {
            /* Прискорений тік 2 мс під час запису сторінок у W25Q64 */
            QTimeEvt_armX(&me->tickEvt, MS_TO_TICKS(2U), MS_TO_TICKS(2U));
            return Q_HANDLED();
        }
        case Q_EXIT_SIG: {
            (void)QTimeEvt_disarm(&me->tickEvt);
            return Q_HANDLED();
        }
        case STORAGE_TICK_SIG: {
            PhotoStore_State_t pstate;

            StorageAO_ServiceBackground(me);
            pstate = PhotoStore_GetState();

            if (pstate != PHOTO_STORE_STATE_WRITING) {
                FrameSavedEvt *se = Q_NEW(FrameSavedEvt, FRAME_SAVED_SIG);
                se->incident_id = me->activeIncidentId;
                se->status = (pstate == PHOTO_STORE_STATE_READY)
                ? (uint8_t)PHOTO_STORE_STATUS_OK
                : (uint8_t)PHOTO_STORE_STATUS_IO_ERROR;
                QACTIVE_POST(AO_Camera, &se->super, &me->super);
                return Q_TRAN(&StorageAO_idle);
            }
            return Q_HANDLED();
        }
        case CLI_CMD_REQ_SIG: {
            TextMsgEvt const * const msg = Q_EVT_CAST(TextMsgEvt);
            CliService_ExecuteStorageCommand(msg->text);
            return Q_HANDLED();
        }
        default: {
            return Q_SUPER(&QHsm_top);
        }
    }
}
