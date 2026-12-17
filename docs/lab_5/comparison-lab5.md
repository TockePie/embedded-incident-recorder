# Звіт до лабораторної роботи №5 — Архітектура активних об'єктів QP/C (`STM32F411RE`)

- **Платформа / ядро:** `STM32F411RE` (`Cortex-M4`, `100 МГц`, системний тік `1000 Гц`)
- **Гілка / контекст стенду:** `feature/lab5-qpc` (`embedded-incident-recorder`, профіль `CARGO` / перевірка перемикання у `SITE`, `sealed=0`, `generation=17`)
- **Склад активних об'єктів та задач (`rtos tasks`):** `ImuAO` (`prio=7`), `StorageAO` (`prio=6`), `ControllerAO` (`prio=5`), `CameraAO` (`prio=4`), `ConsoleAO` (`prio=3`), `LedAO` (`prio=2`), `HealthAO` (`prio=1`), `Tmr Svc` (`prio=2`), `IDLE` (`prio=0`)

---

## 1. Порівняльна таблиця архітектур (ЛР3 — Super loop, ЛР4 — FreeRTOS, ЛР5 — QP/C)

| Метрика / Параметр | Super loop (ЛР3) | FreeRTOS (ЛР4) | QP/C (ЛР5) — фактичні вимірювання |
| :--- | :--- | :--- | :--- |
| **Модель виконання** | Цикл опитування (super loop) | Витісняючі задачі + черги + м'ютекси | Активні об'єкти (AO), події, RTC-кроки, ізоляція ресурсів без м'ютексів |
| **Середнє виміряне навантаження** | `48,1%` (`S1`) / `49,2%` (`S2`) / `50,2%` (`S3a`) / `49,7%` (`S3b`) | `33,3%` (`S1_clean_2`) / `32,6%` (`S2_run_2`) / `32,1%` (`S3a_run_2`) / `32,3%` (`S3b`) | `ImuAO`: `32,0%–32,2%` (`StorageAO` `0,8–1,0%`, `CameraAO` `0,8%`, `ConsoleAO`/`ControllerAO` ~`0,3%`, `LedAO` `0,1%`) |
| **Максимальне виміряне навантаження** | `57,8%` (`S1`) / `68,3%` (`S2`) / `69,5%` (`S3a–S3b`) | `39,5%` (`S1_clean_2`–`S3b`) | Контролюється за профілем задач та чергами/пулами (`missed=0` по `imu_sample` у всіх прогонах) |
| **Вільний CPU (`IDLE`)** | не вимірювалося окремо | `63,0%` (`S1`) / `63,9%` (`S2`) / `64,6%` (`S3a`) / `64,3%` (`S3b`) | `64,8%` (`S1`, `s1_idle.log`) / `65,1%` (`S2`, `s2_nominal.log`) / `65,0%` (`S3`, `s3_worst.log`) |
| **Період вибірки `IMU` (`5 мс`)** | цикл опитування (`avg` `49–52` мкс, `max` до `101 056` мкс) | витісняюча `ImuTask` (`prio=5`) | `avg=4999 мкс` (`S1–S3`, `edge_uart_flood`, `edge_endurance`), `S3` `4982..5017 мкс` |
| **Джитер `IMU` (`S3` / `edge_uart_flood`)** | не вимірювалося окремо | не вимірювалося окремо | `-18..+17 мкс` (`S3`, `n=63904`) / `-564..+565 мкс` (`edge_uart_flood`) |
| **Втрачені вибірки `IMU` (`missed`) та DWT** | не вимірювалося окремо | не вимірювалося окремо | `missed=0`, `dwt_anomalies=0` у всіх прогонах |
| **Джитер `button` max** | `11 746` мкс (`S1`) / `96 323` мкс (`S2`) / `96 342` мкс (`S3a–S3b`) | `6 070` мкс (`S1–S2`) / `18 937` мкс (`S3a–S3b`) | `ControllerAO` (`prio=5`), опитування кожні `5 мс`, антибрязкіт `30 мс` (`PC13`) |
| **Затримка переходу стану по кнопці** | ≈`136` мс (оцінка в `S3a`) | потребує Saleae | `12–14 мкс` (`button_press -> state_change` у `metrics events`, `dropped=0`) |
| **Пропуски періодичних задач (`missed`)** | `button`/`state_manager`/`config`/`journal`: `3` (`S1`), `102` (`S2`), `248` (`S3a`), `254` (`S3b`) | `button`/`state_manager`/`config`/`journal`: `1` (`S1`), `1` (`S2`), `7` (`S3a–S3b`); `cli`: `2` / `8` | `imu_sample`: `missed=0` у всіх прогонах; `scheduler_missed` (`config`/`journal`) зафіксовано лише у `edge_endurance` (`13`) та окремих зрізах (`2–3`) |
| **Втрати подій черги (`events dropped`)** | `0` (`S1`), `9` (`S2`), `417` (`S3a`–`S3b`) | `0` (`queued=5` у `S1`, `0` у `S2`, `12` у `S3a`) | `dropped=0` у всіх злитих зрізах `metrics events` (`queued=0..8`) |
| **Втрати UART (`rx_overflow` / `tx_drop`)** | `0` / `0` (у базовому профілі) | `0` / `0` (`S3b_transfer_2.log`) | `0` / `0` (`tx_queue_overflow=0`, `ConsoleAO` `queue_free` до `8` у `edge_uart_flood`) |
| **Вартість системного тіку (`1000 Гц`)** | `0` (відсутній системний тік ОС) | `avg 273` цикли (`overhead_ppm=2730`, `0,273%`) | `avg 909` цикли (`9,09 мкс`, `overhead_ppm=9090` без урахування входу/виходу з винятку) |
| **Вартість перемикання контексту / задач** | — | траса `256` переходів (`SWITCH_IN`, `dropped=1` у `S3a_run_2.log`) | `gap_avg=299–330` тактів (`~3,0–3,3 мкс`), буфер трасування `256` записів |
| **Внутрішня Flash (`used / capacity`)** | `131 852 / 524 288` Б (`25,1%`) | `117 696 / 524 288` Б (`22,4%`) | `121 424 / 524 288` Б (`402 864` Б вільно) |
| **Статична RAM (`.data` + `.bss`)** | `73 448 / 131 072` Б (`56,0%`) | `109 512 / 131 072` Б (`83,6%`) | `98 968 / 131 072` Б (`data=120`, `bss=98 844`, вільно `32 104` Б) |
| **Пік стека `MSP` (`1024` Б)** | `1024 / 1024` Б (`paint=FAIL`) | `720 / 1024` Б (`free=304` Б, `paint=VALID`) | `768 / 1024` Б (`free_watermark=256` Б, `paint=VALID`) |
| **Стеки задач / АО та купа (`heap`)** | купа C (`_sbrk`): `0` Б | heap ОС: `32 768` Б у `.bss` (`used_peak=16 392` Б); стеки задач: `4 328 / 15 360` Б | купа C (`_sbrk`): `0` Б (`sbrk_calls=0`); OS heap `32 768` Б у `.bss` (`free=0`, `used_peak=32 768` Б); `StorageAO` пік до `1880/4096` Б, `ConsoleAO` до `1684/4096` Б |
| **Робота зі спільними ресурсами** | Глобальні прапорці | М'ютекси / семафори (`flash` `hold_max` `19 377` мкс, `LOCK_WAIT` до `17 226` мкс у `S3a`) | Ізоляція у власному АО (`StorageAO` — Flash, `ConsoleAO` — CLI); `rtos locks` `holds=0` |

