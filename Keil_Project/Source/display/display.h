#ifndef DISPLAY_H
#define DISPLAY_H

#include <stdbool.h>
#include <stdint.h>

#define DISPLAY_REFRESH_MS            40U

void Display_Init(void);
void Display_Update(int32_t temperature_milli_c,
                    bool temperature_valid,
                    const uint8_t *ipv4,
                    uint32_t rpm,
                    uint8_t duty_percent,
                    bool fail_safe,
                    uint32_t now_ms);
void Display_UpdateUartDiagnostics(uint32_t rx_bytes,
                                   uint32_t valid_frames,
                                   uint32_t invalid_frames,
                                   bool link_ok,
                                   uint32_t now_ms);

#endif
