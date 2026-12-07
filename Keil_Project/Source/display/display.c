#include "display.h"
#include "fan_frames.h"
#include "logo_data.h"
#include "oled.h"

static void Display_AppendChar(char *text, uint8_t *length, char character)
{
    if (*length < 20U)
    {
        text[*length] = character;
        (*length)++;
        text[*length] = '\0';
    }
}

static void Display_AppendString(char *text, uint8_t *length,
                                 const char *value)
{
    while ((value != 0) && (*value != '\0'))
    {
        Display_AppendChar(text, length, *value++);
    }
}

static void Display_AppendUnsigned(char *text, uint8_t *length,
                                   uint32_t value)
{
    char digits[10];
    uint8_t count = 0U;

    do
    {
        digits[count++] = (char)('0' + (value % 10U));
        value /= 10U;
    } while ((value != 0U) && (count < sizeof(digits)));

    while (count > 0U)
    {
        Display_AppendChar(text, length, digits[--count]);
    }
}

static void Display_AppendTemperature(char *text, uint8_t *length,
                                      int32_t temperature_milli_c)
{
    int32_t centi_c;

    if (temperature_milli_c < 0)
    {
        Display_AppendChar(text, length, '-');
        temperature_milli_c = -temperature_milli_c;
    }
    centi_c = (temperature_milli_c + 5) / 10;
    Display_AppendUnsigned(text, length, (uint32_t)(centi_c / 100));
    Display_AppendChar(text, length, '.');
    if ((centi_c % 100) < 10)
    {
        Display_AppendChar(text, length, '0');
    }
    Display_AppendUnsigned(text, length, (uint32_t)(centi_c % 100));
}

static void Display_FormatCounter(char *text, uint8_t *length,
                                  const char *label, uint32_t value)
{
    *length = 0U;
    Display_AppendString(text, length, label);
    Display_AppendUnsigned(text, length, value);
    text[*length] = '\0';
}

static void Display_DrawFan(uint32_t now_ms)
{
    uint8_t frame_index =
        (uint8_t)((now_ms / DISPLAY_REFRESH_MS) % FAN_FRAME_COUNT);

    OLED_DrawBitmap((OLED_WIDTH - FAN_FRAME_WIDTH) / 2U,
                    67U,
                    FAN_FRAME_WIDTH,
                    FAN_FRAME_HEIGHT,
                    FanFrames[frame_index]);
}

void Display_Init(void)
{
    OLED_Init();
    Display_UpdateUartDiagnostics(0U, 0U, 0U, false, 0U);
}

void Display_Update(int32_t temperature_milli_c,
                    bool temperature_valid,
                    uint32_t rpm,
                    uint8_t duty_percent,
                    bool fail_safe,
                    uint32_t now_ms)
{
    char line[21];
    uint8_t length;

    OLED_Clear();

    length = 0U;
    Display_AppendString(line, &length, "NUP-Temp:");
    OLED_DrawString(0U, 0U, line);

    length = 0U;
    Display_AppendTemperature(line, &length, temperature_milli_c);
    Display_AppendString(line, &length, "~C");
    OLED_DrawString(0U, 10U, line);

    OLED_DrawString(0U, 25U, "PwmDriver:");
    length = 0U;
    Display_AppendUnsigned(line, &length, duty_percent);
    Display_AppendString(line, &length, " %");
    OLED_DrawString(0U, 35U, line);

    OLED_DrawString(0U, 50U, "FAN:");
    length = 0U;
    Display_AppendUnsigned(line, &length, rpm);
    Display_AppendString(line, &length, " rpm");
    OLED_DrawString(0U, 60U, line);

    (void)temperature_valid;
    (void)fail_safe;
    Display_DrawFan(now_ms);
    OLED_DrawBitmap(0U,
                    OLED_HEIGHT - LOGO_HEIGHT,
                    LOGO_WIDTH,
                    LOGO_HEIGHT,
                    LogoBitmap);
    OLED_Flush();
}

void Display_UpdateUartDiagnostics(uint32_t rx_bytes,
                                   uint32_t valid_frames,
                                   uint32_t invalid_frames,
                                   bool link_ok,
                                   uint32_t now_ms)
{
    static const char loading_glyphs[3] = {'/', '-', '\\'};
    char line[21];
    char loading_text[2];
    uint8_t length;
    char loading = loading_glyphs[(now_ms / 250U) % 3U];

    OLED_Clear();
    OLED_DrawString(0U, 0U, "USART2 DIAG");
    OLED_DrawLine(0U, 12U, OLED_WIDTH - 1U, 12U);

    OLED_DrawString(0U, 20U, "BYTES:");
    Display_FormatCounter(line, &length, "", rx_bytes);
    OLED_DrawString(0U, 30U, line);

    OLED_DrawString(0U, 45U, "VAL-ID:");
    Display_FormatCounter(line, &length, "", valid_frames);
    OLED_DrawString(0U, 55U, line);

    OLED_DrawString(0U, 70U, "CRCERR:");
    Display_FormatCounter(line, &length, "", invalid_frames);
    OLED_DrawString(0U, 80U, line);

    OLED_DrawString(0U, 95U, "LINK-Stus:");
    OLED_DrawString(0U, 105U, link_ok ? "OK" : "WAIT");
    loading_text[0] = loading;
    loading_text[1] = '\0';
    OLED_DrawString(link_ok ? 18U : 30U, 105U, loading_text);
    OLED_Flush();
}
