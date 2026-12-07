#ifndef FAN_CONTROL_H
#define FAN_CONTROL_H

#include <stdbool.h>
#include <stdint.h>

typedef struct
{
    int16_t TL_centi_c;
    int16_t TH_centi_c;
    uint8_t S1_percent;
    uint8_t S2_percent;
    uint16_t pwm_update_period_ms;
    uint8_t rise_step_percent;
    uint8_t fall_step_percent;
} FanConfig_t;

extern FanConfig_t Config;

void FanControl_Init(void);
void FanControl_Task(int32_t temperature_milli_c,
                     bool temperature_link_valid,
                     uint32_t now_ms);
void FanControl_SysTick(uint32_t now_ms);
void FanControl_OnConfigChanged(uint32_t now_ms);

uint8_t FanControl_GetDutyPercent(void);
uint32_t FanControl_GetRpm(void);
bool FanControl_IsFailSafe(void);
bool FanControl_ValidateConfig(void);
void FanControl_ResetConfig(void);

#endif
