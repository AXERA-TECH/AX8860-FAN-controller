#include "oled.h"
#include "sys_config.h"

static uint8_t s_framebuffer[OLED_WIDTH * (OLED_HEIGHT / 8U)];

static void OLED_WriteByte(uint8_t byte, bool is_data)
{
    while (SPI_I2S_GetFlagStatus(SPI1, SPI_I2S_FLAG_TXE) == RESET)
    {
    }
    GPIO_ResetBits(OLED_CS_PORT, OLED_CS_PIN);
    if (is_data)
    {
        GPIO_SetBits(OLED_DC_PORT, OLED_DC_PIN);
    }
    else
    {
        GPIO_ResetBits(OLED_DC_PORT, OLED_DC_PIN);
    }

    SPI_I2S_SendData(SPI1, byte);
    while (SPI_I2S_GetFlagStatus(SPI1, SPI_I2S_FLAG_TXE) == RESET)
    {
    }
    while (SPI_I2S_GetFlagStatus(SPI1, SPI_I2S_FLAG_BSY) != RESET)
    {
    }
    GPIO_SetBits(OLED_CS_PORT, OLED_CS_PIN);
}

static void OLED_WriteCommand(uint8_t command)
{
    OLED_WriteByte(command, false);
}

static void OLED_WriteDataDma(const uint8_t *data, uint16_t length)
{
    while (SPI_I2S_GetFlagStatus(SPI1, SPI_I2S_FLAG_BSY) != RESET)
    {
    }

    DMA_Cmd(DMA1_Channel3, DISABLE);
    DMA_ClearFlag(DMA1_FLAG_TC3 | DMA1_FLAG_HT3 | DMA1_FLAG_TE3 |
                  DMA1_FLAG_GL3);
    DMA1_Channel3->CMAR = (uint32_t)data;
    DMA_SetCurrDataCounter(DMA1_Channel3, length);

    GPIO_ResetBits(OLED_CS_PORT, OLED_CS_PIN);
    GPIO_SetBits(OLED_DC_PORT, OLED_DC_PIN);
    DMA_Cmd(DMA1_Channel3, ENABLE);

    while ((DMA_GetFlagStatus(DMA1_FLAG_TC3) == RESET) &&
           (DMA_GetFlagStatus(DMA1_FLAG_TE3) == RESET))
    {
    }

    DMA_Cmd(DMA1_Channel3, DISABLE);
    DMA_ClearFlag(DMA1_FLAG_TC3 | DMA1_FLAG_HT3 | DMA1_FLAG_TE3 |
                  DMA1_FLAG_GL3);
    while (SPI_I2S_GetFlagStatus(SPI1, SPI_I2S_FLAG_BSY) != RESET)
    {
    }
    GPIO_SetBits(OLED_CS_PORT, OLED_CS_PIN);
}

static void OLED_SetPosition(uint8_t x, uint8_t page)
{
    OLED_WriteCommand((uint8_t)(0xB0U + page));
    OLED_WriteCommand((uint8_t)(0x10U | ((x >> 4U) & 0x0FU)));
    OLED_WriteCommand((uint8_t)(x & 0x0FU));
}

