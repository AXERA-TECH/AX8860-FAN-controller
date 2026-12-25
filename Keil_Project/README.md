# AX8860 风扇控制器

## 1. 项目概述

本项目基于 STM32F103C8T6，通过 USART2 接收温度数据，计算风扇目标转速，使用 PWM
驱动风扇，并在 0.96 英寸 OLED 上显示温度、PWM 占空比、实测转速和动画。

- Keil 工程：`STM32F103_FanController.uvprojx`
- 目标器件：STM32F103C8T6，64 KB Flash，20 KB RAM
- 系统时钟为 64 MHz，使用内部 8 MHz RC 振荡器（HSI），无需外部晶振。
- PLL 输入为 HSI 二分频，输出为 `8 MHz / 2 × 16 = 64 MHz`。
- OLED：SSD1306 兼容 128x64 面板，逻辑纵屏 64x128
- 当前固件大小：Code 9268 B，RO-data 8160 B，RAM 2824 B

## 2. 模块划分

| 模块 | 目录 | 主要文件 | 功能 |
|---|---|---|---|
| 主程序与系统 | `Source/main` | `main.c`, `sys_config.c/.h` | 时钟、SysTick、初始化顺序和主循环调度 |
| 温度接收 | `Source/temperature_receiver` | `temperature_receiver.c/.h` | USART2 中断接收、帧解析、CRC、超时统计 |
| 风扇控制 | `Source/fan_control` | `fan_control.c/.h` | PWM、DMA 占空比更新、PA0 测速、温度映射 |
| 屏幕显示 | `Source/display` | `display.c/.h`, `oled.c/.h`, `fan_frames.c/.h`, `logo_data.c/.h` | OLED 底层、纵向 UI、字库和预生成图像 |
| 串口控制台 | `Source/console` | `console.c/.h` | USART1 单字符命令和调试日志 |
| 看门狗 | `Source/watchdog` | `watchdog.c/.h` | IWDG 初始化、喂狗和超时前告警 |

## 3. 引脚分配

| 功能 | 引脚 | 模式/外设 | 说明 |
|---|---|---|---|
| 风扇测速输入 | PA0 | 上拉输入，EXTI0 | 上升沿计数，二脉冲/转 |
| USART2_TX | PA2 | 未使用 | 当前温度链路只接收 |
| USART2_RX | PA3 | USART2_RX，浮空输入 | 115200、8N1、无流控 |
| OLED CS | PA4 | GPIO 推挽输出 | 软件片选 |
| OLED D0/CLK | PA5 | SPI1_SCK | 8 MHz |
| OLED RES | PA6 | GPIO 推挽输出 | 低电平复位 |
| OLED D1/MOSI | PA7 | SPI1_MOSI | 屏幕数据输出 |
| USART1_TX | PA9 | USART1_TX | 控制台输出/看门狗日志 |
| USART1_RX | PA10 | USART1_RX | 单字符命令输入 |
| 风扇 PWM | PB0 | TIM3_CH3 | 25 kHz，低极性输出，经外部 NMOS 开漏极反相 |
| OLED DC | PB1 | GPIO 推挽输出 | 命令/数据选择 |
| SWDIO/SWCLK | PA13/PA14 | SWD | 下载与调试 |

## 4. 每个模块使用的外设单元

| 模块 | 使用的外设资源 |
|---|---|
| 温度接收 | GPIOA、USART2、USART2_IRQn、SysTick 时间戳 |
| 风扇控制 | GPIOA/GPIOB、AFIO、TIM3_CH3、DMA1_Channel1、EXTI0、NVIC、SysTick |
| 屏幕显示 | GPIOA/GPIOB、AFIO、SPI1、DMA1_Channel3、DMA1_Channel1 共享 DMA1 |
| 串口控制台 | GPIOA、USART1、USART1_IRQn、NVIC |
| 看门狗 | LSI、IWDG、SysTick、USART1 告警输出 |
| 系统时钟 | RCC、FLASH、SysTick |

### 4.1 DMA 资源分配

| DMA 通道 | 用途 | 工作方式 |
|---|---|---|
| DMA1_Channel1 | 更新 `TIM3->CCR3` | Config 更新时软件触发的单次 DMA |
| DMA1_Channel3 | SPI1_TX 屏幕数据 | 每页 128 字节，普通模式，发送完重新装载 |

SPI1_TX 和 TIM3_UPDATE 原生都映射到 DMA1_Channel3，因此风扇占空比不再使用循环
TIM3_UPDATE DMA，而改为单次 DMA 写入 CCR3，避免通道冲突。

## 5. 实现逻辑

### 5.1 启动与主循环

初始化顺序：

1. 复位后 `SystemInit()` 保持 HSI，进入 `main()` 后由 `Clock_Init()` 切换到 64 MHz PLL 并更新 `SystemCoreClock`。
2. 初始化 USART1 控制台，配置 1 ms SysTick（每次计数 64000 个内核时钟周期）。
3. 初始化 OLED、SPI1 和显示 DMA。
4. 初始化 TIM3 PWM、风扇 DMA、PA0 测速。
5. 初始化 USART2 接收和 IWDG。
6. 主循环处理控制台命令、温度有效性、风扇任务、屏幕刷新和喂狗。

