# AX8860 散热风扇外挂温度转速控制器

本项目为 AX8860P 提供一套外挂式主动自适应调速散热方案：AX8860P 将四路
`thermal_npu0`～`thermal_npu3` 中的最高温度通过 UART2 发给
STM32F103C8T6；控制器根据温度调节风扇 PWM，采集实测转速，并在
128×64 OLED 上显示温度、PWM 、转速以及IPv4地址。

## 硬件安装与接线

![安装接线图](./Keil_Project/Docments/hardware-install.png)

安装前核对拨码开关 `S1704` 的状态，确认IO 已经连接到UART2-TXD 

操作前请关闭设备电源，并核对 `POWER_IN`、`FAN_DRIVE`、`USART2`
及排线的引脚定义。

1. 拆下固定风扇的四颗 M3×25 mm 螺丝。
2. 将转速控制器 PCB 盖在风扇上，元器件一面朝下，屏幕朝上,使用四颗 M3×25 mm 螺丝一起固定风扇和PCB。
3. 将风扇 4 Pin 插头插入控制器的 `FAN_DRIVE` 插座。
4. 使用排线(4线)将AX8860 开发板上的风扇插座 `J3204` 连接到控制器的 `POWER_IN`插座。
5. 使用排线(5线)将AX8860 开发板上的串口2排针`J3305` 连接到控制器的 `USART2` 插座。
   *串口2排针无防呆，排线上黑色对应它的GND*
6. 确认电源、地线和温度通信链路正确后，再上电检查 OLED 与风扇动作。


## 主要功能

- 四路 NPU 温度取最大值，上报频率支持 1～100 帧/s。
- 30～50°C 默认线性温控，不高于 30°C 保持 20%，高于 50°C 全速运行。
- 1 秒内收不到有效温度帧时自动进入 100% PWM 失效保护。
- 25 kHz PWM 驱动风扇，通过 FG/测速信号计算 RPM。
- OLED 显示实时温度、PWM、风扇转速、运行状态及风扇动画。
- OLED 显示主板IP地址
- 板端 systemd 服务可开机自启；PC 工具支持协议监视、故障注入和主板模拟。
- 控制器和开发板断联时会使用 100% 占空比（最大功率）驱动风扇，这是固件的兜底保护策略。


## 开发资料

工程同时包含AX8860板端温度上报服务、Windows 串口监视/主板模拟工具、STM32
固件和 PCB/原理图资料，可用于设备部署、联调及故障排查。

### 目录结构

```text
AX8860_FAN/
├── ax8860-uart2-temperature_services/
│   └── README.md       AX8860 板端 UART2 温度上报服务及部署说明
├── ax8860-UI-PC/
│   └── README.md       温度监视器、主板模拟器及协议调试说明
├── Keil_Project/
│   └── README.md       转速控制器 STM32 固件、构建和烧录说明
└── PCB_SCH/            PCB 工程、原理图和板框资料（无独立 README）
```

## 子目录文档

| 子目录 | README | 用途 |
|---|---|---|
| `ax8860-uart2-temperature_services/` | [README.md](ax8860-uart2-temperature_services/README.md) | AX8860 板端温度上报服务、UART2 启停和部署 |
| `ax8860-UI-PC/` | [README.md](ax8860-UI-PC/README.md) | Windows 串口监视、主板模拟和协议测试 |
| `Keil_Project/` | [README.md](Keil_Project/README.md) | STM32 控制器固件、引脚、协议、构建和烧录 |
| `PCB_SCH/` | 无 | PCB 和原理图，使用立创 EDA 及相关查看工具打开 |

