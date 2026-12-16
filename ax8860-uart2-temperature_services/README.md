# AX8860P UART2 温度与 IP 上报

在 AX8860P 上用运行时设备树 overlay 启用 UART2，再通过 `/dev/ttyS2` 发送四路 NPU 中的最高温度和本机 IPv4 地址。发送速率可设为 **1～100 帧/s** 的整数，默认 **10 帧/s**。UART2 使用 `GPIO1_A07`（TX）和 `GPIO1_A06`（RX）。板端与 STM32 共地，板端 TX 接 STM32 RX，电平按各自接口规格匹配。

配套内核驱动为 `ax-apb-uart`。本工程已在 AX8860P 的 Linux `6.18.33` BSP 上验证。分发到其他板子前，确认板卡已引出这两根脚，并且同一板级设计上的 eMMC 电源、QSPI、网口管理信号和 PWM 未占用这两根脚。

## 分发与部署

目标板需要运行 systemd，内核需要支持模块和运行时设备树 overlay。请准备**与目标板正在运行的内核匹配**的 BSP 头文件和 `Module.symvers`（默认路径为 `/lib/modules/$(uname -r)/build`），以及目标板上的 `gcc`、`make`、`python3`、`kmod` 和 `flock`。部署时在目标板编译模块。工程附带已编译的 `kernel/uart2-live.dtbo`，目标板可以直接用它。目标板若安装了 `dtc`，部署会从 DTS 重新生成 overlay。[Linux 外部模块编译文档](https://docs.kernel.org/kbuild/modules.html)

从本地工程目录执行。将示例 IP 换成目标板的地址。

```bash
BOARD_IP=10.126.29.209
scp -r "$PWD" "root@$BOARD_IP:/root/"
ssh "root@$BOARD_IP"
```

登录后进入复制过去的目录。首次部署执行以下命令即可编译和安装模块、立即启动温度发送，并设置为开机启动。重新部署时，除非指定 `--enable` 或 `--disable`，否则沿用已有的开机启动设置。

```bash
cd /root/ax8860-fan-pwm
./deploy.sh
```

| 命令 | 行为 |
|---|---|
| `./deploy.sh --enable` | 部署并启动服务，同时配置开机启动 |
| `./deploy.sh --disable` | 部署并启动服务，同时取消开机启动 |
| `./deploy.sh --enable --rate 25` | 部署并以 25 帧/s 启动，开机同样使用 25 帧/s |
| `./deploy.sh --no-start` | 安装文件和保存参数，跳过本次启动。首次部署仍会设置开机启动 |
| `./deploy.sh --disable --no-start` | 安装文件和保存参数，服务留待手动启动 |
| `./enable-uart2.sh` | 只启用 UART2，用于临时串口调试 |

服务每次启动都会确认 UART2 的硬件地址为 `0x2E008000`、驱动时钟为 200 MHz。如果尚未启用，就加载和当前内核匹配的模块，再启动温度与 IP 发送。因此启用开机启动后，重启时会重新应用 overlay。模块和发送程序安装在 `/usr/local/lib/ax8860-uart2`，服务安装在 `/etc/systemd/system`。整个流程无需改写启动 DTB 或刷机。更换 BSP 内核后，在新内核配套头文件就绪时重新执行部署。

## 查看、启停和验证

```bash
systemctl status ax8860-npu-temp.service
journalctl -u ax8860-npu-temp.service -b -n 30 --no-pager
cat /proc/tty/driver/serial
```

服务日志会记录第一帧的十六进制内容。发送期间，`/proc/tty/driver/serial` 中编号为 `2` 的端口 TX 计数每个完整帧增加 9 字节。

```bash
# 以 50 帧/s 启动或重启服务
/usr/local/sbin/ax8860-npu-temp-start --rate 50

# 以默认的 10 帧/s 启动或重启服务
/usr/local/sbin/ax8860-npu-temp-start
```

部署命令和启动命令把速率保存在 `/etc/default/ax8860-npu-temp`。开机启动和直接执行 `systemctl start` 都读取已保存的速率。仅更新下次启动的速率时，运行 `ax8860-npu-temp-start --rate 25 --no-start`。

```bash
# 仅停止发送
systemctl stop ax8860-npu-temp.service

# 立即启动并设置开机启动
systemctl enable --now ax8860-npu-temp.service

# 取消开机启动并停止发送
systemctl disable --now ax8860-npu-temp.service
```

单独执行 `enable-uart2.sh` 或停用温度服务后，已加载的 UART2 overlay 会留在本次运行中。若需要恢复原启动设备树的状态，先停用服务的开机启动，再重启。

## STM32 接收协议

串口参数为 **115200、8N1、无流控**，每帧固定 **9 字节**。温度来自 `thermal_npu0` 到 `thermal_npu3`，对应四个测点。每次读取四路原始毫摄氏度值，取最大值，将其四舍五入到 **0.01°C**。温度之后紧跟本机 IPv4 地址的 4 个字节；若获取不到有效 IP，则填充 `00 00 00 00`。只在读齐四路后发送。发送程序出错时，systemd 会重试启动。

| 字节偏移 | 长度 | 内容 |
|---|---:|---|
| 0 | 1 | 帧头 `0xA5` |
| 1 | 1 | 帧头 `0x5A` |
| 2 | 2 | 最高温度乘以 100，带符号 `int16` 小端，低字节在前 |
| 4 | 4 | 本机 IPv4 地址，逐字节发送，例如 `10.126.29.209` 为 `0A 7E 1D D1`；无有效 IP 时为 `00 00 00 00` |
| 8 | 1 | 对字节 0～7 计算的 CRC-8 |

CRC 参数为多项式 `0x07`、初值 `0x00`、输入输出均不反射、最终异或 `0x00`。依次处理帧头、温度的低字节和高字节，以及 IP 的 4 个字节。ASCII 字符串 `123456789` 的 CRC 校验向量为 `0xF4`。[SMBus CRC 多项式](https://smbus.org/specs/smbus110.pdf#page=19)

例如四路中的最高读数是 `33847` 毫摄氏度、本机 IP 为 `10.126.29.209` 时，线上帧为 **`A5 5A 39 0D 0A 7E 1D D1 2C`**。温度字段 `0x0D39` 表示 **33.85°C**，IP 字段 `0A 7E 1D D1` 表示 `10.126.29.209`。无有效 IP 时，对应 4 字节为 `00 00 00 00`。

STM32 从字节流中查找 `A5 5A`，收齐随后 7 字节后校验 CRC。校验通过后，将温度的两个字节合成为小端有符号 16 位整数，再除以 100 得到摄氏度，随后 4 字节即为 IPv4 地址。校验失败时，从候选帧头的下一个字节恢复搜索。帧没有换行符，使用十六进制模式观察串口数据。

## 工程文件

- `enable-uart2.sh` 负责临时启用 UART2，也供 systemd 调用。
- `kernel/` 包含已验证的 overlay 源码、DTBO 二进制和内核加载模块源码。
- `send-npu-temp.py` 负责采样、取最大值、获取本机 IP、打包和发送。
- `ax8860-npu-temp.service` 是服务定义。
- `start-npu-temp.sh` 安装为 `ax8860-npu-temp-start`，用于带参数启动服务。
- `deploy.sh` 负责在目标板上编译和安装。
