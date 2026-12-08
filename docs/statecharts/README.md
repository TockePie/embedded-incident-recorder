# Моделювання активних об'єктів QP/C

У каталозі зібрано діаграми й таблиці, що описують прошивку Incident Recorder після переходу на модель активних об'єктів (AO) QP/C поверх FreeRTOS. Усе побудовано за кодом `firmware/App/Src/ao/*.c`, `firmware/App/Inc/ao/ao_signals.h` і `firmware/Core/Src/main.c`. Імена станів і сигналів на діаграмах збігаються з іменами в коді.

| Документ | Зміст |
|---|---|
| `README.md` (цей файл) | склад AO, пріоритети, черги, стеки, пули подій, переривання, відповідність діаграм коду |
| [`events.md`](events.md) | таблиця подій, таблиці «подія × стан» для ControllerAO, CameraAO, StorageAO |
| [`mechanism-mapping.md`](mechanism-mapping.md) | заміна задач і механізмів синхронізації ЛР4 на AO і події |

## Діаграми

| Діаграма | Зображення | Джерело |
|---|---|---|
| Взаємодія AO | `img/ao_interaction.png` | `src/ao_interaction.dot` |
| ControllerAO: ієрархічна МС (`operational` ⊃ `disarmed`, `armed`; `fault`) | `img/controller_ao_statechart.png` | `src/controller_ao_statechart.mmd` |
| CameraAO: `idle`, `capturing`, `waiting_storage` | `img/camera_ao_statechart.png` | `src/camera_ao_statechart.mmd` |
| StorageAO: `idle`, `writing_photo` | `img/storage_ao_statechart.png` | `src/storage_ao_statechart.mmd` |
| ConsoleAO: стан `active`, у контексті системи | `img/console_ao_statechart.png` | `src/console_ao_statechart.dot` |
| ImuAO: стан `running`, у контексті системи | `img/imu_ao_statechart.png` | `src/imu_ao_statechart.dot` |
| LedAO: стан `running`, у контексті системи | `img/led_ao_statechart.png` | `src/led_ao_statechart.dot` |
| HealthAO: стан `running`, у контексті системи | `img/health_ao_statechart.png` | `src/health_ao_statechart.dot` |
| Послідовність: інцидент → фото → збереження кадру | `img/sequence_incident_photo.png` | `src/sequence_incident_photo.mmd` |
| Послідовність: перемикання DISARMED ↔ ARMED кнопкою | `img/sequence_arm_disarm.png` | `src/sequence_arm_disarm.mmd` |
| Послідовність: команда CLI до сховища | `img/sequence_cli_storage_command.png` | `src/sequence_cli_storage_command.mmd` |
| Послідовність: перехід у FAULT після помилки сховища | `img/sequence_fault_propagation.png` | `src/sequence_fault_propagation.mmd` |

Діаграми ConsoleAO, ImuAO, LedAO і HealthAO мають один стан. Їх показано разом з джерелами вхідних подій (ліворуч) і отримувачами та викликаними сервісами (праворуч), щоб видно було роль AO в системі.

### Нотація

- Стан — прямокутник із закругленими кутами; у тілі стану: `entry`, `exit` і внутрішні переходи `СИГНАЛ [умова] / дія`.
- Ромб — вибір гілки (`<<choice>>`), що відповідає умовам `if` в обробнику.
- Стрілка `СИГНАЛ [умова] / дія` між станами — перехід `Q_TRAN`; внутрішній перехід (`Q_HANDLED`) записано в тілі стану.
- «Ігноруються: …» — сигнали, які AO може отримати, але не обробляє: обробник повертає `Q_SUPER(&QHsm_top)`, подію відкинуто.
- `armX(СИГНАЛ, перше спрацювання, період)` — `QTimeEvt_armX`; `POST` — `QACTIVE_POST`; `PUBLISH` — `QACTIVE_PUBLISH`.
- На діаграмі взаємодії: суцільна стрілка — пряме надсилання, штрихова зелена — публікація, пунктирна фіолетова — переривання, хук тіку, опитування GPIO.
- Тік QP/C: `BSP_TICKS_PER_SEC` = 1000, `MS_TO_TICKS(n)` дорівнює n мс.