void OLED_Init(void)
{
    GPIO_InitTypeDef gpio;
    SPI_InitTypeDef spi;
    DMA_InitTypeDef dma;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA | RCC_APB2Periph_GPIOB |
                               RCC_APB2Periph_AFIO | RCC_APB2Periph_SPI1,
                           ENABLE);
    RCC_AHBPeriphClockCmd(RCC_AHBPeriph_DMA1, ENABLE);

    GPIO_PinRemapConfig(GPIO_Remap_SPI1, DISABLE);

    /* PA4 = software CS and PA6 = reset. */
    gpio.GPIO_Pin = OLED_CS_PIN | OLED_RST_PIN;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    GPIO_Init(OLED_CS_PORT, &gpio);

    /* PA5 = SPI1_SCK and PA7 = SPI1_MOSI. */
    gpio.GPIO_Pin = OLED_CLK_PIN | OLED_DAT_PIN;
    gpio.GPIO_Mode = GPIO_Mode_AF_PP;
    GPIO_Init(OLED_CLK_PORT, &gpio);

    gpio.GPIO_Pin = OLED_DC_PIN;
    gpio.GPIO_Mode = GPIO_Mode_Out_PP;
    GPIO_Init(OLED_DC_PORT, &gpio);

    GPIO_SetBits(OLED_CS_PORT, OLED_CS_PIN | OLED_RST_PIN);
    GPIO_SetBits(OLED_DC_PORT, OLED_DC_PIN);

    spi.SPI_Direction = SPI_Direction_1Line_Tx;
    spi.SPI_Mode = SPI_Mode_Master;
    spi.SPI_DataSize = SPI_DataSize_8b;
    spi.SPI_CPOL = SPI_CPOL_Low;
    spi.SPI_CPHA = SPI_CPHA_1Edge;
    spi.SPI_NSS = SPI_NSS_Soft;
    /* APB2 = 72 MHz, prescaler 8 gives the requested 9 MHz SPI clock. */
    spi.SPI_BaudRatePrescaler = SPI_BaudRatePrescaler_8;
    spi.SPI_FirstBit = SPI_FirstBit_MSB;
    spi.SPI_CRCPolynomial = 7U;
    SPI_Init(SPI1, &spi);
    SPI_BiDirectionalLineConfig(SPI1, SPI_Direction_Tx);

    DMA_DeInit(DMA1_Channel3);
    dma.DMA_PeripheralBaseAddr = (uint32_t)&SPI1->DR;
    dma.DMA_MemoryBaseAddr = (uint32_t)s_framebuffer;
    dma.DMA_DIR = DMA_DIR_PeripheralDST;
    dma.DMA_BufferSize = OLED_WIDTH;
    dma.DMA_PeripheralInc = DMA_PeripheralInc_Disable;
    dma.DMA_MemoryInc = DMA_MemoryInc_Enable;
    dma.DMA_PeripheralDataSize = DMA_PeripheralDataSize_Byte;
    dma.DMA_MemoryDataSize = DMA_MemoryDataSize_Byte;
    dma.DMA_Mode = DMA_Mode_Normal;
    dma.DMA_Priority = DMA_Priority_Medium;
    dma.DMA_M2M = DMA_M2M_Disable;
    DMA_Init(DMA1_Channel3, &dma);
    DMA_Cmd(DMA1_Channel3, DISABLE);

    SPI_I2S_DMACmd(SPI1, SPI_I2S_DMAReq_Tx, ENABLE);
    SPI_Cmd(SPI1, ENABLE);

    GPIO_SetBits(OLED_RST_PORT, OLED_RST_PIN);
    Delay_Ms(20U);
    GPIO_ResetBits(OLED_RST_PORT, OLED_RST_PIN);
    Delay_Ms(20U);
    GPIO_SetBits(OLED_RST_PORT, OLED_RST_PIN);
    Delay_Ms(20U);

    OLED_WriteCommand(0xAEU);
    OLED_WriteCommand(0x00U);
    OLED_WriteCommand(0x10U);
    OLED_WriteCommand(0x40U);
    OLED_WriteCommand(0x81U);
    OLED_WriteCommand(0xCFU);
    OLED_WriteCommand(0xA1U);
    OLED_WriteCommand(0xC8U);
    OLED_WriteCommand(0xA6U);
    OLED_WriteCommand(0xA8U);
    OLED_WriteCommand(0x3FU);
    OLED_WriteCommand(0xD3U);
    OLED_WriteCommand(0x00U);
    OLED_WriteCommand(0xD5U);
    OLED_WriteCommand(0x80U);
    OLED_WriteCommand(0xD9U);
    OLED_WriteCommand(0xF1U);
    OLED_WriteCommand(0xDAU);
    OLED_WriteCommand(0x12U);
    OLED_WriteCommand(0xDBU);
    OLED_WriteCommand(0x40U);
    OLED_WriteCommand(0x20U);
    OLED_WriteCommand(0x02U);
    OLED_WriteCommand(0x8DU);
    OLED_WriteCommand(0x14U);
    OLED_WriteCommand(0xA4U);
    OLED_WriteCommand(0xA6U);
    OLED_WriteCommand(0xAFU);

    OLED_Clear();
    OLED_Flush();
}

