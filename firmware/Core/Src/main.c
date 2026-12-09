/* USER CODE BEGIN Header */
/**
 ******************************************************************************
 * @file           : main.c
 * @brief          : Main program body
 ******************************************************************************
 * @attention
 *
 * Copyright (c) 2026 STMicroelectronics.
 * All rights reserved.
 *
 * This software is licensed under terms that can be found in the LICENSE file
 * in the root directory of this software component.
 * If no LICENSE file comes with this software, it is provided AS-IS.
 *
 ******************************************************************************
 */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"
#include "dma.h"
#include "i2c.h"
#include "spi.h"
#include "tim.h"
#include "usart.h"
#include "gpio.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include "app/app.h"
#include "ao_all.h"
#include "metrics/rtos_metrics.h"
#include "metrics/metrics.h"
#include "metrics/memory_metrics.h"
#include "metrics/metrics_config.h"
#if (METRICS_ENABLE_STARTUP_SELF_TEST != 0U)
#include "metrics/metrics_test.h"
volatile uint32_t g_metrics_test_result;
#endif
/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
/* USER CODE BEGIN PFP */

/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */
static QSubscrList s_subscrSto[MAX_PUB_SIG];

static QEvtPtr     s_healthQSto[16];
static StackType_t s_healthStk[384];

static QEvtPtr     s_consoleQSto[32];
static StackType_t s_consoleStk[1024];

static QEvtPtr     s_ledQSto[16];
static StackType_t s_ledStk[256];

static QEvtPtr     s_ctrlQSto[24];
static StackType_t s_ctrlStk[384];

static QF_MPOOL_EL(IncidentEvt)  s_smallPoolSto[12];
static QF_MPOOL_EL(ConfigEvt)    s_mediumPoolSto[8];
static QF_MPOOL_EL(TextMsgEvt)   s_largePoolSto[16];

static QEvtPtr     s_imuQSto[24];
static StackType_t s_imuStk[384];

static QEvtPtr     s_camQSto[48];
static StackType_t s_camStk[384];

static QEvtPtr     s_storageQSto[32];
static StackType_t s_storageStk[1024];
/* USER CODE END 0 */

/**
 * @brief  The application entry point.
 * @retval int
 */
