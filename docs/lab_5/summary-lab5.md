# Lab 5 (QP/C) — Зведення вимірювань та логів (`STM32F411RE`, `feature/lab5-qpc`)

## Зняті логи (`logs/`)
- `s1_idle.log` — простій (`DISARMED`), `IDLE=64.8%`, `ImuAO=32.1%`, `imu_sample` `avg=4999 us`, `missed=0`, `dwt_anomalies=0`, `FLASH=121424` Б, static `RAM=98968` Б.
- `s2_nominal.log` — номінальний прогін, `IDLE=65.1%`, `ImuAO=32.0%`, `imu_sample` `avg=4999 us`, `missed=0`, помилок UART `0`.
- `s3_worst.log` — найгірший прогін під навантаженням + `metrics events` у кінці файлу, `IDLE=65.0%`, `ImuAO=32.2%`, `imu_sample` `min=4982 us / max=5017 us`, `missed=0`, `MSP` stack `768/1024` Б (`free_watermark=256` Б).
- `edge_uart_flood.log` — потік команд по UART, `ConsoleAO` `queue_free` просідало до `8`, `rx_overflow=0`, `tx_drop=0`, `tx_queue_overflow=0`, джитер IMU розширився до `-564..+565 us` при `missed=0`.
- `edge_endurance.log` — тривала робота (`uptime_ms=407617`), `IDLE=65.0%`, `missed=0`, `dwt_anomalies=0`, падінь і витоків статичної пам'яті немає.
- `qpc_events_burst.log` — серія команд та вивантажені події `metrics events`.
- `qpc_device_check.log` — перевірка стану периферії/фото/конфігурації та повний знімок стану.

## Зафіксовані особливості та дефекти прошивки
1. **Виправлено асерт `qf_port:630`:** усунуто переповнення черги `CameraAO` 2-мс таймером під час читання `W25Q64` у `StorageAO` при виконанні `journal 5`.
2. **Розсинхрон стану між `ControllerAO` та `status` (`App_GetState()`):** перемикання режиму кнопкою реально відбувається (підтверджується зміною режиму світлодіода в `LedAO` та подіями `state_change` у `metrics events`), але `status` читає несинхронізовану структуру `s_state_manager` і показує `DISARMED`.
