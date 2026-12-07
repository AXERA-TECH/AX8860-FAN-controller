#ifndef WATCHDOG_H
#define WATCHDOG_H

#include <stdint.h>

#define WATCHDOG_TIMEOUT_MS           5000U
#define WATCHDOG_WARNING_ADVANCE_MS   1000U

void Watchdog_Init(uint32_t timeout_ms);
void Watchdog_Kick(void);
void Watchdog_SysTick(uint32_t now_ms);

#endif