HCLK 和 PCLK2 均为 64 MHz，PCLK1 为 32 MHz。USART1 和 USART2 均配置为
`115200, 8N1`，对应的 BRR 分别为 `0x022C` 和 `0x0116`。按标称 HSI 频率计算，
两路实际波特率均约为 115108 bit/s，分频误差约为 −0.08%。HSI 随温度和电压的漂移
也会影响串口、PWM 和屏幕刷新周期。

### 5.2 USART2 温度协议

USART2 参数为 `115200, 8N1`，只接收。每帧固定 9 字节：

| 偏移 | 长度 | 内容 |
|---|---:|---|
| 0 | 1 | `0xA5` |
| 1 | 1 | `0x5A` |
| 2 | 2 | 温度 x100，`int16_t` 小端 |
| 4 | 4 | 本机 IPv4 地址，逐字节发送；无有效 IP 时为 `00 00 00 00` |
| 8 | 1 | 字节 0～7 的 CRC-8 |

CRC 参数为多项式 `0x07`、初值 `0x00`、不反射、最终异或 `0x00`。解析器使用逐字节
滑动窗口收齐 9 字节；校验通过后同时更新温度和 IPv4 地址，CRC 失败后从下一个字节
继续寻找新的 `A5 5A` 候选帧头。

例如最高温度 33.85°C、IP 为 `10.126.29.209` 时：

```text
A5 5A 39 0D 0A 7E 1D D1 2C
```

- 温度字段 `39 0D`：`0x0D39 = 3385`，即 33.85°C。
- IP 字段 `0A 7E 1D D1`：10.126.29.209。
- CRC 字段 `2C`。

接收诊断计数：

- `BYTES`：USART2 收到的总字节数。
- `VAL-ID`：通过帧头和 CRC 的有效帧数。
- `CRCERR`：识别到 `A5 5A` 但 CRC 校验失败的帧数。
- 连续 1 秒没有有效帧时进入失效保护。

### 5.3 风扇控制

APB1 使用二分频，TIM3 时钟为 `2 × PCLK1 = 64 MHz`。
设置 `PSC = 0`、`ARR = 2559`，PWM 频率为 `64 MHz / 2560 = 25 kHz`。

`FanConfig_t Config` 保存在 `Source/fan_control/fan_control.c`。

| 参数 | 默认值 | 说明 |
|---|---:|---|
| `TL_centi_c` | 3000 | 30.00 C |
| `TH_centi_c` | 5000 | 50.00 C |
| `S1_percent` | 20 | TL 及以下的最低占空比 |
| `S2_percent` | 80 | TH 附近的线性最高占空比 |
| `pwm_update_period_ms` | 100 | 普通控制更新周期 |
| `rise_step_percent` | 5 | 每周期最大上升步进 |
| `fall_step_percent` | 1 | 每周期最大下降步进 |

控制策略：

- 温度低于 TL：S1。
- TL 到 TH：在 S1、S2 之间线性映射。
- 温度高于 TH：100%。
- 目标变化时应用快升慢降限速。
- 串口失联或协议持续无效超过 1 秒：立即强制 100%。
- 正常控制占空比严格限制在 1% 到 100%，不会写入 0%。
- 外部 NMOS 开漏驱动会反相 PWM，因此 TIM3_CH3 使用低极性输出；软件和 UI 中显示的
  占空比仍是反相前的逻辑占空比。

测速逻辑为 PA0 上升沿计数，每秒读取一次脉冲数：

```text
RPM = pulses_per_second / 2 * 60 = pulses_per_second * 30
```

### 5.4 OLED 显示

- SPI1 工作于主机模式，SPI Mode 0，MSB First，8 位数据。
- APB2 为 64 MHz，SPI 分频系数为 8，SCK 频率为 8 MHz。
- 帧缓存大小为 128x64 / 8 = 1024 字节。
- 逻辑坐标转换为 64x128 纵向界面，原横屏左上角对应新界面左下角。
- 屏幕刷新周期为 40 ms，即 25 Hz。
- 字库同时包含 26 个 5x7 大写字母和 26 个 5x7 小写字母。
- 字符横向步进 6 像素，行距 10 像素，分组空行 5 像素。

### 5.5 USART1 控制台

USART1 使用 PA9/PA10，接收单字符命令，不要求回车。配置修改后会进行合法性检查，
无效配置会恢复修改前值。

### 5.6 看门狗

- IWDG 默认超时 5000 ms。
- 主循环每次完成任务后喂狗。
- SysTick 在超时前约 1 秒检查主循环心跳，并通过 USART1 输出告警。
- IWDG 没有独立的硬件预超时中断；若全局中断已关闭，UART 告警也无法执行，最终由
  硬件 IWDG 复位。

## 6. Config 与 USART1 命令

