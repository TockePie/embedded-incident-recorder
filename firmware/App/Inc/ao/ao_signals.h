#ifndef AO_SIGNALS_H_
#define AO_SIGNALS_H_

#include "qpc.h"
#include <stdint.h>
#include <stdbool.h>

#include "services/config_service.h"

enum AppSignals {
    SYS_ARMED_SIG = Q_USER_SIG,
    SYS_DISARMED_SIG,
    SYS_FAULT_SIG,
    INCIDENT_DETECTED_SIG,
    CONFIG_UPDATED_SIG,
    MAX_PUB_SIG,

    IMU_TICK_SIG = MAX_PUB_SIG,
    CTRL_TICK_SIG,
    BUTTON_PRESSED_SIG,
    FAULT_SIG,
    UART_RX_LINE_SIG,
    LOG_PRINT_SIG,

    CAPTURE_REQ_SIG,
    CAM_POLL_SIG,
    FRAME_DMA_DONE_SIG,
    FRAME_READY_SIG,
    FRAME_SAVED_SIG,

    STORAGE_TICK_SIG,
    JOURNAL_APPEND_SIG,
    FLASH_POLL_SIG,
    CLI_CMD_REQ_SIG,
    CLI_REPLY_SIG,

    LED_TICK_SIG,
    HEALTH_TICK_SIG,
    TIMEOUT_SIG,
    MAX_SIG
};

typedef struct {
    QEvt super;
    uint32_t timestamp_ms;
    uint16_t peak_mg;
    uint8_t  axis_mask;
} IncidentEvt;

typedef struct {
    QEvt super;
    uint8_t  *buf;
    uint32_t len;
    uint32_t incident_id;
} FrameEvt;

typedef struct {
    QEvt super;
    uint32_t incident_id;
    uint8_t  status;
} FrameSavedEvt;

typedef struct {
    QEvt super;
    char text[96];
} TextMsgEvt;

typedef struct {
    QEvt super;
    uint32_t fault_code;
} FaultEvt;

typedef struct {
    QEvt super;
    ConfigData_t cfg;
} ConfigEvt;

extern QActive * const AO_Imu;
extern QActive * const AO_Storage;
extern QActive * const AO_Controller;
extern QActive * const AO_Camera;
extern QActive * const AO_Console;
extern QActive * const AO_Led;
extern QActive * const AO_Health;

#define BSP_TICKS_PER_SEC 1000U
#define MS_TO_TICKS(ms_) ((uint32_t)(((ms_) * BSP_TICKS_PER_SEC + 999U) / 1000U))

#endif /* AO_SIGNALS_H_ */