### Зведена таблиця апаратних перевірок ЛР5 (`logs/*.log`)

| Лог / Сценарій | Режим / Умови | Ключовий результат |
| :--- | :--- | :--- |
| `s1_idle.log` | Простій стенда | `IDLE=64.8%`, `ImuAO=32.1%`, `imu_sample avg=4999 мкс`, `missed=0`, UART помилок `0` |
| `s2_nominal.log` | Номінальний режим і діагностика | `IDLE=65.1%`, `ImuAO=32.0%`, `missed=0`, пули `small=12/medium=8/large=15` стабільні |
| `s3_worst.log` | Навантаження + `metrics events` | `IDLE=65.0%`, `ImuAO=32.2%`, період `4982..5017 мкс` (`avg=4999 мкс`), `missed=0`, `dwt_anomalies=0` |
| `edge_uart_flood.log` | Швидкий потік команд по UART | `queue_free` до `8/31`, `rx_overflow=0`, `tx_drop=0`, джитер `-564..+565 мкс`, `missed=0` |
| `edge_endurance.log` | Тривалий прогін (`uptime_ms=407617`) | `IDLE=65.0%`, `ImuAO=32.2%`, `imu_sample n=86049`, `missed=0`, `dwt_anomalies=0` |
| `qpc_events_burst.log` | Пакетні запити + `rtos cost` | `TICK avg=909` тактів (`overhead_ppm=9090`), `SWITCH gap_avg=299` тактів, `missed=0` |
| `qpc_device_check.log` | `photo status`, `photo selftest`, `config` | `storage=READY`, `camera=READY`, `photo selftest=PASS`, `StorageAO` стек `1880/4096` Б |
| `qpc_armed_trace.log` / `qpc_button_toggle.log` / `qpc_double_toggle_qstat.log` / `qpc_trace_extended.log` | Переходи кнопки `DISARMED <-> ARMED` | Затримка `button_press -> state_change` `12–13 мкс`, `dropped=0`, `rtos locks holds=0` |
| `qpc_armed_state_check.log` | Перевірка станів, фото та пам'яті | `generation=16`, `save=OK`, `memory test` (`layout=PASS`, `stack_paint=PASS`, `heap_accounting=PASS`) |
| `qpc_full_cycle.log` / `qpc_trace_pages.log` | Подвійний цикл перемикань і дамп трасування | Два переходи за `12` і `13 мкс` (`dropped=0`), буфер трасування на `256` записів |
| `qpc_status_sync_fix.log` | Перевірка синхронізації після коміту `3babaa3` | `status` коректно показує `ARMED` і `DISARMED`, затримки `12–13 мкс`, `dropped=0` |
| `qpc_armed_config_lock.log` | Редагування конфігу в `ARMED` та `DISARMED` | У `ARMED` `config cargo shock 2500` відхилено (`ERR`), у `DISARMED` запущено збереження (`save=IN_PROGRESS` -> `complete`) |
| `qpc_diag_and_armed_ops.log` | `rtos stacks|heap|cost`, `memory test`, `ARMED` ops | `memory test result=0x00000007`, `journal 5` доступний у `ARMED`, `photos 5` заблоковано (`ERR`) |
| `qpc_armed_incident_trigger.log` | Спрацювання `SHOCK` у профілі `CARGO` (`ARMED`) | Записано `SHOCK` `id=27..29` (`value=3862..5421`, поріг `2500`), `events queued=8 dropped=0` |
| `qpc_security_seal_guard.log` | Спроби `seal`, `config`, `erase`, `unseal` у `ARMED` | Усі операції коректно відхилено (`allowed only in DISARMED`), `events queued=2 dropped=0` |
| `qpc_disarmed_seal_cycle.log` | Виклик `seal` у стані `DISARMED` | Зафіксовано аварійний збій `FATAL QP/C error in qf_port:630` із перезапуском системи |
| `qpc_site_profile_check.log` | Перехід на `config mode site` і повторна зміна | Запуск збереження (`save=IN_PROGRESS`), блокування паралельної зміни (`already in progress`), `dropped=0` |

