#include "FreeRTOS.h"
#include "task.h"

#include "stm32f4xx.h"
#include "qpc.h"

#include "metrics/metrics_config.h"
#include "metrics/rtos_metrics.h"

/* Fatal-error state for the debugger:
 * kind 1 = stack overflow, 2 = malloc failed, 3 = QP/C Q_onError. */
volatile uint32_t g_rtos_fault_kind;
volatile char g_rtos_fault_task[configMAX_TASK_NAME_LEN];
volatile char g_qp_fault_module[32];
volatile int32_t g_qp_fault_id;

/* Fatal path: write straight to the USART2 registers. No mutex, no HAL, no
 * heap, no interrupts: the kernel is already in an undefined state here. */
static void Hooks_FatalWrite(const char *text)
{
    while (*text != '\0') {
        while ((USART1->SR & USART_SR_TXE) == 0U) {
        }
        USART1->DR = (uint8_t)*text;
        while ((USART2->SR & USART_SR_TXE) == 0U) {
        }
        USART2->DR = (uint8_t)*text;
        text++;
    }
    while ((USART1->SR & USART_SR_TC) == 0U) {
    }
    while ((USART2->SR & USART_SR_TC) == 0U) {
    }
}

static void Hooks_FatalWriteInt(int32_t val)
{
    char buf[12];
    uint32_t uval;
    uint32_t idx = 0U;

    if (val < 0) {
        Hooks_FatalWrite("-");
        uval = (uint32_t)(-(val + 1)) + 1U;
    } else {
        uval = (uint32_t)val;
    }

    do {
        buf[idx++] = (char)('0' + (uval % 10U));
        uval /= 10U;
    } while (uval > 0U);

    while (idx > 0U) {
        char ch[2] = { buf[--idx], '\0' };
        Hooks_FatalWrite(ch);
    }
}

void vApplicationStackOverflowHook(TaskHandle_t xTask, char *pcTaskName)
{
    uint32_t i;
    char name[configMAX_TASK_NAME_LEN];

    (void)xTask;

    taskDISABLE_INTERRUPTS();

    for (i = 0U; i < (configMAX_TASK_NAME_LEN - 1U); i++) {
        name[i] = pcTaskName[i];
        g_rtos_fault_task[i] = pcTaskName[i];
        if (pcTaskName[i] == '\0') {
            break;
        }
    }
    name[i] = '\0';
    g_rtos_fault_task[i] = '\0';
    g_rtos_fault_kind = 1U;

    Hooks_FatalWrite("\r\nFATAL stack overflow in ");
    Hooks_FatalWrite(name);
    Hooks_FatalWrite("\r\n");

    for (;;)
    {
    }
}

void vApplicationMallocFailedHook(void)
{
    taskDISABLE_INTERRUPTS();

    g_rtos_fault_kind = 2U;
    Hooks_FatalWrite("\r\nFATAL FreeRTOS heap exhausted (malloc failed)\r\n");

    for (;;)
    {
    }
}

void vApplicationTickHook(void)
{
    BaseType_t woken = pdFALSE;
    QTIMEEVT_TICK_FROM_ISR(0U, &woken, (void *)0);
    portYIELD_FROM_ISR(woken);
}

void QF_onStartup(void)
{
    /* NVIC priorities and peripheral IRQs are already configured in MX_*_Init() */
}

void QF_onCleanup(void)
{
}

Q_NORETURN Q_onError(char const * const module, int_t const id)
{
    uint32_t i;
    char mod_copy[sizeof(g_qp_fault_module)];

    taskDISABLE_INTERRUPTS();

    g_rtos_fault_kind = 3U;
    g_qp_fault_id = (int32_t)id;

    if (module != (char const *)0) {
        for (i = 0U; i < (sizeof(g_qp_fault_module) - 1U); i++) {
            mod_copy[i] = module[i];
            g_qp_fault_module[i] = module[i];
            if (module[i] == '\0') {
                break;
            }
        }
        mod_copy[i] = '\0';
        g_qp_fault_module[i] = '\0';
    } else {
        mod_copy[0] = '?';
        mod_copy[1] = '\0';
        g_qp_fault_module[0] = '?';
        g_qp_fault_module[1] = '\0';
    }

    Hooks_FatalWrite("\r\nFATAL QP/C error in ");
    Hooks_FatalWrite(mod_copy);
    Hooks_FatalWrite(":");
    Hooks_FatalWriteInt((int32_t)id);
    Hooks_FatalWrite("\r\n");

    for (;;)
    {
    }
}

void vApplicationGetIdleTaskMemory(StaticTask_t **ppxIdleTaskTCBBuffer,
                                   StackType_t **ppxIdleTaskStackBuffer,
                                   uint32_t *pulIdleTaskStackSize)
{
    static StaticTask_t s_idleTaskTCB;
    static StackType_t  s_idleTaskStack[configMINIMAL_STACK_SIZE];

    *ppxIdleTaskTCBBuffer   = &s_idleTaskTCB;
    *ppxIdleTaskStackBuffer = s_idleTaskStack;
    *pulIdleTaskStackSize   = configMINIMAL_STACK_SIZE;
}

#if (configUSE_TIMERS == 1)
void vApplicationGetTimerTaskMemory(StaticTask_t **ppxTimerTaskTCBBuffer,
                                    StackType_t **ppxTimerTaskStackBuffer,
                                    uint32_t *pulTimerTaskStackSize)
{
    static StaticTask_t s_timerTaskTCB;
    static StackType_t  s_timerTaskStack[configTIMER_TASK_STACK_DEPTH];

    *ppxTimerTaskTCBBuffer   = &s_timerTaskTCB;
    *ppxTimerTaskStackBuffer = s_timerTaskStack;
    *pulTimerTaskStackSize   = configTIMER_TASK_STACK_DEPTH;
}
#endif

#if (METRICS_RTOS_TICK_PROBE != 0U)
/* Times the kernel tick handler. The measured interval starts at the first
 * instruction of this handler and ends after xPortSysTickHandler() returns;
 * the hardware exception entry/exit (about 12 cycles each way) is not included. */
extern void xPortSysTickHandler(void);

void SysTick_Handler(void)
{
    const uint32_t start = DWT->CYCCNT;

    xPortSysTickHandler();

    RtosMetrics_TickRecord((uint32_t)(DWT->CYCCNT - start));
}
#endif
