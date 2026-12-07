#ifndef CONSOLE_H
#define CONSOLE_H

#include <stdbool.h>
#include <stdint.h>

void Console_Init(uint32_t baud_rate);
bool Console_Process(void);
void Console_Write(const char *text);
void Console_WriteEmergency(const char *text);
void Console_PrintHelp(void);
void Console_PrintConfig(void);

#endif