| 命令 | 功能 |
|---|---|
| `i` 或 `I` | 显示 Config |
| `?` 或 `h`/`H` | 显示帮助 |
| `a` / `A` | TL 减/加 1 C |
| `b` / `B` | TH 减/加 1 C |
| `c` / `C` | S1 减/加 5% |
| `d` / `D` | S2 减/加 5% |
| `e` / `E` | 更新周期减/加 50 ms |
| `f` / `F` | 升速步进减/加 1% |
| `g` / `G` | 降速步进减/加 1% |
| `r` | 恢复默认 Config |

## 7. UI 介绍

### 7.1 断联/等待界面

无有效温度帧时显示诊断页：

```text
USART2 DIAG
-------------
BYTES:
计数

VAL-ID:
计数

CRCERR:
计数

LINK-Stus:
WAIT / - \
```

`/`、`-`、`\` 每 250 ms 切换一次。标题下方空行中心有一条 1 像素横线。

![断联/等待界面](Docments/ui_wait.png)

### 7.2 正常运行界面

```text
IPv4:
192.168.2.5

NUP-Temp:
50.25°C

FAN: 100%
0 rpm

[48x48 风扇动画]
[64x13 AX8860 Logo]
```

- IP 行先按“每个数字字符 5 像素、每个 `.` 占 1 像素”计算有效宽度 `A`，剩余空白
  `B=64-A`。先在每个 `.` 后插入 1 列空白，若 `B` 仍有剩余，再按从左到右顺序循环在
  数字字符后各插入 1 列空白，直到填满 64 列；占位符 `--.--.--.--` 使用同一布局规则。
- 有效帧中的 IP 为 `00 00 00 00` 时显示 `--.--.--.--`。
- 温度保留两位小数。
- `FAN: 100%` 中的占空比为整数，下一行显示整数 RPM。
- 风扇图标从 `y=67` 开始，占用 48 像素高。
- Logo 位于 `y=115..127`，占用底部 13 像素。

![正常运行界面](Docments/ui_runtime.png)

### 7.3 图像数据

风扇动画：

- 来源：`Docments/风扇.bmp`
- 尺寸：48x48
- 帧数：25
- 编码：1bpp，每帧 288 字节
- 总数据：7200 字节
- 旋转步进：14.4 度
- 映射：源图黑色像素 -> OLED 白色像素
- 运行时只查询 `FanFrames[(now_ms / 40) % 25]`，不执行实时旋转

Logo：

- 来源：`Docments/logo.bmp`
- 尺寸：64x13
- 编码：1bpp，共 104 字节
- 映射：源图白色像素 -> OLED 黑色，非白像素 -> OLED 白色

图像生成脚本：

- `Tools/generate_fan_frames.py`
- `Tools/generate_logo.py`

## 8. 构建与下载

### 8.1 Keil 构建

打开 `STM32F103_FanController.uvprojx`，选择 `FanControl` Target 后 Build。

输出：

```text
Output/Objects/STM32F103_FanController.axf
Output/Objects/STM32F103_FanController.hex
```

### 8.2 J-Link 下载

- `Tools/jlink_connect.jlink`：连接和识别目标
- `Tools/jlink_flash.jlink`：擦除、下载、校验并运行

命令行示例：

```powershell
JLink.exe -device STM32F103C8 -if SWD -speed 4000 `
  -autoconnect 1 -ExitOnError 1 `
  -CommanderScript .\Tools\jlink_flash.jlink
```

## 9. 协议测试与排查

协议测试向量：

| 帧 | 预期/结果 |
|---|---|
| `A5 5A 39 0D 0A 7E 1D D1 2C` | 33.85 C，IP 10.126.29.209 |
| `A5 5A C4 09 00 00 00 00 0E` | 25.00 C，无有效 IP |
| `A5 5A B8 0B C0 A8 02 05 70` | 30.00 C，IP 192.168.2.5 |
| `A5 5A A1 13 C0 A8 02 05 A3` | 50.25 C，IP 192.168.2.5 |
| `A5 5A C4 09 00 00 00 00 00` | CRC 错误，不更新温度和 IP |
| `00 FF A5 5A C4 09 00 00 00 00 0E` | 重同步后得到 25.00 C 和 0.0.0.0 |

CRC 自测：

- `A5 5A 39 0D 0A 7E 1D D1` 的 CRC 为 `0x2C`
- ASCII `123456789` 的 CRC-8 为 `0xF4`

诊断建议：

| 现象 | 排查方向 |
|---|---|
| `BYTES` 不增长 | PA3、USART2 中断、波特率、发送端连线 |
| `BYTES` 增长但 `VAL-ID=0` | `A5 5A` 帧头、字节顺序、帧长 |
| `CRCERR` 增长 | CRC 算法、CRC 字节和参与计算的数据范围 |
| 计数周期性归零 | IWDG 复位或供电复位 |

## 10. 其他说明

- OLED 接口没有 MISO，因此无法读取屏幕应答或控制器 ID。
- 屏幕按 SysTick 每 40 ms 更新一次。8 MHz SPI 传输一帧 1024 字节的像素数据需要 1.024 ms，另有命令和 DMA 设置开销。
- 风冷安全策略优先：无有效温度数据时按最大功率运行。
- 若修改风扇/Logo 位图，请重新运行对应生成脚本，再将生成的 C 文件加入工程。