---

## 2. Детальний опис виконаних сценаріїв та вимірювань

### 2.1. Базові сценарії (`S1`, `S2`, `S3` — п. 9.1 методички)

1. **`S1` — Простій (`logs/s1_idle.log`):**
  - **Умови:** система запущена, активних інтенсивних операцій та потоку команд немає.
  - **Результати:** `IDLE=64.8%`, `ImuAO=32.1%`, `StorageAO=0.9%`, `CameraAO=0.8%`, `ConsoleAO=0.3%`, `ControllerAO=0.3%`, `LedAO=0.1%`. Період `imu_sample` — `avg=4999 мкс`, `missed=0`, `dwt_anomalies=0`. Помилки UART (`rx_overflow`, `tx_drop`, `tx_queue_overflow`) — `0`.
2. **`S2` — Номінальний режим (`logs/s2_nominal.log`):**
  - **Умови:** штатна робота стенда та регулярні запити діагностики/журналу.
  - **Результати:** `IDLE=65.1%`, `ImuAO=32.0%`, `imu_sample` — `avg=4999 мкс`, `missed=0`, `dwt_anomalies=0`. Черги та пули подій (`small=12`, `medium=8`, `large=15`) без вичерпання; `FLASH=121 424` Б, статична `RAM=98 968` Б.
