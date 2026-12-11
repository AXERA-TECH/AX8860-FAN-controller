#include "fan_control.h"
#include "sys_config.h"

#define FAN_PWM_FREQUENCY_HZ          25000UL
#define FAN_TACH_PA0_PIN              GPIO_Pin_0
#define FAN_TACH_PA0_PORT             GPIOA

FanConfig_t Config =
{
    3000,       /* TL = 30.00 C */
    5000,       /* TH = 50.00 C */
    20U,        /* S1 = 20 % */
    80U,        /* S2 = 80 % */
    100U,       /* Calculate/apply a new duty every 100 ms */
    5U,         /* Fast rise: 5 percentage points per period */
    1U          /* Slow fall: 1 percentage point per period */
};

static volatile uint16_t s_dma_compare;
static uint16_t s_pwm_period;
static volatile uint8_t s_current_duty_percent;
static volatile uint32_t s_rpm;
static volatile uint32_t s_tach_pulse_count;
static uint16_t s_rpm_elapsed_ms;
static uint32_t s_last_control_ms;
static volatile bool s_fail_safe;

static void FanControl_WriteCompareDma(void)
{
    DMA_Cmd(DMA1_Channel1, DISABLE);
    DMA_ClearFlag(DMA1_FLAG_TC1 | DMA1_FLAG_HT1 | DMA1_FLAG_TE1 |
                  DMA1_FLAG_GL1);
    DMA_SetCurrDataCounter(DMA1_Channel1, 1U);
    DMA_Cmd(DMA1_Channel1, ENABLE);

    while (DMA_GetFlagStatus(DMA1_FLAG_TC1) == RESET)
    {
    }

    DMA_Cmd(DMA1_Channel1, DISABLE);
    DMA_ClearFlag(DMA1_FLAG_TC1 | DMA1_FLAG_HT1 | DMA1_FLAG_TE1 |
                  DMA1_FLAG_GL1);
}

static uint16_t FanControl_MillisecondsToCompare(uint8_t percent)
{
    uint32_t denominator;
    uint32_t compare;

    if (percent == 0U)
    {
        percent = 1U;
    }
    if (percent >= 100U)
    {
        return (uint16_t)(s_pwm_period + 1U);
    }

    denominator = 100U;
    compare = ((uint32_t)(s_pwm_period + 1U) * percent + denominator / 2U) /
              denominator;
    if (compare == 0U)
    {
        compare = 1U;
    }
    return (uint16_t)compare;
}

static void FanControl_ApplyDuty(uint8_t percent)
{
    if (percent == 0U)
    {
        percent = 1U;
    }
    if (percent > 100U)
    {
        percent = 100U;
    }

    s_current_duty_percent = percent;
    s_dma_compare = FanControl_MillisecondsToCompare(percent);
    FanControl_WriteCompareDma();
}

static uint8_t FanControl_MapTemperature(int32_t temperature_milli_c)
{
    int32_t low_milli_c = (int32_t)Config.TL_centi_c * 10;
    int32_t high_milli_c = (int32_t)Config.TH_centi_c * 10;
    int32_t range_periods;
    int32_t duty_range;
    int32_t mapped;

    if (temperature_milli_c > high_milli_c)
    {
        return 100U;
    }
    if (temperature_milli_c < low_milli_c)
    {
        return Config.S1_percent;
    }

    range_periods = high_milli_c - low_milli_c;
    duty_range = (int32_t)Config.S2_percent - (int32_t)Config.S1_percent;
    mapped = (int32_t)Config.S1_percent +
             ((temperature_milli_c - low_milli_c) * duty_range +
              range_periods / 2) /
                 range_periods;

    if (mapped < (int32_t)Config.S1_percent)
    {
        mapped = Config.S1_percent;
    }
    if (mapped > (int32_t)Config.S2_percent)
    {
        mapped = Config.S2_percent;
    }
    return (uint8_t)mapped;
}

static uint8_t FanControl_Slew(uint8_t desired_percent)
{
    uint8_t current = s_current_duty_percent;
    uint8_t step;

    if (desired_percent > current)
    {
        step = Config.rise_step_percent;
        if ((uint8_t)(desired_percent - current) > step)
        {
            return (uint8_t)(current + step);
        }
    }
    else if (desired_percent < current)
    {
        step = Config.fall_step_percent;
        if ((uint8_t)(current - desired_percent) > step)
        {
            return (uint8_t)(current - step);
        }
    }

    return desired_percent;
}

