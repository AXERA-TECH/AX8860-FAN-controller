#include "temperature_receiver.h"
#include "sys_config.h"

#define FRAME_LENGTH                  9U
#define FRAME_HEADER_0                0xA5U
#define FRAME_HEADER_1                0x5AU

static uint8_t s_window[FRAME_LENGTH];
static uint8_t s_window_count;
static volatile int32_t s_latest_milli_c;
static volatile uint8_t s_latest_ipv4[4];
static volatile uint32_t s_last_valid_ms;
static volatile uint32_t s_rx_bytes;
static volatile uint32_t s_valid_frames;
static volatile uint32_t s_invalid_frames;
static volatile bool s_has_valid_frame;

static uint8_t CRC8_Calculate(const uint8_t *data, uint8_t length)
{
    uint8_t crc = 0U;
    uint8_t i;

    while (length-- != 0U)
    {
        crc ^= *data++;
        for (i = 0U; i < 8U; i++)
        {
            if ((crc & 0x80U) != 0U)
            {
                crc = (uint8_t)((crc << 1U) ^ 0x07U);
            }
            else
            {
                crc <<= 1U;
            }
        }
    }

    return crc;
}

static void TemperatureReceiver_ByteReceived(uint8_t byte)
{
    s_rx_bytes++;

    if (s_window_count < FRAME_LENGTH)
    {
        s_window[s_window_count++] = byte;
    }

    if (s_window_count != FRAME_LENGTH)
    {
        return;
    }

    if ((s_window[0] == FRAME_HEADER_0) &&
        (s_window[1] == FRAME_HEADER_1) &&
        (CRC8_Calculate(s_window, 8U) == s_window[8]))
    {
        int16_t temperature_centi_c =
            (int16_t)((uint16_t)s_window[2] |
                      ((uint16_t)s_window[3] << 8U));

        s_latest_milli_c = (int32_t)temperature_centi_c * 10;
        s_latest_ipv4[0] = s_window[4];
        s_latest_ipv4[1] = s_window[5];
        s_latest_ipv4[2] = s_window[6];
        s_latest_ipv4[3] = s_window[7];
        s_last_valid_ms = System_GetTick();
        s_has_valid_frame = true;
        s_valid_frames++;
    }
    else if ((s_window[0] == FRAME_HEADER_0) &&
             (s_window[1] == FRAME_HEADER_1))
    {
        s_invalid_frames++;
    }

    /*
     * Shift by one byte rather than discarding all nine bytes. This implements
     * the required recovery from the next candidate header after CRC failure.
     */
    {
        uint8_t i;
        for (i = 0U; i < (FRAME_LENGTH - 1U); i++)
        {
            s_window[i] = s_window[i + 1U];
        }
    }
    s_window_count = FRAME_LENGTH - 1U;
}

void TemperatureReceiver_Init(uint32_t baud_rate)
{
    GPIO_InitTypeDef gpio;
    USART_InitTypeDef uart;
    NVIC_InitTypeDef nvic;

    s_window_count = 0U;
    s_latest_milli_c = 0;
    s_latest_ipv4[0] = 0U;
    s_latest_ipv4[1] = 0U;
    s_latest_ipv4[2] = 0U;
    s_latest_ipv4[3] = 0U;
    s_last_valid_ms = 0U;
    s_rx_bytes = 0U;
    s_valid_frames = 0U;
    s_invalid_frames = 0U;
    s_has_valid_frame = false;

    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_USART2, ENABLE);

    /* PA3 is USART2_RX. PA2 remains unused because this link is receive-only. */
    gpio.GPIO_Pin = GPIO_Pin_3;
    gpio.GPIO_Speed = GPIO_Speed_50MHz;
    gpio.GPIO_Mode = GPIO_Mode_IN_FLOATING;
    GPIO_Init(GPIOA, &gpio);

    uart.USART_BaudRate = baud_rate;
    uart.USART_WordLength = USART_WordLength_8b;
    uart.USART_StopBits = USART_StopBits_1;
    uart.USART_Parity = USART_Parity_No;
    uart.USART_HardwareFlowControl = USART_HardwareFlowControl_None;
    uart.USART_Mode = USART_Mode_Rx;
    USART_Init(USART2, &uart);
    USART_SetBaudRate(USART2, System_GetPCLK1Clock(), baud_rate);
    USART_ITConfig(USART2, USART_IT_RXNE, ENABLE);
    USART_Cmd(USART2, ENABLE);

    NVIC_PriorityGroupConfig(NVIC_PriorityGroup_2);
    nvic.NVIC_IRQChannel = USART2_IRQn;
    nvic.NVIC_IRQChannelPreemptionPriority = 2U;
    nvic.NVIC_IRQChannelSubPriority = 1U;
    nvic.NVIC_IRQChannelCmd = ENABLE;
    NVIC_Init(&nvic);
}

bool TemperatureReceiver_GetLatest(int32_t *temperature_milli_c)
{
    if (!s_has_valid_frame)
    {
        return false;
    }

    if (temperature_milli_c != 0)
    {
        *temperature_milli_c = s_latest_milli_c;
    }
    return true;
}

bool TemperatureReceiver_GetIpv4(uint8_t *ipv4)
{
    uint32_t primask;
    bool has_valid_frame;

    if (ipv4 == 0)
    {
        return s_has_valid_frame;
    }

    primask = __get_PRIMASK();
    __disable_irq();
    has_valid_frame = s_has_valid_frame;
    if (has_valid_frame)
    {
        ipv4[0] = s_latest_ipv4[0];
        ipv4[1] = s_latest_ipv4[1];
        ipv4[2] = s_latest_ipv4[2];
        ipv4[3] = s_latest_ipv4[3];
    }
    else
    {
        ipv4[0] = 0U;
        ipv4[1] = 0U;
        ipv4[2] = 0U;
        ipv4[3] = 0U;
    }
    if (primask == 0U)
    {
        __enable_irq();
    }
    return has_valid_frame;
}

uint32_t TemperatureReceiver_GetAgeMs(uint32_t now_ms)
{
    if (!s_has_valid_frame)
    {
        return UINT32_MAX;
    }
    return now_ms - s_last_valid_ms;
}

uint32_t TemperatureReceiver_GetRxBytes(void)
{
    return s_rx_bytes;
}

uint32_t TemperatureReceiver_GetValidFrames(void)
{
    return s_valid_frames;
}

uint32_t TemperatureReceiver_GetInvalidFrames(void)
{
    return s_invalid_frames;
}

void USART2_IRQHandler(void)
{
    if (USART_GetFlagStatus(USART2, USART_FLAG_ORE) != RESET)
    {
        (void)USART_ReceiveData(USART2);
    }

    if (USART_GetITStatus(USART2, USART_IT_RXNE) != RESET)
    {
        TemperatureReceiver_ByteReceived((uint8_t)USART_ReceiveData(USART2));
    }
}