3. **`S3` — Найгірший режим під навантаженням (`logs/s3_worst.log` + `metrics events`):**
  - **Умови:** активне навантаження на стенді, звернення до журналу/метрик/пам'яті та злив черги подій `metrics events` по завершенні.
  - **Результати (`uptime_ms=297112`):** `IDLE=65.0%`, `ImuAO=32.2%` (`9 794 184 972` тактів), `StorageAO=1.0%`, `CameraAO=0.8%`. Період `imu_sample` (`n=63904`): `min=4982 мкс`, `avg=4999 мкс`, `max=5017 мкс`, джитер `-18..+17 мкс`, `missed=0`, `dwt_anomalies=0`. Пік стека `StorageAO` — `1848` Б, `ConsoleAO` — `1680` Б, `MSP` — `768` Б (`free_watermark=256` Б).

### 2.2. Сценарії пошуку меж (`edge_uart_flood`, `edge_endurance` — п. 9.1 методички)

1. **Потік команд по UART (`logs/edge_uart_flood.log`):**
  - **Умови:** послідовна швидка подача команд (`status`, `qstat`, `rtos tasks`, `metrics`, `journal 5`, повторні `status`/`qstat`) без пауз із подальшим повним знімком.
  - **Результати (`uptime_ms=369788`):** вільні слоти черги `ConsoleAO` просідали до `queue_free=8` (із `31`), але `rx_overflow=0`, `tx_drop=0`, `tx_queue_overflow=0`, `tx_start_error=0`, `rx_restart_error=0`. Діапазон `imu_sample` розширився до `4436..5565 мкс` (джитер `-564..+565 мкс`), середнє збереглося на рівні `4999 мкс`, `missed=0`.
2. **Тривала робота (`logs/edge_endurance.log`):**
  - **Умови:** тривалий безперервний прогін стенда (`uptime_ms=407617`, понад `6.7 хв`) через серію базових і граничних тестів.
  - **Результати:** `IDLE=65.0%`, `ImuAO=32.2%`, `imu_sample` (`n=86049`): `avg=4999 мкс`, `missed=0`, `dwt_anomalies=0`. Лічильники `config` і `journal` дійшли до `85403` (`missed=13`). Стек `ConsoleAO` зріс лише до `1684` Б (`603/1024` слів вільно), `StorageAO` — `1848` Б, `FLASH` і статична `RAM` без змін.

### 2.3. Специфічні сценарії та перевірки QP/C (п. 9.2–9.3 методички)

1. **Серія запитів і події метрик (`logs/qpc_events_burst.log`):**
  - **Умови:** пакетна перевірка `status`, `qstat`, `metrics`, `metrics imu`, `rtos cost`, `journal 5`, знімок стану та злиття `metrics events`.
  - **Результати (`uptime_ms=526367`):** `TICK` `n=541906` (`avg=909` тактів, `overhead_ppm=9090`), `SWITCH` `n=1035577` (`gap_avg=299` тактів). `imu_sample` (`n=109637`): `avg=4999 мкс`, джитер `-564..+565 мкс`, `missed=0`, `dwt_anomalies=0`.
