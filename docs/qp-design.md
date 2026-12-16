# Архітектура QP/C поверх FreeRTOS (`embedded-incident-recorder`)

## 1. Загальна характеристика

Прошивка побудована на базі фреймворку **QP/C 8.1.6** поверх ядра **FreeRTOS** (порт `Middlewares/qpc/ports/freertos`, вбудовані ядра `QV`/`QK`/`QXK` не використовуються). Уся пам'ять активних об'єктів (TCB задач, черги подій, стеки, пули подій і таблиця підписників) виділяється **статично** (`configSUPPORT_STATIC_ALLOCATION = 1`).

## 2. Активні об'єкти та пріоритети

У QP/C більше число означає вищий пріоритет (задача `IDLE` FreeRTOS має пріоритет `0`).

| Пріоритет | Активний об'єкт | Файл              | Черга (слотів) | Стек (слів / байт) |               Таймери `QTimeEvt`               | Призначення та обґрунтування пріоритету                                                                                                           |
| :-------: | :-------------- | :---------------- | :------------: | :----------------: | :--------------------------------------------: | :------------------------------------------------------------------------------------------------------------------------------------------------ |
|   **7**   | `ImuAO`         | `imu_ao.c`        |       24       |     384 / 1536     |                `tickEvt` (5 мс)                | Опитування MPU-6050 та детекція інцидентів (`FR-02`: джитер $\le 1$ мс). Найвищий пріоритет виключає витіснення повільними операціями Flash/UART. |
|   **6**   | `StorageAO`     | `storage_ao.c`    |       32       |    1024 / 4096     |               `tickEvt` (2–5 мс)               | Монопольний власник шини `SPI2` та пам'яті `W25Q64`. Пріоритет вищий за всіх клієнтів Flash запобігає інверсії пріоритетів.                       |
|   **5**   | `ControllerAO`  | `controller_ao.c` |       24       |     384 / 1536     |                `tickEvt` (5 мс)                | Ієрархічний скінченний автомат (HSM) режимів роботи (`operational`: `disarmed`/`armed`, та `fault`). Швидка реакція на кнопку (`FR-04`).          |
|   **4**   | `CameraAO`      | `camera_ao.c`     |       48       |     384 / 1536     | `pollEvt` (2 мс), `timeoutEvt` (500 / 3000 мс) | Захоплення кадрів камери OV7670 по DVP/DMA після інциденту; нижчий за `ControllerAO` та `ImuAO`, щоб не затримувати детекцію нових подій.         |
|   **3**   | `ConsoleAO`     | `console_ao.c`    |       32       |    1024 / 4096     |                `pollEvt` (5 мс)                | Власник командного інтерфейсу `USART1` (`115200 8-N-1`, `FR-09` відповідь $\le 100$ мс).                                                          |
|   **2**   | `LedAO`         | `led_ao.c`        |       16       |     256 / 1024     |               `tickEvt` (10 мс)                | Світлодіодна індикація станів системи та спалахів при інцидентах (`FR-08`).                                                                       |
|   **1**   | `HealthAO`      | `health_ao.c`     |       16       |     384 / 1536     |               `tickEvt` (100 мс)               | Фоновий моніторинг здоров'я підсистем та аварійних політик.                                                                                       |

## 3. Сигнали та пули подій

### 3.1 Публіковані сигнали (`QACTIVE_PUBLISH`, `< MAX_PUB_SIG`)

- `SYS_DISARMED_SIG` - перехід системи в режим `DISARMED` (підписники: `LedAO`, `ImuAO`, `StorageAO`).
- `SYS_ARMED_SIG` - перехід системи в режим `ARMED` (підписники: `LedAO`, `ImuAO`, `StorageAO`).
- `SYS_FAULT_SIG` - перехід системи в аварійний стан `FAULT` (підписники: `LedAO`, `ImuAO`, `StorageAO`).
- `INCIDENT_DETECTED_SIG` (`IncidentEvt`) - виявлено інцидент за даними IMU (публікує `ImuAO`; підписники: `ControllerAO`, `StorageAO`, `LedAO`).

### 3.2 Сигнали прямого надсилання (`QACTIVE_POST` / `QACTIVE_POST_X_FROM_ISR`)

