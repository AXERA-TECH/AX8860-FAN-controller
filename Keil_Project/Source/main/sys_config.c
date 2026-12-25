#include "sys_config.h"
#include "fan_control.h"
#include "watchdog.h"

static volatile uint32_t s_system_ms;

void Clock_Init(void)
{
    RCC_DeInit();
    while (RCC_GetFlagStatus(RCC_FLAG_HSIRDY) == RESET)
    {
    }

    FLASH_PrefetchBufferCmd(FLASH_PrefetchBuffer_Enable);
    FLASH_SetLatency(FLASH_Latency_2);

    /* HSI 8 MHz / 2 x 16 = 64 MHz. APB1 runs at 32 MHz. */
    RCC_HCLKConfig(RCC_SYSCLK_Div1);
    RCC_PCLK1Config(RCC_HCLK_Div2);
    RCC_PCLK2Config(RCC_HCLK_Div1);
    RCC_PLLConfig(RCC_PLLSource_HSI_Div2, RCC_PLLMul_16);
    RCC_PLLCmd(ENABLE);

    while (RCC_GetFlagStatus(RCC_FLAG_PLLRDY) == RESET)
    {
    }

    RCC_SYSCLKConfig(RCC_SYSCLKSource_PLLCLK);
    while (RCC_GetSYSCLKSource() != RCC_CFGR_SWS_PLL)
    {
    }

    RCC_LSEConfig(RCC_LSE_OFF);
    SystemCoreClockUpdate();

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