2. **Перевірка периферії, сховища та конфігурації (`logs/qpc_device_check.log`):**
  - **Умови:** запуск `photo status`, `photo selftest`, `config` та повного 10-командного знімка.
  - **Результати (`uptime_ms=567283`):** `photo status` показав `storage=READY` (`scanned=1839`, `occupied=90`, `free=1830`, `photos=9`, `io_errors=0`), `camera=READY` (`160x120`, `frame_bytes=38400`), лічильники помилок/дропів фото — `0`. `photo selftest` пройшов зі статусом `PASS`. Пік стека `StorageAO` склав `1880/4096` Б (`free_min_words=554`).
3. **Керування станами та АО-ізоляція (перевірка за кодом і подіями):**
  - `ControllerAO` (`prio=5`) опитує кнопку кожні `5 мс` (`CTRL_TICK_SIG` -> `UserButton_Process`, антибрязкіт `30 мс` на `PC13`, активний рівень `HIGH`) та перемикає стани `DISARMED <-> ARMED` із публікацією `SYS_ARMED_SIG` / `SYS_DISARMED_SIG` (`12–14 мкс` між `button_press` і `state_change` у `metrics events`).
  - Доступ до зовнішньої Flash `W25Q64` та журналу/фото інкапсульований у `StorageAO`, що усуває потребу у блокуючих м'ютексах для шини даних між задачами та запобігає класичній інверсії пріоритетів на спільних м'ютексах (на відміну від FreeRTOS у ЛР4, де зафіксовано `LOCK_WAIT` по `flash` до `17 226` мкс при `hold_max` `19 377` мкс у `S3a_run_2.log`).
  - *Примітка щодо решти пунктів п. 9.2–9.3 (переповнення стека, відмова датчика/шини, зникнення живлення під час запису):* на поточному стенді без апаратного відключення живлення/датчика та без штучної ін'єкції збоїв у коді ці апаратні відмови не імітувалися.

### 2.4. Додаткові апаратні перевірки переходів кнопки, черг та трасування (`logs/qpc_*.log`)
- **Підтвердження переходів `DISARMED <-> ARMED` через `metrics events`:** у `qpc_armed_trace.log` (`button_press arg=0` -> `state_change arg=1`, `13 мкс`), `qpc_armed_state_check.log` (`button_press arg=1` -> `state_change arg=65536`, `12 мкс`), `qpc_button_toggle.log` (`button_press arg=0` -> `state_change arg=1`, `13 мкс`), `qpc_double_toggle_qstat.log` (дві послідовні зміни стану за `13 мкс` та `12 мкс`, `dropped=0`) і `qpc_trace_extended.log` (`13 мкс`, `dropped=0`).
- **Стан черг, пулів і блокувань (`qstat`, `rtos locks`):** вільні слоти черг АО зберігалися на рівні `HealthAO=16`, `LedAO=16`, `ConsoleAO=30..31`, `CameraAO=48`, `ControllerAO=24`, `StorageAO=32`, `ImuAO=24`; мінімальні вільні блоки пулів — `small=12`, `medium=7`, `large=15`; лічильники утримання блокувань `flash`, `diag_uart`, `state` — `holds=0`.
- **Стан підсистем і пам'яті (`qpc_armed_state_check.log`):** `config` (`mode=CARGO`, `generation=16`, `save=OK`), `photo status` (`storage=READY`, `camera=READY`, `photos=9`, `io_errors=0`), `memory` (`FLASH used=121424 / 524288 B`, `RAM static=98968 / 131072 B`, `HEAP current=0 / peak=0`, `STACK peak_used=768 / 1024 B`, `paint=VALID`).
- **Профіль задач і трасування (`rtos tasks`, `rtos trace`):** `IDLE` ~65.2–65.3%, `ImuAO` ~32.0–32.1%, `StorageAO` ~0.8–0.9%, `CameraAO` ~0.8%, `ControllerAO` ~0.3%, `ConsoleAO` ~0.3%, `LedAO` ~0.1%; буфер трасування фіксує 256 записів перемикань (`dropped=1` при заповненні буфера).

