#ifndef SYS_CONFIG_H
#define SYS_CONFIG_H

#include <stdbool.h>
#include <stdint.h>
#include "stm32f10x.h"

void Clock_Init(void);
uint32_t System_GetTick(void);
uint32_t System_GetPCLK1Clock(void);
uint32_t System_GetPCLK2Clock(void);
void USART_SetBaudRate(USART_TypeDef *usart, uint32_t peripheral_clock,
                       uint32_t baud_rate);
void Delay_Ms(uint32_t delay_ms);

#endif