int main(void) {
	/* Paint the reserved MSP stack before HAL/application initialization. */
	MemoryMetrics_StackPaint();

	/* USER CODE BEGIN 1 */

	/* USER CODE END 1 */

	/* MCU Configuration--------------------------------------------------------*/

	/* Reset of all peripherals, Initializes the Flash interface and the Systick. */
	HAL_Init();

	/* USER CODE BEGIN Init */

	/* USER CODE END Init */

	/* Configure the system clock */
	SystemClock_Config();

	/* USER CODE BEGIN SysInit */

	/* USER CODE END SysInit */

	/* Initialize all configured peripherals */
	MX_GPIO_Init();
	/* Reserved measurement outputs: PA4, PB0, PB1 and PB10. */
	(void) Metrics_ProbeInit();
	MX_DMA_Init();
	MX_I2C1_Init();
	MX_SPI2_Init();
	MX_TIM1_Init();
	MX_TIM2_Init();
	MX_TIM3_Init();
	MX_USART1_UART_Init();
	MX_USART2_UART_Init();
	/* USER CODE BEGIN 2 */
	HAL_Delay(25U);
	/* Start application services after all hardware peripherals are initialized. */
	App_Init();
	/* Initialize metrics only after App_Init(): camera initialization may
	 * reset DWT->CYCCNT for its own microsecond delays. */
	if (!Metrics_Init()) {
		Error_Handler();
	}
#if (METRICS_ENABLE_STARTUP_SELF_TEST != 0U)
	g_metrics_test_result = MetricsTest_Run();
#endif
	/* USER CODE END 2 */

	/* USER CODE BEGIN WHILE */
	QF_init();
	QF_poolInit(s_smallPoolSto,  sizeof(s_smallPoolSto),  sizeof(s_smallPoolSto[0]));
	QF_poolInit(s_mediumPoolSto, sizeof(s_mediumPoolSto), sizeof(s_mediumPoolSto[0]));
	QF_poolInit(s_largePoolSto,  sizeof(s_largePoolSto),  sizeof(s_largePoolSto[0]));
	QActive_psInit(s_subscrSto, Q_DIM(s_subscrSto));

	HealthAO_ctor();
	QActive_setAttr(AO_Health, TASK_NAME_ATTR, "HealthAO");
	QActive_start(AO_Health, 1U,
				  s_healthQSto, Q_DIM(s_healthQSto),
				  s_healthStk, sizeof(s_healthStk),
				  (void *)0);

	ConsoleAO_ctor();
	QActive_setAttr(AO_Console, TASK_NAME_ATTR, "ConsoleAO");
	QActive_start(AO_Console, 3U,
				  s_consoleQSto, Q_DIM(s_consoleQSto),
				  s_consoleStk, sizeof(s_consoleStk),
				  (void *)0);

	LedAO_ctor();
	QActive_setAttr(AO_Led, TASK_NAME_ATTR, "LedAO");
	QActive_start(AO_Led, 2U,
				  s_ledQSto, Q_DIM(s_ledQSto),
				  s_ledStk, sizeof(s_ledStk),
				  (void *)0);

	ControllerAO_ctor();
	QActive_setAttr(AO_Controller, TASK_NAME_ATTR, "ControllerAO");
	QActive_start(AO_Controller, 5U,
				  s_ctrlQSto, Q_DIM(s_ctrlQSto),
				  s_ctrlStk, sizeof(s_ctrlStk),
				  (void *)0);

	StorageAO_ctor();
	QActive_setAttr(AO_Storage, TASK_NAME_ATTR, "StorageAO");
	QActive_start(AO_Storage, 6U,
				  s_storageQSto, Q_DIM(s_storageQSto),
				  s_storageStk, sizeof(s_storageStk),
				  (void *)0);

	ImuAO_ctor();
	QActive_setAttr(AO_Imu, TASK_NAME_ATTR, "ImuAO");
	QActive_start(AO_Imu, 7U,
				  s_imuQSto, Q_DIM(s_imuQSto),
				  s_imuStk, sizeof(s_imuStk),
				  (void *)0);

	CameraAO_ctor();
	QActive_setAttr(AO_Camera, TASK_NAME_ATTR, "CameraAO");
	QActive_start(AO_Camera, 4U,
				  s_camQSto, Q_DIM(s_camQSto),
				  s_camStk, sizeof(s_camStk),
				  (void *)0);

	RtosMetrics_RegisterStack("HealthAO",     Q_DIM(s_healthStk));
	RtosMetrics_RegisterStack("LedAO",        Q_DIM(s_ledStk));
	RtosMetrics_RegisterStack("ConsoleAO",    Q_DIM(s_consoleStk));
	RtosMetrics_RegisterStack("CameraAO",     Q_DIM(s_camStk));
	RtosMetrics_RegisterStack("ControllerAO", Q_DIM(s_ctrlStk));
	RtosMetrics_RegisterStack("StorageAO",    Q_DIM(s_storageStk));
	RtosMetrics_RegisterStack("ImuAO",        Q_DIM(s_imuStk));

	return QF_run();
	/* USER CODE END WHILE */

	/* USER CODE BEGIN 3 */

	/* USER CODE END 3 */
}

/**
 * @brief System Clock Configuration
 * @retval None
 */
void SystemClock_Config(void) {
	RCC_OscInitTypeDef RCC_OscInitStruct = { 0 };
	RCC_ClkInitTypeDef RCC_ClkInitStruct = { 0 };

	/** Configure the main internal regulator output voltage
	 */
	__HAL_RCC_PWR_CLK_ENABLE();
	__HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE1);

	/* The 8 MHz external clock and PLL settings below produce a 100 MHz SYSCLK. */

	/** Initializes the RCC Oscillators according to the specified parameters
	 * in the RCC_OscInitTypeDef structure.
	 */
	RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSE;
	RCC_OscInitStruct.HSEState = RCC_HSE_BYPASS;
	RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
	RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSE;
	RCC_OscInitStruct.PLL.PLLM = 4;
	RCC_OscInitStruct.PLL.PLLN = 100;
	RCC_OscInitStruct.PLL.PLLP = RCC_PLLP_DIV2;
	RCC_OscInitStruct.PLL.PLLQ = 4;
	if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK) {
		Error_Handler();
	}

	/** Initializes the CPU, AHB and APB buses clocks
	 */
	RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK
			| RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
	RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
	RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
	RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV2;
	RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV1;

	if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_3) != HAL_OK) {
		Error_Handler();
	}
}

/* USER CODE BEGIN 4 */

/* USER CODE END 4 */

/**
 * @brief  This function is executed in case of error occurrence.
 * @retval None
 */
void Error_Handler(void) {
	/* USER CODE BEGIN Error_Handler_Debug */
	/* Stop execution if a required HAL peripheral initialization fails. */
	__disable_irq();
	while (1) {
	}
	/* USER CODE END Error_Handler_Debug */
}
#ifdef USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line) {
	/* USER CODE BEGIN 6 */
	/* Inspect file and line in the debugger when an assertion fails. */
	(void) file;
	(void) line;
	/* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