void OLED_Clear(void)
{
    uint16_t i;

    for (i = 0U; i < sizeof(s_framebuffer); i++)
    {
        s_framebuffer[i] = 0U;
    }
}

void OLED_Flush(void)
{
    uint8_t page;

    for (page = 0U; page < (OLED_NATIVE_HEIGHT / 8U); page++)
    {
        OLED_SetPosition(0U, page);
        OLED_WriteDataDma(
            &s_framebuffer[(uint16_t)page * OLED_NATIVE_WIDTH],
            OLED_NATIVE_WIDTH);
    }
}

void OLED_DrawPixel(uint8_t x, uint8_t y, bool color)
{
    uint8_t native_x;
    uint8_t native_y;
    uint8_t mask;
    uint16_t index;

    if ((x >= OLED_WIDTH) || (y >= OLED_HEIGHT))
    {
        return;
    }

    /*
     * Logical portrait coordinates are rotated counter-clockwise. The old
     * native top-left becomes the new portrait bottom-left.
     */
    native_x = (uint8_t)(OLED_NATIVE_WIDTH - 1U - y);
    native_y = x;
    mask = (uint8_t)(1U << (native_y & 0x07U));
    index = (uint16_t)(native_y >> 3U) * OLED_NATIVE_WIDTH + native_x;
    if (color)
    {
        s_framebuffer[index] |= mask;
    }
    else
    {
        s_framebuffer[index] &= (uint8_t)~mask;
    }
}

void OLED_DrawLine(uint8_t x0, uint8_t y0, uint8_t x1, uint8_t y1)
{
    int16_t current_x = (int16_t)x0;
    int16_t current_y = (int16_t)y0;
    int16_t target_x = (int16_t)x1;
    int16_t target_y = (int16_t)y1;
    int16_t dx = (target_x > current_x) ?
                     (int16_t)(target_x - current_x) :
                     (int16_t)(current_x - target_x);
    int16_t sx = (current_x < target_x) ? 1 : -1;
    int16_t dy = (target_y > current_y) ?
                     -(int16_t)(target_y - current_y) :
                     -(int16_t)(current_y - target_y);
    int16_t sy = (current_y < target_y) ? 1 : -1;
    int16_t error = dx + dy;

    for (;;)
    {
        int16_t doubled_error;

        if ((current_x >= 0) && (current_x < (int16_t)OLED_WIDTH) &&
            (current_y >= 0) && (current_y < (int16_t)OLED_HEIGHT))
        {
            OLED_DrawPixel((uint8_t)current_x, (uint8_t)current_y, true);
        }
        if ((current_x == target_x) && (current_y == target_y))
        {
            break;
        }
        doubled_error = error * 2;
        if (doubled_error >= dy)
        {
            error += dy;
            current_x += sx;
        }
        if (doubled_error <= dx)
        {
            error += dx;
            current_y += sy;
        }
    }
}

void OLED_DrawRectangle(uint8_t x0, uint8_t y0, uint8_t x1, uint8_t y1)
{
    OLED_DrawLine(x0, y0, x1, y0);
    OLED_DrawLine(x1, y0, x1, y1);
    OLED_DrawLine(x1, y1, x0, y1);
    OLED_DrawLine(x0, y1, x0, y0);
}

void OLED_DrawBitmap(uint8_t x, uint8_t y, uint8_t width, uint8_t height,
                     const uint8_t *bitmap)
{
    uint8_t row_bytes;
    uint8_t row;
    uint8_t column;

    if (bitmap == 0)
    {
        return;
    }

    row_bytes = (uint8_t)((width + 7U) / 8U);
    for (row = 0U; row < height; row++)
    {
        for (column = 0U; column < width; column++)
        {
            uint8_t value =
                bitmap[(uint16_t)row * row_bytes + column / 8U];
            if ((value & (uint8_t)(0x80U >> (column & 0x07U))) != 0U)
            {
                OLED_DrawPixel((uint8_t)(x + column),
                               (uint8_t)(y + row),
                               true);
            }
        }
    }
}