static void FanControl_ForceMaximum(void)
{
    s_fail_safe = true;
    FanControl_ApplyDuty(100U);
}

void FanControl_Init(void)
{
    GPIO_InitTypeDef gpio;
    TIM_TimeBaseInitTypeDef time_base;
    TIM_OCInitTypeDef output_compare;
    DMA_InitTypeDef dma;
    EXTI_InitTypeDef exti;
    NVIC_InitTypeDef nvic;

    FanControl_ResetConfig();
    s_current_duty_percent = 100U;
    s_fail_safe = true;
    s_rpm = 0U;
    s_tach_pulse_count = 0U;
    s_rpm_elapsed_ms = 0U;
    s_last_control_ms = System_GetTick();

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA | RCC_APB2Periph_GPIOB |
                               RCC_APB2Periph_AFIO,
                           ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM3, ENABLE);
    RCC_AHBPeriphClockCmd(RCC_AHBPeriph_DMA1, ENABLE);

    /* PB0 = TIM3_CH3. */
    gpio.GPIO_Pin = GPIO_Pin_0;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    gpio.GPIO_Mode = GPIO_Mode_AF_PP;
    GPIO_Init(GPIOB, &gpio);

    /*
     * HCLK is 72 MHz and APB1 is divided by two, so the TIM3 kernel clock is
     * the same as SystemCoreClock. This avoids dependence on HSE_VALUE.
     */
    s_pwm_period = (uint16_t)(SystemCoreClock /
                                  FAN_PWM_FREQUENCY_HZ -
                              1U);
    s_dma_compare = FanControl_MillisecondsToCompare(100U);

    time_base.TIM_Prescaler = 0U;
    time_base.TIM_CounterMode = TIM_CounterMode_Up;
    time_base.TIM_Period = s_pwm_period;
    time_base.TIM_ClockDivision = TIM_CKD_DIV1;
    time_base.TIM_RepetitionCounter = 0U;
    TIM_TimeBaseInit(TIM3, &time_base);

    output_compare.TIM_OCMode = TIM_OCMode_PWM1;
    output_compare.TIM_OutputState = TIM_OutputState_Enable;
    output_compare.TIM_OutputNState = TIM_OutputNState_Disable;
    output_compare.TIM_Pulse = s_dma_compare;
    /*
     * The external NMOS open-drain stage inverts the PWM. Low polarity keeps
     * the logical duty in Config/UI unchanged while inverting PB0 electrically.
     */
    output_compare.TIM_OCPolarity = TIM_OCPolarity_Low;
    output_compare.TIM_OCNPolarity = TIM_OCNPolarity_High;
    output_compare.TIM_OCIdleState = TIM_OCIdleState_Reset;
    output_compare.TIM_OCNIdleState = TIM_OCNIdleState_Reset;
    TIM_OC3Init(TIM3, &output_compare);
    TIM_OC3PreloadConfig(TIM3, TIM_OCPreload_Enable);
    TIM_ARRPreloadConfig(TIM3, ENABLE);

    DMA_DeInit(DMA1_Channel1);
    dma.DMA_PeripheralBaseAddr = (uint32_t)&TIM3->CCR3;
    dma.DMA_MemoryBaseAddr = (uint32_t)&s_dma_compare;
    dma.DMA_DIR = DMA_DIR_PeripheralDST;
    dma.DMA_BufferSize = 1U;
    dma.DMA_PeripheralInc = DMA_PeripheralInc_Disable;
    dma.DMA_MemoryInc = DMA_MemoryInc_Disable;
    dma.DMA_PeripheralDataSize = DMA_PeripheralDataSize_HalfWord;
    dma.DMA_MemoryDataSize = DMA_MemoryDataSize_HalfWord;
    dma.DMA_Mode = DMA_Mode_Normal;
    dma.DMA_Priority = DMA_Priority_High;
    dma.DMA_M2M = DMA_M2M_Enable;
    DMA_Init(DMA1_Channel1, &dma);
    DMA_Cmd(DMA1_Channel1, DISABLE);

    /*
     * A software-triggered single transfer updates CCR3 when Config changes.
     * DMA1_Channel3 remains available for the OLED's SPI1 TX stream.
     */
    FanControl_WriteCompareDma();
    TIM_Cmd(TIM3, ENABLE);

    /* PA0 = fan tachometer input. */
    gpio.GPIO_Pin = FAN_TACH_PA0_PIN;
    gpio.GPIO_Mode = GPIO_Mode_IPU;
    GPIO_Init(FAN_TACH_PA0_PORT, &gpio);

    GPIO_EXTILineConfig(GPIO_PortSourceGPIOA, GPIO_PinSource0);
    exti.EXTI_Line = EXTI_Line0;
    exti.EXTI_Mode = EXTI_Mode_Interrupt;
    exti.EXTI_Trigger = EXTI_Trigger_Rising;
    exti.EXTI_LineCmd = ENABLE;
    EXTI_Init(&exti);

    nvic.NVIC_IRQChannel = EXTI0_IRQn;
    nvic.NVIC_IRQChannelPreemptionPriority = 1U;
    nvic.NVIC_IRQChannelSubPriority = 1U;
    nvic.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&nvic);
}

