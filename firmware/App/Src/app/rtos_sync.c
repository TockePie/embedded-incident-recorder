#include "app/rtos_sync.h"

#include "FreeRTOS.h"
#include "semphr.h"
#include "task.h"

#include "metrics/rtos_metrics.h"

#ifndef RTOS_TEST_FLASH_BINARY_SEM
#define RTOS_TEST_FLASH_BINARY_SEM 0
#endif

static SemaphoreHandle_t s_flash_mutex = NULL;
static SemaphoreHandle_t s_uart_mutex  = NULL;
static SemaphoreHandle_t s_state_mutex = NULL;

static TaskHandle_t s_cli_task = NULL;

static bool RtosSync_IsSchedulerRunning(void)
{
    return (xTaskGetSchedulerState() == taskSCHEDULER_RUNNING);
}

bool RtosSync_Init(void)
{
    #if (RTOS_TEST_FLASH_BINARY_SEM != 0)
    s_flash_mutex = xSemaphoreCreateBinary();
    if (s_flash_mutex != NULL) {
        (void)xSemaphoreGive(s_flash_mutex);
    }
    #else
    /* Рекурсивні м'ютекси безпечні, навіть якщо одна задача візьме замок двічі */
    s_flash_mutex = xSemaphoreCreateRecursiveMutex();
    #endif
    s_uart_mutex  = xSemaphoreCreateRecursiveMutex();
    s_state_mutex = xSemaphoreCreateRecursiveMutex();

    return (s_flash_mutex != NULL) && (s_uart_mutex != NULL) && (s_state_mutex != NULL);
}

void RtosSync_LockFlash(void)
{
    if ((s_flash_mutex != NULL) && RtosSync_IsSchedulerRunning()) {
        const uint32_t request_stamp = RtosMetrics_LockRequest();
        #if (RTOS_TEST_FLASH_BINARY_SEM != 0)
        (void)xSemaphoreTake(s_flash_mutex, portMAX_DELAY);
        #else
        (void)xSemaphoreTakeRecursive(s_flash_mutex, portMAX_DELAY);
        #endif
        RtosMetrics_LockAcquired(RTOS_LOCK_FLASH, request_stamp);
    }
}

void RtosSync_UnlockFlash(void)
{
    if ((s_flash_mutex != NULL) && RtosSync_IsSchedulerRunning()) {
        RtosMetrics_LockReleasing(RTOS_LOCK_FLASH);
        #if (RTOS_TEST_FLASH_BINARY_SEM != 0)
        (void)xSemaphoreGive(s_flash_mutex);
        #else
        (void)xSemaphoreGiveRecursive(s_flash_mutex);
        #endif
    }
}

void RtosSync_LockDiagUart(void)
{
    if ((s_uart_mutex != NULL) && RtosSync_IsSchedulerRunning()) {
        const uint32_t request_stamp = RtosMetrics_LockRequest();
        (void)xSemaphoreTakeRecursive(s_uart_mutex, portMAX_DELAY);
        RtosMetrics_LockAcquired(RTOS_LOCK_DIAG_UART, request_stamp);
    }
}

void RtosSync_UnlockDiagUart(void)
{
    if ((s_uart_mutex != NULL) && RtosSync_IsSchedulerRunning()) {
        RtosMetrics_LockReleasing(RTOS_LOCK_DIAG_UART);
        (void)xSemaphoreGiveRecursive(s_uart_mutex);
    }
}

void RtosSync_LockState(void)
{
    if ((s_state_mutex != NULL) && RtosSync_IsSchedulerRunning()) {
        const uint32_t request_stamp = RtosMetrics_LockRequest();
        (void)xSemaphoreTakeRecursive(s_state_mutex, portMAX_DELAY);
        RtosMetrics_LockAcquired(RTOS_LOCK_STATE, request_stamp);
    }
}

void RtosSync_UnlockState(void)
{
    if ((s_state_mutex != NULL) && RtosSync_IsSchedulerRunning()) {
        RtosMetrics_LockReleasing(RTOS_LOCK_STATE);
        (void)xSemaphoreGiveRecursive(s_state_mutex);
    }
}

void RtosSync_RegisterCliTask(void *task_handle)
{
    s_cli_task = (TaskHandle_t)task_handle;
}

void RtosSync_WaitCliEvent(uint32_t timeout_ms)
{
    TickType_t ticks = pdMS_TO_TICKS(timeout_ms);
    if ((timeout_ms > 0U) && (ticks == (TickType_t)0U)) {
        ticks = (TickType_t)1U;
    }
    (void)ulTaskNotifyTake(pdTRUE, ticks);
}

void RtosSync_NotifyCliFromISR(void)
{
    TaskHandle_t task = s_cli_task;
    BaseType_t higher_priority_task_woken = pdFALSE;

    if (task != NULL) {
        vTaskNotifyGiveFromISR(task, &higher_priority_task_woken);
        portYIELD_FROM_ISR(higher_priority_task_woken);
    }
}
