#ifndef QP_METRICS_H
#define QP_METRICS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "metrics/metrics_config.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Total blocks of the event pools, in the order of QF_poolInit() in main.c
 * (s_smallPoolSto, s_mediumPoolSto, s_largePoolSto). Update if main.c changes. */
#define QPM_POOL_COUNT   3U
#define QPM_POOL1_BLOCKS 12U
#define QPM_POOL2_BLOCKS 8U
#define QPM_POOL3_BLOCKS 16U

/** PB3..PB5 as outputs (called from Metrics_ProbeInit()). */
void QpMetrics_Init(void);

/** Binary task priority on PB3..PB5, 0 = idle. Called from
 *  traceTASK_SWITCHED_IN (scheduler context). */
void QpMetrics_PrioPins(uint32_t prio);

/** Trace hooks, called from queue.c under the kernel critical section / from
 *  an ISR with the kernel interrupt mask set. */
void QpMetrics_OnQueueSend(const void *queue, uint32_t length);
void QpMetrics_OnQueueReceive(const void *queue);

/** Clear maxima and averages (call between scenarios). */
void QpMetrics_Reset(void);

/** Print one line per queue and per pool through write(text). */
void QpMetrics_Dump(void (*write)(const char *text));

#ifdef __cplusplus
}
#endif

#endif /* QP_METRICS_H */