### 2.5. Повний цикл перемикань та багатосторінковий дамп трасування (`logs/qpc_full_cycle.log`, `logs/qpc_trace_pages.log`)
- **Повний цикл (`qpc_full_cycle.log`):** зафіксовано два послідовні перемикання за один прогін (`ARMED -> DISARMED` за `12 мкс` та `DISARMED -> ARMED` за `13 мкс`, `events queued=4 dropped=0`), стабільні черги `qstat` і нульові утримання блокувань `rtos locks` (`holds=0`).
- **Сторінки дампу перемикань (`qpc_trace_pages.log`):** підтверджено коректну послідовність перемикань задач (`CameraAO`, `ImuAO`, `StorageAO`, `ControllerAO`, `ConsoleAO`, `LedAO`, `IDLE`) на `100 МГц` із покроковим виводом (`rtos trace dump` та `rtos trace dump 32`). Під час швидкого багатосторінкового виводу на 115200 бод у хвості термінального буфера спостерігалося часткове накладання рядка підказки (`ontinue.`), що є артефактом виводу UART/CLI і не впливає на роботу плати та метрики.

### 2.6. Перевірка синхронізації `status` після оновлення прошивки (`logs/qpc_status_sync_fix.log`)
- **Підтвердження синхронізації `App_GetState()` / `status` з `ControllerAO` (коміт `3babaa3`):** після перепрошивки `STM32F411RE` команда `status` коректно відображає `state=ARMED` після переходу `DISARMED -> ARMED` (`button_press arg=0` -> `state_change arg=1`, `13 мкс`) та повертається до `state=DISARMED` після зворотного переходу (`button_press arg=1` -> `state_change arg=65536`, `12 мкс`), `dropped=0`. Розсинхрон між командою `status` і станом активного об'єкта `ControllerAO` усунуто.

### 2.7. Перевірка блокування редагування конфігурації у стані `ARMED` (`logs/qpc_armed_config_lock.log`)
- **Блокування в `ARMED`:** при `state=ARMED` команда `config cargo shock 2500` коректно відхиляється (`ERR: configuration can only be changed in DISARMED.`), конфігурація залишається незмінною (`save=IDLE`).
- **Дозвіл і асинхронне збереження в `DISARMED`:** після переходу в `DISARMED` (`button_press arg=1` -> `state_change arg=65536` за `13 мкс`, `dropped=0`) та сама команда запускає збереження (`OK: configuration save started; wait for completion.`), переводить стан запису у `save=IN_PROGRESS` і завершується повідомленням `[CONFIG] persistent save complete; new generation active.`.

### 2.8. Діагностика стека/купи/вартості RTOS та робота з журналом/фото в `ARMED` (`logs/qpc_diag_and_armed_ops.log`)
- **Діагностика RTOS і пам'яті:** перевірено команди `rtos stacks`, `rtos heap`, `rtos cost` та `memory test` на актуальній ревізії прошивки (`memory test result=0x00000007`, `layout=PASS`, `stack_paint=PASS`, `heap_accounting=PASS`).
- **Поведінка в активному стані `ARMED`:** після переходу в `ARMED` (`button_press arg=0` -> `state_change arg=1` за `13 мкс`, `state=ARMED`, `generation=17`, `save=OK`) перевірено зчитування `journal 5` (`id=22..26`), блокування `photos 5` (`ERR: photo listing is available only in DISARMED.`), стан черг `qstat` та подієвий журнал `metrics events` (`dropped=0`).

### 2.9. Перевірка реакції системи на подію інциденту в стані `ARMED` (`logs/qpc_armed_incident_trigger.log`)
- **Сценарій:** перевірка початкового стану `DISARMED`, переведення плати в активний стан `ARMED` (`button_press arg=0` -> `state_change arg=1` за `14 мкс`, `state=ARMED`), механічний вплив (`SHOCK` у `CARGO`, поріг `2500`) та перевірка `journal 5`, `qstat` і `metrics events`.
- **Результати:** у журнал записано нові події `SHOCK` (`id=27` зі значенням `5421`, `id=28` — `3958`, `id=29` — `3862`; вільний обсяг журналу `free=7791`), `metrics events` зафіксував `events queued=8 dropped=0` із лічильником `incident_count` (`1..4`), а черги АО і пули (`small=11 medium=7 large=15`) залишилися стабільними.