## Склад активних об'єктів

Параметри взято з `firmware/Core/Src/main.c` (`QActive_start`) і `ao_signals.h`. Пріоритет AO збігається з пріоритетом його задачі FreeRTOS (більше число — вищий пріоритет); `configMAX_PRIORITIES` = 8, `QF_MAX_ACTIVE` = 8.

| AO | Файл | Ім'я задачі | Пріоритет | Черга, подій | Стек, слів (байт) | Часові події | Підписки | Публікації | FR |
|---|---|---|---|---|---|---|---|---|---|
| ImuAO | `imu_ao.c` | ImuAO | 7 | 8 | 384 (1536) | `IMU_TICK_SIG` 5 мс | `SYS_ARMED_SIG`, `SYS_DISARMED_SIG`, `SYS_FAULT_SIG`, `CONFIG_UPDATED_SIG` | `INCIDENT_DETECTED_SIG` | FR-01, FR-04–FR-07 |
| StorageAO | `storage_ao.c` | StorageAO | 6 | 12 | 1024 (4096) | `STORAGE_TICK_SIG` 5 мс / 2 мс | — | `CONFIG_UPDATED_SIG` | FR-09–FR-14 |
| ControllerAO | `controller_ao.c` | ControllerAO | 5 | 10 | 384 (1536) | `CTRL_TICK_SIG` 5 мс | `INCIDENT_DETECTED_SIG` | `SYS_ARMED_SIG`, `SYS_DISARMED_SIG`, `SYS_FAULT_SIG` | FR-02, FR-03 |
| CameraAO | `camera_ao.c` | CameraAO | 4 | 6 | 384 (1536) | `CAM_POLL_SIG` 2 мс; `TIMEOUT_SIG` 500 мс / 3000 мс | — | — | FR-09 |
| ConsoleAO | `console_ao.c` | ConsoleAO | 3 | 12 | 1024 (4096) | `TIMEOUT_SIG` 5 мс | — | — | FR-11–FR-14 |
| LedAO | `led_ao.c` | LedAO | 2 | 6 | 256 (1024) | `LED_TICK_SIG` 10 мс | `SYS_DISARMED_SIG`, `SYS_ARMED_SIG`, `SYS_FAULT_SIG`, `INCIDENT_DETECTED_SIG` | — | FR-15 |
| HealthAO | `health_ao.c` | HealthAO | 1 | 6 | 384 (1536) | `HEALTH_TICK_SIG` 100 мс | `SYS_ARMED_SIG`, `SYS_DISARMED_SIG` | — | — |

Разом: черги 60 елементів (вказівники на події), стеки 3840 слів (15 360 Б). Черги, стеки та пули виділено статично в `main.c`; heap FreeRTOS для AO не використовується.

Стан ControllerAO визначає режим системи (`DISARMED`, `ARMED`, `FAULT`); решта AO отримують його публікацією `SYS_ARMED_SIG`, `SYS_DISARMED_SIG`, `SYS_FAULT_SIG`.

Ресурси та AO, що з ними працюють:

| Ресурс | AO | Що виконується в задачі AO |
|---|---|---|
| Зовнішня Flash W25Q64 (SPI2) | StorageAO | кроки сервісів конфігурації, журналу, фото і обслуговування сховища (`STORAGE_TICK_SIG`); команди CLI до сховища (`CLI_CMD_REQ_SIG`); запис кадру (`FRAME_READY_SIG`) |
| Камера OV7670 (DVP) | CameraAO | запуск і опитування захоплення кадру (`CAPTURE_REQ_SIG`, `CAM_POLL_SIG`) |
| Командний інтерфейс USART1 і діагностичний вивід USART2 | ConsoleAO | `CliService_Process()` (`UART_RX_LINE_SIG`, `TIMEOUT_SIG`, `CLI_REPLY_SIG`), `DiagUART_Printf()` (`LOG_PRINT_SIG`) |
| Світлодіоди | LedAO | `LedService_Update()` за `LED_TICK_SIG` |
| MPU-6050 (I2C1) | ImuAO | `ImuService_RunOnce()` за `IMU_TICK_SIG` |

### Пули динамічних подій

