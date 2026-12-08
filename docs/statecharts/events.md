# Події активних об'єктів

Джерело: `firmware/App/Inc/ao/ao_signals.h`, `firmware/App/Src/ao/*.c`, `firmware/App/Src/services/cli_service.c`.

## Публікації (QACTIVE_PUBLISH)

Сигнали менші за `MAX_PUB_SIG`.

| Сигнал | Відправник | Підписники | Подія | Тип події |
|---|---|---|---|---|
| `SYS_ARMED_SIG` | ControllerAO (entry стану `armed`) | ImuAO, LedAO, HealthAO | `s_sysArmedEvt` | статична |
| `SYS_DISARMED_SIG` | ControllerAO (entry стану `disarmed`) | ImuAO, LedAO, HealthAO | `s_sysDisarmedEvt` | статична |
| `SYS_FAULT_SIG` | ControllerAO (entry стану `fault`) | ImuAO, LedAO | `s_sysFaultEvt` | статична |
| `INCIDENT_DETECTED_SIG` | ImuAO (`IMU_TICK_SIG`) | ControllerAO, LedAO | `IncidentEvt` | динамічна |
| `CONFIG_UPDATED_SIG` | StorageAO (`ServiceBackground`, нова generation конфігурації) | ImuAO | `ConfigEvt` | динамічна |

## Пряме надсилання (QACTIVE_POST)

| Сигнал | Відправник → отримувач | Подія | Тип події |
|---|---|---|---|
| `BUTTON_PRESSED_SIG` | ControllerAO → ControllerAO (у `CTRL_TICK_SIG`, якщо `UserButton_Process()`) | `s_btnPressedEvt` | статична |
| `CAPTURE_REQ_SIG` | ControllerAO → CameraAO (стан `armed`, `INCIDENT_DETECTED_SIG`) | `s_captureReqEvt` | статична |
| `FRAME_READY_SIG` | CameraAO → StorageAO (перехід `capturing` → `waiting_storage`) | `FrameEvt` | динамічна |
| `FRAME_SAVED_SIG` | StorageAO → CameraAO (завершення або відмова запису кадру) | `FrameSavedEvt` | динамічна |
| `FAULT_SIG` | StorageAO → ControllerAO (помилка збереження конфігурації або обслуговування сховища) | `FaultEvt` | динамічна |
| `CLI_CMD_REQ_SIG` | ConsoleAO → StorageAO (`Cli_PostStorageCmd`: команди `config`, `journal`, `photo`, `photos`, `seal`, `unseal`, `erase`) | `TextMsgEvt` | динамічна |
| `CLI_REPLY_SIG` | StorageAO → ConsoleAO (`CliService_ExecuteStorageCommand`) | `s_cliReplyEvt` | статична |
| `UART_RX_LINE_SIG` | USART1 RX ISR → ConsoleAO (`QACTIVE_POST_X_FROM_ISR`, запас 1 місце) | `s_uartRxEvt` | статична |
| `LOG_PRINT_SIG` | — (обробляється ConsoleAO: `DiagUART_Printf`) | `TextMsgEvt` | динамічна |

## Часові події (QTimeEvt)

| AO | Сигнал | Перше спрацювання / період | Запуск і зупинка |
|---|---|---|---|
| ImuAO | `IMU_TICK_SIG` | 5 мс / 5 мс | entry / exit `running` |
| ControllerAO | `CTRL_TICK_SIG` | 5 мс / 5 мс | entry / exit `operational` |
| CameraAO | `CAM_POLL_SIG` | 2 мс / 2 мс | entry / exit `idle` і `capturing` |
| CameraAO | `TIMEOUT_SIG` | 500 мс, одноразово | entry / exit `capturing` |
| CameraAO | `TIMEOUT_SIG` | 3000 мс, одноразово | entry / exit `waiting_storage` |
| StorageAO | `STORAGE_TICK_SIG` | 5 мс / 5 мс | entry / exit `idle` |
| StorageAO | `STORAGE_TICK_SIG` | 2 мс / 2 мс | entry / exit `writing_photo` |
| ConsoleAO | `TIMEOUT_SIG` | 5 мс / 5 мс | entry / exit `active` |
| LedAO | `LED_TICK_SIG` | 10 мс / 10 мс | entry / exit `running` |
| HealthAO | `HEALTH_TICK_SIG` | 100 мс / 100 мс | entry / exit `running` |

Часові події обслуговує `vApplicationTickHook()` (`QTIMEEVT_TICK_FROM_ISR`, `freertos_hooks.c`).

## Параметри динамічних подій

