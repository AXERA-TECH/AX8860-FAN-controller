#include <stdbool.h>
#include <stdint.h>
#include "console.h"
#include "display.h"
#include "fan_control.h"
#include "sys_config.h"
#include "temperature_receiver.h"
#include "watchdog.h"

int main(void)
{
    int32_t temperature_milli_c = 0;
    uint32_t now;
    uint32_t last_display_ms = 0U;
    bool temperature_valid;
    uint8_t ipv4[4];

    Clock_Init();
    Console_Init(115200U);
    SysTick_Config(SystemCoreClock / 1000U);

    Console_Write("\r\nAX8860 fan controller\r\n");
    Console_Write("Build: " __DATE__ " " __TIME__ "\r\n");

    Display_Init();
    FanControl_Init();
    TemperatureReceiver_Init(115200U);
    Watchdog_Init(WATCHDOG_TIMEOUT_MS);

    Console_PrintHelp();
    Console_PrintConfig();

    for (;;)
    {
        uint8_t commands = 0U;

        while ((commands < 8U) && Console_Process())
        {
            commands++;
        }

        now = System_GetTick();
        temperature_valid =
            TemperatureReceiver_GetLatest(&temperature_milli_c) &&
            (TemperatureReceiver_GetAgeMs(now) < TEMPERATURE_LINK_TIMEOUT_MS);
        (void)TemperatureReceiver_GetIpv4(ipv4);

        FanControl_Task(temperature_milli_c, temperature_valid, now);

        if ((uint32_t)(now - last_display_ms) >= DISPLAY_REFRESH_MS)
        {
            last_display_ms = now;
            if (temperature_valid)
            {
                Display_Update(temperature_milli_c,
                               true,
                               ipv4,
                               FanControl_GetRpm(),
                               FanControl_GetDutyPercent(),
                               FanControl_IsFailSafe(),
                               now);
            }
            else
            {
                Display_UpdateUartDiagnostics(
                    TemperatureReceiver_GetRxBytes(),
                    TemperatureReceiver_GetValidFrames(),
                    TemperatureReceiver_GetInvalidFrames(),
                    false,
                    now);
            }
        }

        Watchdog_Kick();
    }
}