Пули зареєстровано в `main.c` у порядку зростання розміру блоку; `Q_NEW` бере блок із першого пулу, в який вміщується подія.

| Пул | Тип елемента (визначає розмір блоку) | Блоків |
|---|---|---|
| 1 | `IncidentEvt` | 12 |
| 2 | `ConfigEvt` | 8 |
| 3 | `TextMsgEvt` | 16 |

Динамічні події: `IncidentEvt`, `ConfigEvt`, `FrameEvt`, `FrameSavedEvt`, `FaultEvt`, `TextMsgEvt` (опис полів у [`events.md`](events.md)). Таблиця підписників: `QSubscrList s_subscrSto[MAX_PUB_SIG]`.

### Переривання

| Джерело | Пріоритет NVIC | Взаємодія з QP/C |
|---|---|---|
| SysTick → `vApplicationTickHook()` | рівень ядра FreeRTOS | `QTIMEEVT_TICK_FROM_ISR()` обслуговує часові події всіх AO |
| USART1 → `HAL_UART_RxCpltCallback()` | 7 | `QACTIVE_POST_X_FROM_ISR(AO_Console, UART_RX_LINE_SIG)` після кожного прийнятого байта, окрім режимів обслуговування й експорту журналу |
| EXTI15_10 (HREF/VSYNC камери) | 6 | драйвер камери, події QP не надсилає |
| DMA1_Stream2, DMA2_Stream4 | 5 | драйвери камери, події QP не надсилають |
| USART2 | 7 | HAL, події QP не надсилає |

`configLIBRARY_MAX_SYSCALL_INTERRUPT_PRIORITY` = 5: з обробників з числовим пріоритетом не меншим за 5 дозволено викликати лише `...FromISR`-варіанти API.

## Відповідність діаграм коду

| AO | Файл | Стан на діаграмі → функція-обробник |
|---|---|---|
| ControllerAO | `controller_ao.c` | `operational` → `ControllerAO_operational` (суперстан); `disarmed` → `ControllerAO_disarmed`; `armed` → `ControllerAO_armed`; `fault` → `ControllerAO_fault` |
| CameraAO | `camera_ao.c` | `idle` → `CameraAO_idle`; `capturing` → `CameraAO_capturing`; `waiting_storage` → `CameraAO_waiting_storage` |
| StorageAO | `storage_ao.c` | `idle` → `StorageAO_idle`; `writing_photo` → `StorageAO_writing_photo` |
| ConsoleAO | `console_ao.c` | `active` → `ConsoleAO_active` |
| ImuAO | `imu_ao.c` | `running` → `ImuAO_running` |
| LedAO | `led_ao.c` | `running` → `LedAO_running` |
| HealthAO | `health_ao.c` | `running` → `HealthAO_running` |

Початковий псевдостан кожної діаграми відповідає функції `<Тип>AO_initial`. Умови на переходах відповідають умовам `if` в обробниках станів.

## Характеристики моделі

| Показник | Значення |
|---|---|
| Взаємодіючі машини станів | 7 |
| Ієрархічні машини | 1 (ControllerAO: суперстан `operational` з підстанами `disarmed`, `armed`) |
| Машини з двома і більше станами | 3 (ControllerAO — 4 стани, CameraAO — 3, StorageAO — 2) |
| Публікованих сигналів | 5 (`SYS_ARMED_SIG`, `SYS_DISARMED_SIG`, `SYS_FAULT_SIG`, `INCIDENT_DETECTED_SIG`, `CONFIG_UPDATED_SIG`) |

## Збірка зображень і перевірка

```bash
# потрібні: mmdc (Mermaid CLI) і dot (Graphviz)
./scripts/render_diagrams.sh
# якщо mmdc не знаходить браузер:
PUPPETEER_CONFIG=/шлях/до/puppeteer.json ./scripts/render_diagrams.sh

# стани й сигнали діаграм відповідають коду AO
python3 scripts/check_statecharts.py
```

`check_statecharts.py` порівнює для кожного AO множину станів діаграми з обробниками `static QState <Тип>AO_<стан>()`, перевіряє, що кожен сигнал `*_SIG`, використаний у коді AO, є на діаграмі, і що всі сигнали всіх діаграм оголошено в `ao_signals.h`.