bool FanControl_ValidateConfig(void)
{
    if ((Config.TL_centi_c < -4000) || (Config.TH_centi_c > 12500) ||
        ((int32_t)Config.TH_centi_c - (int32_t)Config.TL_centi_c < 100))
    {
        return false;
    }
    if ((Config.S1_percent == 0U) ||
        (Config.S1_percent > Config.S2_percent) ||
        (Config.S2_percent > 100U))
    {
        return false;
    }
    if ((Config.pwm_update_period_ms < 20U) ||
        (Config.pwm_update_period_ms > 5000U))
    {
        return false;
    }
    if ((Config.rise_step_percent == 0U) ||
        (Config.fall_step_percent == 0U))
    {
        return false;
    }
    return true;
}

void FanControl_ResetConfig(void)
{
    Config.TL_centi_c = 3000;
    Config.TH_centi_c = 5000;
    Config.S1_percent = 20U;
    Config.S2_percent = 80U;
    Config.pwm_update_period_ms = 100U;
    Config.rise_step_percent = 5U;
    Config.fall_step_percent = 1U;
}

void FanControl_OnConfigChanged(uint32_t now_ms)
{
    s_last_control_ms = now_ms - Config.pwm_update_period_ms;
}

void FanControl_Task(int32_t temperature_milli_c,
                     bool temperature_link_valid,
                     uint32_t now_ms)
{
    uint8_t desired_percent;

    if (!temperature_link_valid)
    {
        FanControl_ForceMaximum();
        return;
    }

    if ((uint32_t)(now_ms - s_last_control_ms) <
        Config.pwm_update_period_ms)
    {
        return;
    }

    s_last_control_ms = now_ms;
    s_fail_safe = false;
    desired_percent = FanControl_MapTemperature(temperature_milli_c);
    FanControl_ApplyDuty(FanControl_Slew(desired_percent));
}

void FanControl_SysTick(uint32_t now_ms)
{
    uint32_t pulses;
    uint32_t consumed;

    (void)now_ms;
    s_rpm_elapsed_ms++;
    if (s_rpm_elapsed_ms < 1000U)
    {
        return;
    }
    s_rpm_elapsed_ms = 0U;

    pulses = s_tach_pulse_count;
    consumed = pulses;
    s_tach_pulse_count -= consumed;
    s_rpm = pulses * 30U; /* Two pulses per revolution, 60 seconds per minute. */
}

uint8_t FanControl_GetDutyPercent(void)
{
    return s_current_duty_percent;
}

uint32_t FanControl_GetRpm(void)
{
    return s_rpm;
}

bool FanControl_IsFailSafe(void)
{
    return s_fail_safe;
}

void EXTI0_IRQHandler(void)
{
    if (EXTI_GetITStatus(EXTI_Line0) != RESET)
    {
        s_tach_pulse_count++;
        EXTI_ClearITPendingBit(EXTI_Line0);
    }
}