### 2.10. Перевірка блокування `seal`, `unseal`, `config` та `erase` у стані `ARMED` (`logs/qpc_security_seal_guard.log`)
- **Результати:** у стані `ARMED` (`sealed=0`, `generation=17`) прошивка коректно відхиляє `seal`, `config cargo shock 2500`, `erase config` та `unseal` повідомленнями про дозволеність операцій лише в `DISARMED`; черга подій працює без втрат (`events queued=2 dropped=0`, `incident_count` `5` і `6`).

### 2.11. Перевірка `seal` у стані `DISARMED` (`logs/qpc_disarmed_seal_cycle.log`)
- **Сценарій та результат:** у стані `DISARMED` (`uptime_ms=680883`, `sealed=0`, `generation=17`) виконання `seal` призвело до аварійного зупинення `FATAL QP/C error in qf_port:630` із перезапуском системи; подальші кроки циклу `unseal` / `erase` на запечатаному конфігу через цей збій не завершилися. Дефект зафіксовано в розділі 3.

### 2.12. Перевірка перемикання профілю `SITE` та захисту паралельного запису конфігу (`logs/qpc_site_profile_check.log`)
- **Сценарій:** після рестарту плати (`uptime_ms=5243`, `state=DISARMED`, `generation=17`) виконано `config mode site` і перевірено `config`, `status`, спробу `config mode cargo` під час активного запису та `metrics events`.
- **Результати:** команда `config mode site` запустила асинхронне збереження (`save=IN_PROGRESS`), повторна зміна `config mode cargo` до завершення запису була коректно заблокована (`ERR: configuration save is already in progress.`), а після завершення запису з'явилося `[CONFIG] persistent save complete; new generation active.` (`events queued=0 dropped=0`).

---

## 3. Зафіксовані дефекти та особливості прошивки

1. **Асерт `FATAL QP/C error in qf_port:630` після `journal 5` (усунуто):**
  - **Причина:** під час читання `W25Q64` у `StorageAO` (високий пріоритет) черга `CameraAO` переповнювалася подіями `2-мс` таймера.
  - **Рішення:** усунуто переповнення черги `CameraAO` та перевірено стабільну роботу `journal 5` у всіх наступних зрізах.
2. **Розсинхрон поля `state` у `status` (`App_GetState()`) із реальним станом `ControllerAO` (усунуто):**
  - **Симптом:** після натискання кнопки змінюється режим світлодіода (`LedAO`) і з'являється подія `state_change` у `metrics events` (`arg=1` — `0 -> 1`, `arg=65536` — `1 -> 0`), але `status` (`Cli_StateName(App_GetState())`) показував `DISARMED`.
  - **Причина:** `ControllerAO` підтримує власний `me->currentState` та розсилає `SYS_ARMED_SIG` / `SYS_DISARMED_SIG`, тоді як `App_GetState()` читає структуру `s_state_manager` у `app.c`.
  - **Виправлення (коміт `3babaa3`):** `App_SetState()` підв'язано до `ControllerAO_RecordTransition()`, після чого `status` коректно відображає `ARMED` і `DISARMED`.
3. **Аварійний збій `FATAL QP/C error in qf_port:630` при виклику `seal` у стані `DISARMED`:**
  - **Симптом та наслідок:** при спробі запечатати конфігурацію в `DISARMED` (`qpc_disarmed_seal_cycle.log`) ядро `QP/C` зупиняється з фатальною помилкою `qf_port:630` і перезапускає систему.
4. **Захист від паралельної зміни конфігурації під час `save=IN_PROGRESS`:**
  - **Особливість поведінки:** прошивка коректно відхиляє нову команду зміни конфігу (`ERR: configuration save is already in progress.`), доки попереднє асинхронне збереження не завершиться (`[CONFIG] persistent save complete; new generation active.`).
