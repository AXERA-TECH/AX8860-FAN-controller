#include "watchdog.h"
#include "console.h"
#include "sys_config.h"

#define LSI_FREQUENCY_HZ              40000UL
#define IWDG_MAX_RELOAD               4095UL

static volatile uint32_t s_last_kick_ms;
static volatile bool s_warning_sent;
static bool s_initialized;
static uint32_t s_timeout_ms;
static uint32_t s_warning_advance_ms;

void Watchdog_Init(uint32_t timeout_ms)
{
    const uint16_t prescaler_values[7] =
        {4U, 8U, 16U, 32U, 64U, 128U, 256U};
    const uint16_t prescaler_registers[7] =
        {IWDG_Prescaler_4, IWDG_Prescaler_8, IWDG_Prescaler_16,
         IWDG_Prescaler_32, IWDG_Prescaler_64, IWDG_Prescaler_128,
         IWDG_Prescaler_256};
    uint32_t selected = 6U;
    uint32_t reload = IWDG_MAX_RELOAD;
    uint8_t i;

    if (timeout_ms < 100U)
    {
        timeout_ms = 100U;
    }

    RCC_LSICmd(ENABLE);
    while (RCC_GetFlagStatus(RCC_FLAG_LSIRDY) == RESET)
    {
    }

    for (i = 0U; i < 7U; i++)
    {
        uint32_t ticks =
            (LSI_FREQUENCY_HZ / prescaler_values[i]) * timeout_ms / 1000U;
        if ((ticks > 0U) && (ticks - 1U <= IWDG_MAX_RELOAD))
        {
            selected = i;
            reload = ticks - 1U;
            break;
        }
    }

    IWDG_WriteAccessCmd(IWDG_WriteAccess_Enable);
    IWDG_SetPrescaler(prescaler_registers[selected]);
    IWDG_SetReload((uint16_t)reload);
    IWDG_ReloadCounter();
    IWDG_Enable();

    s_timeout_ms = timeout_ms;
    s_warning_advance_ms = WATCHDOG_WARNING_ADVANCE_MS;
    if (s_warning_advance_ms >= s_timeout_ms)
    {
        s_warning_advance_ms = s_timeout_ms / 5U;
    }

    s_last_kick_ms = System_GetTick();
    s_warning_sent = false;
    s_initialized = true;
}

void Watchdog_Kick(void)
{
    if (!s_initialized)
    {
        return;
    }

    IWDG_ReloadCounter();
    s_last_kick_ms = System_GetTick();
    s_warning_sent = false;
}

void Watchdog_SysTick(uint32_t now_ms)
{
    uint32_t age;

    if (!s_initialized)
    {
        return;
    }

    age = now_ms - s_last_kick_ms;
    if (!s_warning_sent &&
        (age >= (s_timeout_ms - s_warning_advance_ms)))
    {
        s_warning_sent = true;
        Console_WriteEmergency(
            "WATCHDOG: main loop stalled; hardware reset imminent");
    }
}
