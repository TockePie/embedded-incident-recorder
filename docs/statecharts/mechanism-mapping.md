# Заміна механізмів ЛР4 на модель активних об'єктів (ЛР5)

У ЛР4 прикладну програму було розбито на задачі FreeRTOS (`firmware/App/Src/app/rtos_tasks.c`, тег `lab4`), які розділяють ресурси через м'ютекси та сповіщення задач (`rtos_sync.c`). У ЛР5 кожна задача стала активним об'єктом QP/C з власною чергою подій і машиною станів; ядро FreeRTOS те саме, `configTICK_RATE_HZ` = 1000 в обох версіях, `configMAX_PRIORITIES` дорівнює 8 (у ЛР4 — 6).

## Задачі ЛР4 → активні об'єкти

| Задача ЛР4 | Пріоритет | Стек, слів | Запуск і очікування | → | AO ЛР5 | Пріоритет | Стек, слів | Черга, подій | Запуск і очікування |
|---|---|---|---|---|---|---|---|---|---|
| ImuTask | 5 | 512 | період 5 мс, `vTaskDelayUntil` | → | ImuAO | 7 | 384 | 8 | періодична `IMU_TICK_SIG` 5 мс |
| ControlTask (кнопка і менеджер станів) | 4 | 256 | період 5 мс, `vTaskDelayUntil` | → | ControllerAO | 5 | 384 | 10 | періодична `CTRL_TICK_SIG` 5 мс |
| StorageTask | 3 | 512 | період 5 мс, `vTaskDelayUntil` | → | StorageAO | 6 | 1024 | 12 | періодична `STORAGE_TICK_SIG` 5 мс (2 мс під час запису кадру) |
| CameraTask | 2 | 512 | період 2 мс, `vTaskDelayUntil` | → | CameraAO | 4 | 384 | 6 | періодична `CAM_POLL_SIG` 2 мс |
| CliTask | 2 | 1024 | `ulTaskNotifyTake` з ISR USART1 RX і таймаут 5 мс | → | ConsoleAO | 3 | 1024 | 12 | подія `UART_RX_LINE_SIG` з ISR і періодична `TIMEOUT_SIG` 5 мс |
| LedTask | 1 | 256 | період 10 мс, `vTaskDelayUntil` | → | LedAO | 2 | 256 | 6 | періодична `LED_TICK_SIG` 10 мс |
| HealthTask | 1 | 256 | період 100 мс, `vTaskDelayUntil` | → | HealthAO | 1 | 384 | 6 | періодична `HEALTH_TICK_SIG` 100 мс |

Задачі ЛР4 створювались через `xTaskCreate` (стеки з heap FreeRTOS); черги, стеки й пули AO ЛР5 — статичні масиви в `main.c`.

## Механізми ЛР4 → механізми ЛР5

| Механізм ЛР4 | Призначення в ЛР4 | Механізм ЛР5 |
|---|---|---|
| `vTaskDelayUntil` у циклі задачі | строгий період 5 / 2 / 10 / 100 мс | періодична часова подія `QTimeEvt_armX(…, період)`, що запускається в `entry` і зупиняється в `exit` стану |
| `ulTaskNotifyTake` + `vTaskNotifyGiveFromISR` (`RtosSync_WaitCliEvent`, `RtosSync_NotifyCliFromISR`) | пробудження CliTask після байта з USART1 | `QACTIVE_POST_X_FROM_ISR(AO_Console, &s_uartRxEvt, …)` у `HAL_UART_RxCpltCallback`; статична подія `UART_RX_LINE_SIG`; кільцевий буфер RX залишився |
| Очікування сповіщення з таймаутом 5 мс (`RtosSync_WaitCliEvent(5)`) | фонове обслуговування CLI | періодична `TIMEOUT_SIG` 5 мс у ConsoleAO |
| Рекурсивний м'ютекс `s_flash_mutex` (StorageTask, CliTask, ImuTask) | захист SPI2 і Flash W25Q64 | доступ до W25Q64 виконують кроки StorageAO: `STORAGE_TICK_SIG` (сервіси конфігурації, журналу, фото, обслуговування) і `CLI_CMD_REQ_SIG` (команди CLI до сховища); CameraAO передає кадр подією `FRAME_READY_SIG` |
| Рекурсивний м'ютекс `s_state_mutex` (ControlTask, LedTask, CliTask, ImuTask) | спільний стан системи | стан належить ControllerAO (`currentState`); ImuAO і LedAO отримують його публікаціями `SYS_ARMED_SIG`, `SYS_DISARMED_SIG`, `SYS_FAULT_SIG` і зберігають у власних полях (`isArmed`, `sysState`) |
| Рекурсивний м'ютекс `s_uart_mutex` | серіалізація діагностичного виводу USART2 | ConsoleAO має обробник `LOG_PRINT_SIG` (`DiagUART_Printf`) |
| Виклик кроків `App_StepImu`, `App_StepButton` / `App_StepStateManager`, `App_StepStorage`, `App_StepCamera`, `App_StepCli`, `LedService_Update`, `App_StepHealthMonitor` у циклах задач | робота кожної задачі за періодом | обробники відповідних тікових подій AO: `IMU_TICK_SIG`, `CTRL_TICK_SIG` (разом з `BUTTON_PRESSED_SIG`), `STORAGE_TICK_SIG`, `CAM_POLL_SIG`, `TIMEOUT_SIG` / `UART_RX_LINE_SIG`, `LED_TICK_SIG`, `HEALTH_TICK_SIG` |
| Глобальний стан і прапорці режиму між задачами | режим роботи, ARMED / DISARMED / FAULT | стани машини станів ControllerAO: `disarmed`, `armed`, `fault` |
| Фонові кроки захоплення і збереження кадру в задачах | фотографування при інциденті | ланцюжок подій `INCIDENT_DETECTED_SIG` → `CAPTURE_REQ_SIG` → `FRAME_READY_SIG` → `FRAME_SAVED_SIG`; стани CameraAO (`idle`, `capturing`, `waiting_storage`) і StorageAO (`idle`, `writing_photo`) |
| `vApplicationTickHook` / SysTick FreeRTOS | відлік часу | `vApplicationTickHook()` викликає `QTIMEEVT_TICK_FROM_ISR()` |

## Взаємодія AO між собою

Дані між AO передаються лише в параметрах подій (див. [`events.md`](events.md)); діаграма взаємодії — `img/ao_interaction.png`.
