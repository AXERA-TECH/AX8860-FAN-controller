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

static bool Display_Ipv4IsAllZero(const uint8_t *ipv4)
{
    return (ipv4[0] == 0U) &&
           (ipv4[1] == 0U) &&
           (ipv4[2] == 0U) &&
           (ipv4[3] == 0U);
}

static void Display_AppendIpToken(char *tokens, bool *is_dot,
                                  uint8_t *count, char token, bool dot)
{
    tokens[*count] = token;
    is_dot[*count] = dot;
    (*count)++;
}

static uint8_t Display_BuildIpv4Tokens(const uint8_t *ipv4,
                                       bool placeholder,
                                       char *tokens,
                                       bool *is_dot)
{
    uint8_t count = 0U;
    uint8_t octet;
    uint8_t value;

    for (octet = 0U; octet < 4U; octet++)
    {
        if (placeholder)
        {
            Display_AppendIpToken(tokens, is_dot, &count, '-', false);
            Display_AppendIpToken(tokens, is_dot, &count, '-', false);
        }
        else
        {
            value = ipv4[octet];
            if (value >= 100U)
            {
                Display_AppendIpToken(tokens, is_dot, &count,
                                      (char)('0' + value / 100U), false);
            }
            if (value >= 10U)
            {
                Display_AppendIpToken(tokens, is_dot, &count,
                                      (char)('0' + (value / 10U) % 10U),
                                      false);
            }
            Display_AppendIpToken(tokens, is_dot, &count,
                                  (char)('0' + (value % 10U)), false);
        }

        if (octet < 3U)
        {
            Display_AppendIpToken(tokens, is_dot, &count, '.', true);
        }
    }
    return count;
}

static void Display_DrawIpv4Formatted(uint8_t y,
                                      const uint8_t *ipv4,
                                      bool placeholder)
{
    char tokens[16];
    bool is_dot[16];
    uint8_t gaps[16];
    uint8_t count;
    uint8_t char_count;
    uint8_t remaining;
    uint8_t i;
    uint8_t x = 0U;
    bool allocated;

    count = Display_BuildIpv4Tokens(ipv4, placeholder, tokens, is_dot);
    char_count = (uint8_t)(count - 3U);
    /* A = 5 pixels per character + 3 one-column separators. */
    remaining = (uint8_t)(OLED_WIDTH - (char_count * 5U + 3U));
    for (i = 0U; i < count; i++)
    {
        gaps[i] = 0U;
    }

    /* Every separator receives one blank column first, left to right. */
    for (i = 0U; (i < count) && (remaining > 0U); i++)
    {
        if (is_dot[i])
        {
            gaps[i]++;
            remaining--;
        }
    }

    /* Remaining columns go after characters in left-to-right rounds. */
    while (remaining > 0U)
    {
        allocated = false;
        for (i = 0U; (i < count) && (remaining > 0U); i++)
        {
            if (!is_dot[i])
            {
                gaps[i]++;
                remaining--;
                allocated = true;
            }
        }
        if (!allocated)
        {
            break;
        }
    }

    for (i = 0U; i < count; i++)
    {
        if (is_dot[i])
        {
            OLED_DrawPixel(x, (uint8_t)(y + 5U), true);
            OLED_DrawPixel(x, (uint8_t)(y + 6U), true);
            x++;
        }
        else
        {
            OLED_DrawChar(x, y, tokens[i]);
            x = (uint8_t)(x + 5U);
        }
        x = (uint8_t)(x + gaps[i]);
    }
}

void Display_Init(void)
{
    OLED_Init();
    Display_UpdateUartDiagnostics(0U, 0U, 0U, false, 0U);
}

void Display_Update(int32_t temperature_milli_c,
                    bool temperature_valid,
                    const uint8_t *ipv4,
                    uint32_t rpm,
                    uint8_t duty_percent,
                    bool fail_safe,
                    uint32_t now_ms)
{
    char line[21];
    uint8_t length;

    OLED_Clear();

    OLED_DrawString(0U, 0U, "IPv4:");
    if (ipv4 != 0)
    {
        if (Display_Ipv4IsAllZero(ipv4))
        {
            Display_DrawIpv4Formatted(10U, ipv4, true);
        }
        else
        {
            Display_DrawIpv4Formatted(10U, ipv4, false);
        }
    }

    length = 0U;
    Display_AppendString(line, &length, "NUP-Temp:");
    OLED_DrawString(0U, 25U, line);

    length = 0U;
    Display_AppendTemperature(line, &length, temperature_milli_c);
    Display_AppendString(line, &length, "~C");
    OLED_DrawString(0U, 35U, line);

    length = 0U;
    Display_AppendString(line, &length, "FAN: ");
    Display_AppendUnsigned(line, &length, duty_percent);
    Display_AppendChar(line, &length, '%');
    OLED_DrawString(0U, 50U, line);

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
