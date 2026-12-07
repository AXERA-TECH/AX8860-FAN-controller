#ifndef SYS_CONFIG_H
#define SYS_CONFIG_H

#include <stdbool.h>
#include <stdint.h>
#include "stm32f10x.h"

/*
 * The requirement specifies an 8 MHz crystal. The supplied schematic shows
 * a 12 MHz crystal, so this is intentionally a single, visible setting.
 */
#define BOARD_HSE_HZ                  8000000UL
#define SYSTEM_CLOCK_HZ               72000000UL

void Clock_Init(void);
uint32_t System_GetTick(void);
uint32_t System_GetPCLK1Clock(void);
uint32_t System_GetPCLK2Clock(void);
void USART_SetBaudRate(USART_TypeDef *usart, uint32_t peripheral_clock,
                       uint32_t baud_rate);
void Delay_Ms(uint32_t delay_ms);

#endif
