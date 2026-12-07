#ifndef TEMPERATURE_RECEIVER_H
#define TEMPERATURE_RECEIVER_H

#include <stdbool.h>
#include <stdint.h>

#define TEMPERATURE_LINK_TIMEOUT_MS   1000U

void TemperatureReceiver_Init(uint32_t baud_rate);
bool TemperatureReceiver_GetLatest(int32_t *temperature_milli_c);
uint32_t TemperatureReceiver_GetAgeMs(uint32_t now_ms);
uint32_t TemperatureReceiver_GetRxBytes(void);
uint32_t TemperatureReceiver_GetValidFrames(void);
uint32_t TemperatureReceiver_GetInvalidFrames(void);

#endif
