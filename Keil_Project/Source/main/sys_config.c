#include "sys_config.h"
#include "fan_control.h"
#include "watchdog.h"

static volatile uint32_t s_system_ms;

void Clock_Init(void)
{
    ErrorStatus hse_status;
    uint32_t pll_multiplier;

    RCC_DeInit();
    RCC_HSEConfig(RCC_HSE_ON);
    hse_status = RCC_WaitForHSEStartUp();

    if (hse_status != SUCCESS)
    {
        RCC_HSICmd(ENABLE);
        while (RCC_GetFlagStatus(RCC_FLAG_HSIRDY) == RESET)
        {
        }
        RCC_SYSCLKConfig(RCC_SYSCLKSource_HSI);
        FLASH_SetLatency(FLASH_Latency_0);
        SystemCoreClockUpdate();
        return;
    }

    FLASH_PrefetchBufferCmd(FLASH_PrefetchBuffer_Enable);
    FLASH_SetLatency(FLASH_Latency_2);

#if (BOARD_HSE_HZ == 8000000UL)
    pll_multiplier = RCC_PLLMul_9;
#elif (BOARD_HSE_HZ == 12000000UL)
    pll_multiplier = RCC_PLLMul_6;
#else
#error "Only 8 MHz and 12 MHz crystals are supported for 72 MHz operation"
#endif

    RCC_HCLKConfig(RCC_SYSCLK_Div1);
    RCC_PCLK1Config(RCC_HCLK_Div2);
    RCC_PCLK2Config(RCC_HCLK_Div1);
    RCC_PLLConfig(RCC_PLLSource_HSE_Div1, pll_multiplier);
    RCC_PLLCmd(ENABLE);

    while (RCC_GetFlagStatus(RCC_FLAG_PLLRDY) == RESET)
    {
    }

    RCC_SYSCLKConfig(RCC_SYSCLKSource_PLLCLK);
    while (RCC_GetSYSCLKSource() != 0x08U)
    {
    }

    RCC_LSEConfig(RCC_LSE_OFF);
    SystemCoreClock = SYSTEM_CLOCK_HZ;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_AFIO, ENABLE);
    GPIO_PinRemapConfig(GPIO_Remap_SWJ_JTAGDisable, ENABLE);
    NVIC_PriorityGroupConfig(NVIC_PriorityGroup_2);
}

uint32_t System_GetTick(void)
{
    return s_system_ms;
}

uint32_t System_GetPCLK1Clock(void)
{
    return SystemCoreClock / 2U;
}

uint32_t System_GetPCLK2Clock(void)
{
    return SystemCoreClock;
}

void USART_SetBaudRate(USART_TypeDef *usart, uint32_t peripheral_clock,
                       uint32_t baud_rate)
{
    uint32_t divider;
    uint32_t fractional;

    if ((usart == 0) || (baud_rate == 0U))
    {
        return;
    }

    divider = (25U * peripheral_clock) / (4U * baud_rate);
    fractional = divider - (100U * (divider / 100U));
    usart->BRR = (uint16_t)(((divider / 100U) << 4U) |
                           (((fractional * 16U + 50U) / 100U) & 0x0FU));
}

void Delay_Ms(uint32_t delay_ms)
{
    uint32_t started = s_system_ms;

    while ((uint32_t)(s_system_ms - started) < delay_ms)
    {
    }
}

void SysTick_Handler(void)
{
    s_system_ms++;
    FanControl_SysTick(s_system_ms);
    Watchdog_SysTick(s_system_ms);
}
