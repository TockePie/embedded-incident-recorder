#include "metrics/qp_metrics.h"
#include "metrics/metrics.h"

#include "stm32f4xx.h"
#include "FreeRTOS.h"
#include "task.h"
#include "ao_signals.h"

#include <stdio.h>
#include <string.h>

#define QPM_SLOTS 12U /* 7 AO queues + spare (timer service queue etc.) */
#define QPM_RING  16U /* longest AO queue is 12 events */

typedef struct {
	const void *queue;
	uint8_t length;
	uint8_t head;      /* oldest entry */
	uint8_t count;     /* events currently in the queue (own bookkeeping) */
	uint8_t max_used;
	uint32_t stamp[QPM_RING];
	uint32_t wait_n;
	uint32_t wait_max_cycles;
	uint64_t wait_total_cycles;
	uint32_t lost;     /* ring overflow */
	uint32_t mismatch; /* receive without a recorded send */
} QpMetrics_Slot_t;

static QpMetrics_Slot_t s_slot[QPM_SLOTS];
static uint32_t s_slot_used;
static uint32_t s_unmapped;

/* ---- priority pins ---- */
void QpMetrics_Init(void) {
	GPIO_InitTypeDef gpio = { 0 };

	__HAL_RCC_GPIOB_CLK_ENABLE();
	GPIOB->BSRR = (0x38UL << 16);
	gpio.Pin = GPIO_PIN_3 | GPIO_PIN_4 | GPIO_PIN_5;
	gpio.Mode = GPIO_MODE_OUTPUT_PP;
	gpio.Pull = GPIO_NOPULL;
	gpio.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
	HAL_GPIO_Init(GPIOB, &gpio);
}

void QpMetrics_PrioPins(uint32_t prio) {
	/* set bits win over reset bits in BSRR */
	GPIOB->BSRR = (0x38UL << 16) | ((prio & 7UL) << 3);
}

/* ---- queue tracking (kernel critical section already held) ---- */
static QpMetrics_Slot_t *QpMetrics_Find(const void *queue, uint32_t length) {
	uint32_t i;

	for (i = 0U; i < s_slot_used; ++i) {
		if (s_slot[i].queue == queue) {
			return &s_slot[i];
		}
	}
	if (s_slot_used >= QPM_SLOTS) {
		s_unmapped++;
		return (QpMetrics_Slot_t *) 0;
	}
	s_slot[s_slot_used].queue = queue;
	s_slot[s_slot_used].length = (uint8_t) length;
	return &s_slot[s_slot_used++];
}

void QpMetrics_OnQueueSend(const void *queue, uint32_t length) {
	QpMetrics_Slot_t *s = QpMetrics_Find(queue, length);

	if (s == (QpMetrics_Slot_t *) 0) {
		return;
	}
	if (s->count >= QPM_RING) { /* should not happen: drop oldest */
		s->head = (uint8_t) ((s->head + 1U) % QPM_RING);
		s->count--;
		s->lost++;
	}
	s->stamp[(s->head + s->count) % QPM_RING] = DWT->CYCCNT;
	s->count++;
	if (s->count > s->max_used) {
		s->max_used = s->count;
	}
}

void QpMetrics_OnQueueReceive(const void *queue) {
	QpMetrics_Slot_t *s = QpMetrics_Find(queue, 0U);
	uint32_t wait;

	if (s == (QpMetrics_Slot_t *) 0) {
		return;
	}
	if (s->count == 0U) { /* sent before tracking, or posted to the front */
		s->mismatch++;
		return;
	}
	wait = DWT->CYCCNT - s->stamp[s->head];
	s->head = (uint8_t) ((s->head + 1U) % QPM_RING);
	s->count--;
	s->wait_n++;
	s->wait_total_cycles += wait;
	if (wait > s->wait_max_cycles) {
		s->wait_max_cycles = wait;
	}
}

void QpMetrics_Reset(void) {
	uint32_t i;

	taskENTER_CRITICAL();
	for (i = 0U; i < s_slot_used; ++i) {
		s_slot[i].max_used = s_slot[i].count;
		s_slot[i].wait_n = 0U;
		s_slot[i].wait_max_cycles = 0U;
		s_slot[i].wait_total_cycles = 0ULL;
		s_slot[i].lost = 0U;
		s_slot[i].mismatch = 0U;
	}
	s_unmapped = 0U;
	taskEXIT_CRITICAL();
}

/* ---- report ---- */
static const char *QpMetrics_NameOf(const void *queue, unsigned int *prio) {
	static QActive * const * const ao[] = {
		&AO_Health, &AO_Led, &AO_Console, &AO_Camera,
		&AO_Controller, &AO_Storage, &AO_Imu
	};
	static const char * const name[] = {
		"HealthAO", "LedAO", "ConsoleAO", "CameraAO",
		"ControllerAO", "StorageAO", "ImuAO"
	};
	uint32_t i;

	for (i = 0U; i < (sizeof(ao) / sizeof(ao[0])); ++i) {
		if ((*ao[i] != (QActive *) 0) && ((const void *) (*ao[i])->eQueue == queue)) {
			*prio = (unsigned int) (*ao[i])->prio;
			return name[i];
		}
	}
	*prio = 0U;
	return "other";
}

void QpMetrics_Dump(void (*write)(const char *text)) {
	static const uint32_t pool_blocks[QPM_POOL_COUNT] = {
		QPM_POOL1_BLOCKS, QPM_POOL2_BLOCKS, QPM_POOL3_BLOCKS
	};
	char line[176];
	uint32_t i;

	for (i = 0U; i < QPM_SLOTS; ++i) {
		QpMetrics_Slot_t s;
		unsigned int prio;
		const char *name;
		uint32_t max_us;
		uint32_t avg_us;

		taskENTER_CRITICAL();
		if (i >= s_slot_used) {
			taskEXIT_CRITICAL();
			break;
		}
		s = s_slot[i];
		taskEXIT_CRITICAL();

		name = QpMetrics_NameOf(s.queue, &prio);
		max_us = (uint32_t) Metrics_CyclesToUs((uint64_t) s.wait_max_cycles);
		avg_us = (s.wait_n != 0U) ?
				(uint32_t) Metrics_CyclesToUs(s.wait_total_cycles / s.wait_n) : 0U;
		(void) snprintf(line, sizeof(line),
				"[QUEUE] name=%s prio=%u max_used=%u/%u wait_n=%lu wait_max_us=%lu wait_avg_us=%lu lost=%lu mismatch=%lu\r\n",
				name, prio, (unsigned int) s.max_used, (unsigned int) s.length,
				(unsigned long) s.wait_n, (unsigned long) max_us,
				(unsigned long) avg_us, (unsigned long) s.lost,
				(unsigned long) s.mismatch);
		write(line);
	}
	for (i = 1U; (i <= QPM_POOL_COUNT) && (i <= QF_MAX_EPOOL); ++i) {
		(void) snprintf(line, sizeof(line), "[POOL] n=%lu min_free=%lu/%lu\r\n",
				(unsigned long) i, (unsigned long) QF_getPoolMin((uint_fast8_t) i),
				(unsigned long) pool_blocks[i - 1U]);
		write(line);
	}
	(void) snprintf(line, sizeof(line),
			"[QUEUE] wait = post to take by the AO task (owner-queue delay, FIFO pairing; events recalled to the front count as mismatch). unmapped=%lu\r\n",
			(unsigned long) s_unmapped);
	write(line);
}
