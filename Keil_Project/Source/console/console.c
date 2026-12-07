#include "console.h"
#include "fan_control.h"
#include "sys_config.h"

#define CONSOLE_RX_BUFFER_SIZE        32U

static volatile uint8_t s_rx_buffer[CONSOLE_RX_BUFFER_SIZE];
static volatile uint8_t s_rx_head;
static volatile uint8_t s_rx_tail;

static void Console_PutCharRaw(char character)
{
    while (USART_GetFlagStatus(USART1, USART_FLAG_TXE) == RESET)
    {
    }
    USART_SendData(USART1, (uint16_t)(uint8_t)character);
}

static void Console_WriteRaw(const char *text)
{
    if (text == 0)
    {
        return;
    }
    while (*text != '\0')
    {
        Console_PutCharRaw(*text++);
    }
}

static void Console_WriteUnsigned(uint32_t value)
{
    char digits[11];
    uint8_t count = 0U;

    do
    {
        digits[count++] = (char)('0' + (value % 10U));
        value /= 10U;
    } while (value != 0U);

    while (count > 0U)
    {
        Console_PutCharRaw(digits[--count]);
    }
}

static void Console_WriteTemperature(int16_t temperature_centi_c)
{
    int32_t value = temperature_centi_c;

    if (value < 0)
    {
        Console_PutCharRaw('-');
        value = -value;
    }
    Console_WriteUnsigned((uint32_t)(value / 100));
    Console_PutCharRaw('.');
    if ((value % 100) < 10)
    {
        Console_PutCharRaw('0');
    }
    Console_WriteUnsigned((uint32_t)(value % 100));
}

void Console_Init(uint32_t baud_rate)
{
    GPIO_InitTypeDef gpio;
    USART_InitTypeDef uart;
    NVIC_InitTypeDef nvic;

    s_rx_head = 0U;
    s_rx_tail = 0U;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA | RCC_APB2Periph_AFIO |
                               RCC_APB2Periph_USART1,
                           ENABLE);

    /* USART1 uses its default PA9 (TX) and PA10 (RX) pins. */
    GPIO_PinRemapConfig(GPIO_Remap_USART1, DISABLE);
    gpio.GPIO_Pin = GPIO_Pin_9;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    gpio.GPIO_Mode = GPIO_Mode_AF_PP;
    GPIO_Init(GPIOA, &gpio);

    gpio.GPIO_Pin = GPIO_Pin_10;
    gpio.GPIO_Mode = GPIO_Mode_IN_FLOATING;
    GPIO_Init(GPIOA, &gpio);

    uart.USART_BaudRate = baud_rate;
    uart.USART_WordLength = USART_WordLength_8b;
    uart.USART_StopBits = USART_StopBits_1;
    uart.USART_Parity = USART_Parity_No;
    uart.USART_HardwareFlowControl = USART_HardwareFlowControl_None;
    uart.USART_Mode = USART_Mode_Rx | USART_Mode_Tx;
    USART_Init(USART1, &uart);
    USART_SetBaudRate(USART1, System_GetPCLK2Clock(), baud_rate);
    USART_ITConfig(USART1, USART_IT_RXNE, ENABLE);
    USART_Cmd(USART1, ENABLE);

    nvic.NVIC_IRQChannel = USART1_IRQn;
    nvic.NVIC_IRQChannelPreemptionPriority = 3U;
    nvic.NVIC_IRQChannelSubPriority = 1U;
    nvic.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&nvic);
}

void Console_Write(const char *text)
{
    uint32_t primask = __get_PRIMASK();

    __disable_irq();
    Console_WriteRaw(text);
    if (primask == 0U)
    {
        __enable_irq();
    }
}

void Console_WriteEmergency(const char *text)
{
    Console_WriteRaw("\r\n");
    Console_WriteRaw(text);
    Console_WriteRaw("\r\n");
}

void Console_PrintConfig(void)
{
    uint32_t primask = __get_PRIMASK();

    __disable_irq();
    Console_WriteRaw("TL=");
    Console_WriteTemperature(Config.TL_centi_c);
    Console_WriteRaw("C TH=");
    Console_WriteTemperature(Config.TH_centi_c);
    Console_WriteRaw("C\r\n");

    Console_WriteRaw("S1=");
    Console_WriteUnsigned(Config.S1_percent);
    Console_WriteRaw("% S2=");
    Console_WriteUnsigned(Config.S2_percent);
    Console_WriteRaw("%\r\n");

    Console_WriteRaw("Update=");
    Console_WriteUnsigned(Config.pwm_update_period_ms);
    Console_WriteRaw("ms Rise=");
    Console_WriteUnsigned(Config.rise_step_percent);
    Console_WriteRaw("% Fall=");
    Console_WriteUnsigned(Config.fall_step_percent);
    Console_WriteRaw("%\r\n");

    if (primask == 0U)
    {
        __enable_irq();
    }
}