- **Керування та сенсори:** `BUTTON_PRESSED_SIG`, `CAPTURE_REQ_SIG`, `FAULT_SIG` (`FaultEvt`), `CONFIG_UPDATED_SIG` (`ConfigEvt`).
- **Zero-copy передача кадру:** `FRAME_READY_SIG` (`FrameEvt`: вказівник `buf`, довжина `len`, `incident_id`) від `CameraAO` до `StorageAO`; `FRAME_SAVED_SIG` від `StorageAO` до `CameraAO`.
- **Делегування CLI до Flash:** `CLI_CMD_REQ_SIG` (`TextMsgEvt`) від `ConsoleAO` до `StorageAO`; `CLI_REPLY_SIG` від `StorageAO` до `ConsoleAO`; `LOG_PRINT_SIG` (`TextMsgEvt`) до `ConsoleAO`.
- **Внутрішні сигнали:** `UART_RX_LINE_SIG`, `CTRL_TICK_SIG`, `IMU_TICK_SIG`, `CAM_POLL_SIG`, `STORAGE_TICK_SIG`, `LED_TICK_SIG`, `HEALTH_TICK_SIG`, `TIMEOUT_SIG`.

### 3.3 Статичні пули подій (`QF_poolInit`)

1. `s_smallPoolSto[12]` - блоки під `IncidentEvt`.
2. `s_mediumPoolSto[8]` - блоки під `ConfigEvt`.
3. `s_largePoolSto[16]` - блоки під `TextMsgEvt`.

## 4. Власники ресурсів замість м'ютексів

1. **`StorageAO` - власник `SPI2` та `W25Q64`:**
   - М'ютекси шини та Flash із ЛР4 повністю видалено.
   - CLI-команди, що звертаються до W25Q64 (`config`, `journal`, `photos`, `photo`, `seal`, `unseal`, `erase`), пересилаються з `ConsoleAO` подією `CLI_CMD_REQ_SIG` у чергу `StorageAO`, де виконуються послідовно в RTC-кроках.
2. **Zero-copy володіння буфером кадру (`CameraAO` ↔ `StorageAO`):**
   - Після завершення DVP-захоплення `CameraAO` передає вказівник на статичний буфер у `FRAME_READY_SIG` і переходить у стан `waiting_storage`.
   - Поки буфер належить `StorageAO`, нові запити `CAPTURE_REQ_SIG` відкладаються через `QActive_defer(&me->super, &me->deferQueue, e)` і відновлюються через `QActive_recall()` при поверненні в `idle` після `FRAME_SAVED_SIG`.
3. **`ConsoleAO` - власник `USART1` CLI:**
   - Прийом байтів у `HAL_UART_RxCpltCallback()` використовує `QACTIVE_POST_X_FROM_ISR(..., margin=8U, ...)` для захисту черги `ConsoleAO` від переповнення під час пакетного вводу.

## 5. Перевірка дотримання принципів QP/C та задокументовані винятки

- У файлах активних об'єктів (`firmware/App/Src/ao/*.c`) відсутні виклики FreeRTOS (`xSemaphore`, `xQueue`, `vTaskDelay`, `TaskNotify`, `EventGroup`, `xTimer`) та `HAL_Delay()`.
- **Задокументовані винятки:**
  1. `W25Q64_WaitWhileBusy()` (`w25q64.c:312`) містить `HAL_Delay(1U)` для очікування завершення апаратного циклу запису/стирання сторінки Flash у драйвері з ЛР2–ЛР4; виклики ізольовані всередині монопольного власника `StorageAO`.
  2. Успадковані сервіси (`imu_service.c`, `incident_journal.c`, `photo_store.c`, `photo_capture_service.c`, `health_monitor.c`) виводять діагностику в `USART2` через `DiagUART_Printf()`, тоді як користувацький CLI (`USART1`) обслуговується виключно через `ConsoleAO`.
  3. Скалярна змінна `s_ao_state` (`volatile AppState_t`) оновлюється єдиним письменником (`ControllerAO` через `App_SetState()`) і читається через `App_GetState()` для синхронної перевірки режиму `DISARMED`/`ARMED` у `ConsoleAO` та `HealthAO`.