static const uint8_t *OLED_GetGlyph(char character)
{
    static const uint8_t space[5] = {0x00U, 0x00U, 0x00U, 0x00U, 0x00U};
    static const uint8_t unknown[5] = {0x02U, 0x01U, 0x51U, 0x09U, 0x06U};
    static const uint8_t digits[10][5] =
    {
        {0x3EU, 0x51U, 0x49U, 0x45U, 0x3EU},
        {0x00U, 0x42U, 0x7FU, 0x40U, 0x00U},
        {0x42U, 0x61U, 0x51U, 0x49U, 0x46U},
        {0x21U, 0x41U, 0x45U, 0x4BU, 0x31U},
        {0x18U, 0x14U, 0x12U, 0x7FU, 0x10U},
        {0x27U, 0x45U, 0x45U, 0x45U, 0x39U},
        {0x3CU, 0x4AU, 0x49U, 0x49U, 0x30U},
        {0x01U, 0x71U, 0x09U, 0x05U, 0x03U},
        {0x36U, 0x49U, 0x49U, 0x49U, 0x36U},
        {0x06U, 0x49U, 0x49U, 0x29U, 0x1EU}
    };
    static const uint8_t letters[26][5] =
    {
        {0x7EU, 0x11U, 0x11U, 0x11U, 0x7EU},
        {0x7FU, 0x49U, 0x49U, 0x49U, 0x36U},
        {0x3EU, 0x41U, 0x41U, 0x41U, 0x22U},
        {0x7FU, 0x41U, 0x41U, 0x22U, 0x1CU},
        {0x7FU, 0x49U, 0x49U, 0x49U, 0x41U},
        {0x7FU, 0x09U, 0x09U, 0x09U, 0x01U},
        {0x3EU, 0x41U, 0x49U, 0x49U, 0x7AU},
        {0x7FU, 0x08U, 0x08U, 0x08U, 0x7FU},
        {0x00U, 0x41U, 0x7FU, 0x41U, 0x00U},
        {0x20U, 0x40U, 0x41U, 0x3FU, 0x01U},
        {0x7FU, 0x08U, 0x14U, 0x22U, 0x41U},
        {0x7FU, 0x40U, 0x40U, 0x40U, 0x40U},
        {0x7FU, 0x02U, 0x0CU, 0x02U, 0x7FU},
        {0x7FU, 0x04U, 0x08U, 0x10U, 0x7FU},
        {0x3EU, 0x41U, 0x41U, 0x41U, 0x3EU},
        {0x7FU, 0x09U, 0x09U, 0x09U, 0x06U},
        {0x3EU, 0x41U, 0x51U, 0x21U, 0x5EU},
        {0x7FU, 0x09U, 0x19U, 0x29U, 0x46U},
        {0x46U, 0x49U, 0x49U, 0x49U, 0x31U},
        {0x01U, 0x01U, 0x7FU, 0x01U, 0x01U},
        {0x3FU, 0x40U, 0x40U, 0x40U, 0x3FU},
        {0x1FU, 0x20U, 0x40U, 0x20U, 0x1FU},
        {0x3FU, 0x40U, 0x38U, 0x40U, 0x3FU},
        {0x63U, 0x14U, 0x08U, 0x14U, 0x63U},
        {0x07U, 0x08U, 0x70U, 0x08U, 0x07U},
        {0x61U, 0x51U, 0x49U, 0x45U, 0x43U}
    };
    static const uint8_t lowercase_letters[26][5] =
    {
        {0x20U, 0x54U, 0x54U, 0x54U, 0x78U},
        {0x7FU, 0x48U, 0x44U, 0x44U, 0x38U},
        {0x38U, 0x44U, 0x44U, 0x44U, 0x20U},
        {0x38U, 0x44U, 0x44U, 0x48U, 0x7FU},
        {0x38U, 0x54U, 0x54U, 0x54U, 0x18U},
        {0x08U, 0x7EU, 0x09U, 0x01U, 0x02U},
        {0x0CU, 0x52U, 0x52U, 0x52U, 0x3EU},
        {0x7FU, 0x08U, 0x04U, 0x04U, 0x78U},
        {0x00U, 0x44U, 0x7DU, 0x40U, 0x00U},
        {0x20U, 0x40U, 0x44U, 0x3DU, 0x00U},
        {0x7FU, 0x10U, 0x28U, 0x44U, 0x00U},
        {0x00U, 0x41U, 0x7FU, 0x40U, 0x00U},
        {0x7CU, 0x04U, 0x18U, 0x04U, 0x78U},
        {0x7CU, 0x08U, 0x04U, 0x04U, 0x78U},
        {0x38U, 0x44U, 0x44U, 0x44U, 0x38U},
        {0x7CU, 0x14U, 0x14U, 0x14U, 0x08U},
        {0x08U, 0x14U, 0x14U, 0x18U, 0x7CU},
        {0x7CU, 0x08U, 0x04U, 0x04U, 0x08U},
        {0x48U, 0x54U, 0x54U, 0x54U, 0x24U},
        {0x04U, 0x3FU, 0x44U, 0x40U, 0x20U},
        {0x3CU, 0x40U, 0x40U, 0x20U, 0x7CU},
        {0x1CU, 0x20U, 0x40U, 0x20U, 0x1CU},
        {0x3CU, 0x40U, 0x30U, 0x40U, 0x3CU},
        {0x44U, 0x28U, 0x10U, 0x28U, 0x44U},
        {0x0CU, 0x50U, 0x50U, 0x50U, 0x3CU},
        {0x44U, 0x64U, 0x54U, 0x4CU, 0x44U}
    };
    static const uint8_t minus[5] = {0x08U, 0x08U, 0x08U, 0x08U, 0x08U};
    static const uint8_t dot[5] = {0x00U, 0x00U, 0x60U, 0x00U, 0x00U};
    static const uint8_t colon[5] = {0x00U, 0x36U, 0x36U, 0x00U, 0x00U};
    static const uint8_t percent[5] = {0x63U, 0x13U, 0x08U, 0x64U, 0x63U};
    static const uint8_t slash[5] = {0x20U, 0x10U, 0x08U, 0x04U, 0x02U};
    static const uint8_t equal[5] = {0x14U, 0x14U, 0x14U, 0x14U, 0x14U};
    static const uint8_t plus[5] = {0x08U, 0x08U, 0x3EU, 0x08U, 0x08U};
    static const uint8_t degree[5] = {0x06U, 0x09U, 0x09U, 0x06U, 0x00U};
    static const uint8_t underscore[5] = {0x40U, 0x40U, 0x40U, 0x40U, 0x40U};
    static const uint8_t backslash[5] = {0x02U, 0x04U, 0x08U, 0x10U, 0x20U};

    if ((character >= '0') && (character <= '9'))
    {
        return digits[character - '0'];
    }
    if ((character >= 'A') && (character <= 'Z'))
    {
        return letters[character - 'A'];
    }
    if ((character >= 'a') && (character <= 'z'))
    {
        return lowercase_letters[character - 'a'];
    }

    switch (character)
    {
        case ' ':
            return space;
        case '-':
            return minus;
        case '.':
            return dot;
        case ':':
            return colon;
        case '%':
            return percent;
        case '/':
            return slash;
        case '=':
            return equal;
        case '+':
            return plus;
        case '~':
            return degree;
        case '_':
            return underscore;
        case '\\':
            return backslash;
        default:
            return unknown;
    }
}

void OLED_DrawChar(uint8_t x, uint8_t y, char character)
{
    const uint8_t *glyph = OLED_GetGlyph(character);
    uint8_t column;
    uint8_t row;

    for (column = 0U; column < 5U; column++)
    {
        for (row = 0U; row < 7U; row++)
        {
            if ((glyph[column] & (1U << row)) != 0U)
            {
                OLED_DrawPixel((uint8_t)(x + column),
                               (uint8_t)(y + row),
                               true);
            }
        }
    }
}

void OLED_DrawString(uint8_t x, uint8_t y, const char *text)
{
    while ((text != 0) && (*text != '\0'))
    {
        if (x >= OLED_WIDTH)
        {
            break;
        }
        OLED_DrawChar(x, y, *text++);
        if (x > (uint8_t)(OLED_WIDTH - 6U))
        {
            break;
        }
        x = (uint8_t)(x + 6U);
    }
}