void Console_PrintHelp(void)
{
    Console_Write(
        "Commands (single character):\r\n"
        " i=show config, r=defaults, ?=help\r\n"
        " a/A=TL -/+1C, b/B=TH -/+1C\r\n"
        " c/C=S1 -/+5%, d/D=S2 -/+5%\r\n"
        " e/E=update -/+50ms\r\n"
        " f/F=rise -/+1%, g/G=fall -/+1%\r\n");
}

static void Console_AdjustTemperature(int16_t *field, int16_t delta)
{
    int32_t value = (int32_t)*field + delta;

    if (value < -4000)
    {
        value = -4000;
    }
    if (value > 12500)
    {
        value = 12500;
    }
    *field = (int16_t)value;
}

static void Console_PrintResult(bool valid)
{
    if (valid)
    {
        Console_Write("OK\r\n");
    }
    else
    {
        Console_Write("Rejected: invalid Config\r\n");
    }
}

static void Console_AdjustConfig(char command)
{
    FanConfig_t previous = Config;
    bool changed = true;
    int32_t value;

    switch (command)
    {
        case 'a':
            Console_AdjustTemperature(&Config.TL_centi_c, -100);
            break;
        case 'A':
            Console_AdjustTemperature(&Config.TL_centi_c, 100);
            break;
        case 'b':
            Console_AdjustTemperature(&Config.TH_centi_c, -100);
            break;
        case 'B':
            Console_AdjustTemperature(&Config.TH_centi_c, 100);
            break;
        case 'c':
            value = (int32_t)Config.S1_percent - 5;
            Config.S1_percent = (uint8_t)((value < 1) ? 1 : value);
            break;
        case 'C':
            value = (int32_t)Config.S1_percent + 5;
            if (value > Config.S2_percent)
            {
                value = Config.S2_percent;
            }
            Config.S1_percent = (uint8_t)value;
            break;
        case 'd':
            value = (int32_t)Config.S2_percent - 5;
            if (value < Config.S1_percent)
            {
                value = Config.S1_percent;
            }
            Config.S2_percent = (uint8_t)value;
            break;
        case 'D':
            value = (int32_t)Config.S2_percent + 5;
            Config.S2_percent = (uint8_t)((value > 100) ? 100 : value);
            break;
        case 'e':
            value = (int32_t)Config.pwm_update_period_ms - 50;
            Config.pwm_update_period_ms = (uint16_t)((value < 20) ? 20 : value);
            break;
        case 'E':
            value = (int32_t)Config.pwm_update_period_ms + 50;
            Config.pwm_update_period_ms = (uint16_t)((value > 5000) ? 5000 : value);
            break;
        case 'f':
            if (Config.rise_step_percent > 1U)
            {
                Config.rise_step_percent--;
            }
            break;
        case 'F':
            if (Config.rise_step_percent < 100U)
            {
                Config.rise_step_percent++;
            }
            break;
        case 'g':
            if (Config.fall_step_percent > 1U)
            {
                Config.fall_step_percent--;
            }
            break;
        case 'G':
            if (Config.fall_step_percent < 100U)
            {
                Config.fall_step_percent++;
            }
            break;
        case 'r':
            FanControl_ResetConfig();
            break;
        default:
            changed = false;
            break;
    }

    if (!changed)
    {
        return;
    }

    if (!FanControl_ValidateConfig())
    {
        Config = previous;
        Console_PrintResult(false);
        return;
    }

    FanControl_OnConfigChanged(System_GetTick());
    Console_PrintResult(true);
    Console_PrintConfig();
}

bool Console_Process(void)
{
    char command;

    if (s_rx_tail == s_rx_head)
    {
        return false;
    }

    command = (char)s_rx_buffer[s_rx_tail];
    s_rx_tail = (uint8_t)((s_rx_tail + 1U) % CONSOLE_RX_BUFFER_SIZE);

    if ((command == '?') || (command == 'h') || (command == 'H'))
    {
        Console_PrintHelp();
        return true;
    }
    if ((command == 'i') || (command == 'I'))
    {
        Console_PrintConfig();
        return true;
    }
    if ((command == '\r') || (command == '\n') || (command == ' '))
    {
        return true;
    }

    Console_AdjustConfig(command);
    return true;
}

void USART1_IRQHandler(void)
{
    uint8_t next;

    if (USART_GetFlagStatus(USART1, USART_FLAG_ORE) != RESET)
    {
        (void)USART_ReceiveData(USART1);
    }

    if (USART_GetITStatus(USART1, USART_IT_RXNE) != RESET)
    {
        uint8_t byte = (uint8_t)USART_ReceiveData(USART1);
        next = (uint8_t)((s_rx_head + 1U) % CONSOLE_RX_BUFFER_SIZE);
        if (next != s_rx_tail)
        {
            s_rx_buffer[s_rx_head] = byte;
            s_rx_head = next;
        }
    }
}
