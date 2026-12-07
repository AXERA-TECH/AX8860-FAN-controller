#ifndef OLED_H
#define OLED_H

#include <stdbool.h>
#include <stdint.h>

#define OLED_WIDTH                    64U
#define OLED_HEIGHT                   128U
#define OLED_NATIVE_WIDTH             128U
#define OLED_NATIVE_HEIGHT            64U

/*
 * OLED interface used by the supplied 7-pin display through hardware SPI1.
 * PA5/PA7 are SPI1 SCK/MOSI. The user-required PB0 is reserved for PWM,
 * so OLED_DC uses PB1.
 * All board-specific pins are defined here.
 */
#define OLED_CS_PORT                  GPIOA
#define OLED_CS_PIN                   GPIO_Pin_4
#define OLED_CLK_PORT                 GPIOA
#define OLED_CLK_PIN                  GPIO_Pin_5
#define OLED_RST_PORT                 GPIOA
#define OLED_RST_PIN                  GPIO_Pin_6
#define OLED_DAT_PORT                 GPIOA
#define OLED_DAT_PIN                  GPIO_Pin_7
#define OLED_DC_PORT                  GPIOB
#define OLED_DC_PIN                   GPIO_Pin_1

void OLED_Init(void);
void OLED_Clear(void);
void OLED_Flush(void);
void OLED_DrawPixel(uint8_t x, uint8_t y, bool color);
void OLED_DrawLine(uint8_t x0, uint8_t y0, uint8_t x1, uint8_t y1);
void OLED_DrawRectangle(uint8_t x0, uint8_t y0, uint8_t x1, uint8_t y1);
void OLED_DrawBitmap(uint8_t x, uint8_t y, uint8_t width, uint8_t height,
                     const uint8_t *bitmap);
void OLED_DrawChar(uint8_t x, uint8_t y, char character);
void OLED_DrawString(uint8_t x, uint8_t y, const char *text);

#endif