| Тип події | Поля (після `QEvt super`) | Створює | Отримує |
|---|---|---|---|
| `IncidentEvt` | `timestamp_ms`, `peak_mg`, `axis_mask` | ImuAO | ControllerAO, LedAO |
| `ConfigEvt` | `cfg` (`ConfigData_t`) | StorageAO | ImuAO |
| `FrameEvt` | `buf`, `len`, `incident_id` | CameraAO | StorageAO |
| `FrameSavedEvt` | `incident_id`, `status` | StorageAO | CameraAO |
| `FaultEvt` | `fault_code` | StorageAO | ControllerAO |
| `TextMsgEvt` | `text[96]` | `Cli_PostStorageCmd()` (контекст ConsoleAO) | StorageAO |

## Відкладення подій

CameraAO відкладає `CAPTURE_REQ_SIG` у `deferQueue` (4 елементи) у станах `capturing` і `waiting_storage` і повертає одну відкладену подію (`QActive_recall`) в `entry` стану `idle`.

## Таблиці «подія × стан»

«—» означає, що подію в стані не оброблено і її відкинуто (`Q_SUPER(&QHsm_top)`).

### ControllerAO

| Подія | `disarmed` | `armed` | `fault` |
|---|---|---|---|
| `CTRL_TICK_SIG` | `UserButton_Process()`; якщо натиснуто — `POST(self, BUTTON_PRESSED_SIG)` (обробляє суперстан `operational`) | те саме | — |
| `BUTTON_PRESSED_SIG` | `[ControllerAO_CanArm()]` → `armed`; інакше без дії | → `disarmed` | — |
| `INCIDENT_DETECTED_SIG` | — | `++activeIncidentId`, `POST(AO_Camera, CAPTURE_REQ_SIG)` | — |
| `FAULT_SIG` | `faultCode = fault_code`, `App_EnterFault()`, → `fault` (суперстан `operational`) | те саме | — |

### CameraAO

| Подія | `idle` | `capturing` | `waiting_storage` |
|---|---|---|---|
| `CAM_POLL_SIG` | `[DvpCapture_IsBusy]` → `DvpCapture_Process()` | `DvpCapture_Process()`; якщо кадр завершено з результатом OK і непорожній — `FRAME_READY_SIG` до StorageAO, → `waiting_storage`; якщо завершено інакше — → `idle`; якщо ще busy — без переходу | — |
| `CAPTURE_REQ_SIG` | `[DvpCapture_Start == OK]` → `capturing`; інакше без дії | `defer(deferQueue)` | `defer(deferQueue)` |
| `TIMEOUT_SIG` | — | → `idle` | → `idle` |
| `FRAME_SAVED_SIG` | — | — | → `idle` |

### StorageAO

| Подія | `idle` | `writing_photo` |
|---|---|---|
| `STORAGE_TICK_SIG` | `ServiceBackground()` | `ServiceBackground()`; якщо PhotoStore більше не `WRITING` — `FRAME_SAVED_SIG` до CameraAO (`OK` або `IO_ERROR`), → `idle` |
| `FRAME_READY_SIG` | `PhotoStore_BeginWrite()`; якщо OK і стан `WRITING` — `activeIncidentId = incident_id`, → `writing_photo`; інакше `FRAME_SAVED_SIG` зі статусом помилки до CameraAO | — |
| `CLI_CMD_REQ_SIG` | `CliService_ExecuteStorageCommand(text)` | `CliService_ExecuteStorageCommand(text)` |

`ServiceBackground()` у обох станах виконує: `ConfigService_Process`, `StorageMaintenance_Process`; при помилці збереження конфігурації або обслуговування сховища — `FAULT_SIG` до ControllerAO; при новій generation конфігурації — `PUBLISH(CONFIG_UPDATED_SIG)`; далі `IncidentJournal_Process`, `PhotoStore_Process`, `CliService_ProcessStorage`.

### Одностанові AO

| AO | Стан | Оброблювані сигнали | Ігноровані сигнали |
|---|---|---|---|
| ImuAO | `running` | `IMU_TICK_SIG`, `SYS_ARMED_SIG`, `SYS_DISARMED_SIG`, `SYS_FAULT_SIG`, `CONFIG_UPDATED_SIG` | решта |
| LedAO | `running` | `LED_TICK_SIG`, `SYS_ARMED_SIG`, `SYS_DISARMED_SIG`, `SYS_FAULT_SIG`, `INCIDENT_DETECTED_SIG` | решта |
| HealthAO | `running` | `HEALTH_TICK_SIG` | `SYS_ARMED_SIG`, `SYS_DISARMED_SIG` |
| ConsoleAO | `active` | `UART_RX_LINE_SIG`, `TIMEOUT_SIG`, `LOG_PRINT_SIG`, `CLI_REPLY_SIG` | решта |
