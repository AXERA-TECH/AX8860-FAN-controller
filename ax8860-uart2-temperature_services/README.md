# AX8860P UART2 温度与 IP 上报

在 AX8860P 上用运行时设备树 overlay 启用 UART2，再通过 `/dev/ttyS2` 发送四路 NPU 中的最高温度和本机 IPv4 地址。发送速率可设为 **1～100 帧/s** 的整数，默认 **10 帧/s**。UART2 使用 `GPIO1_A07`（TX）和 `GPIO1_A06`（RX）。板端与 STM32 共地，板端 TX 接 STM32 RX，电平按各自接口规格匹配。

配套内核驱动为 `ax-apb-uart`。本工程已在 AX8860P 的 Linux `6.18.33` BSP 上验证。分发到其他板子前，确认板卡已引出这两根脚，并且同一板级设计上的 eMMC 电源、QSPI、网口管理信号和 PWM 未占用这两根脚。

## 分发与部署

Debian 和 Buildroot 使用相同的目录。上传新版时只写入源码目录，部署后服务从安装目录运行。

| 板端路径 | 用途 |
|---|---|
| `/opt/ax8860-fan-pwm-src` | 存放源码和部署包，在此执行 `./deploy.sh` |
| `/opt/ax8860-fan-pwm` | 存放运行脚本、内核模块和速率文件 `rate`，在此执行 `./service` |

在**开发机的项目根目录**用 Bash 执行以下命令。将 `BOARD_IP` 设为目标板当前的 IPv4 地址，SSH 使用板端 root 账号。测试时 Debian 地址为 `10.126.29.109`，Buildroot 重启后为 `10.126.29.224`。该 Buildroot 固件重启后 MAC 和 DHCP 地址都可能变化，可在板端调试串口执行 `ip -4 addr show eth0` 确认。

```bash
BOARD_IP=10.126.29.109
(
    set -eo pipefail
    tar cf - README.md deploy.sh enable-uart2.sh start-npu-temp.sh service \
        ax8860-npu-temp.service send-npu-temp.py kernel buildroot |
        ssh "root@$BOARD_IP" 'mkdir -p /opt/ax8860-fan-pwm-src && cd /opt/ax8860-fan-pwm-src && tar xf -'
    ssh "root@$BOARD_IP" 'cd /opt/ax8860-fan-pwm-src && ./deploy.sh --enable'
)
```

以上命令在上传成功后部署，立即以 **10 帧/s** 启动并开启自启。若需保留其他速率，请在部署命令中显式指定 `--rate`。

### 系统要求

`deploy.sh` 根据 `/etc/os-release` 自动选择安装方式。两种系统均需 Bash、`tar`、`flock`、`mktemp`、`modinfo` 和 `insmod`。内核需支持外部模块和运行时设备树 overlay。部署不会改写启动 DTB。

| 系统 | 依赖与启动方式 |
|---|---|
| Debian + systemd | 需要 Python 3、gcc、make 和与运行内核匹配的 BSP 头文件及 `Module.symvers`，默认位于 `/lib/modules/$(uname -r)/build`。在板端编译模块，有 `dtc` 时重新编译 DTS，否则使用附带的 DTBO。systemd 在挂载 `/opt` 后启动服务。 |
| AXHelix Buildroot + BusyBox init | `/opt` 必须是已挂载的可写分区，修改自启设置需要写入 `/soc/scripts`。根文件系统可只读，无需写入 `/root` 或 `/etc`。需提供 `sha256sum`、`setsid`、`mountpoint`、`mount`、`umount` 以及 debugfs 的引脚和时钟信息。 |

Buildroot 部署包自带测试板使用的 AArch64 Python 3.11 精简运行时和预编译模块，无需板端编译。首次安装解压 Python，后续复用安装目录中的 `python/`。**若目标板的 `/proc/version` 与 `buildroot/kernel-version` 不一致，须先按[更换内核](#更换内核)重新打包。**

Buildroot 的 `/etc/init.d/rcS` 挂载分区后调用 `/soc/scripts/auto_load_all_drv.sh`。启用自启时，脚本在该文件的 `auto_drv` 调用之后加入后台启动命令，仅无参数调用时生效。第一次改动前将原文件备份到安装目录的 `auto_load_all_drv.sh.orig`。关闭自启只移除本项目的启动段。遇到不识别的脚本结构时停止部署，避免改坏驱动加载流程。

### 部署选项

在板端 `/opt/ax8860-fan-pwm-src` 下执行。首次部署默认开机启动，后续未指定 `--enable` 或 `--disable` 时保留自启设置。每次部署未指定速率时都使用 10 帧/s。

| 命令 | 行为 |
|---|---|
| `./deploy.sh --enable` | 部署、启动或重启服务，并开启自启 |
| `./deploy.sh --disable` | 部署、启动或重启服务，并关闭自启 |
| `./deploy.sh --enable --rate 25` | 以 25 帧/s 启动，重启板子后继续使用此速率 |
| `./deploy.sh --no-start` | 安装文件并保存参数，保持当前进程状态，首次部署仍开启自启 |
| `./deploy.sh --disable --no-start` | 安装并关闭自启，已运行的进程会继续发送 |

## 查看、启停和验证

登录目标板后，先执行以下只读检查。两种系统使用相同的命令。

```bash
cd /opt/ax8860-fan-pwm
./service status
./service is-enabled
cat rate
grep '^2:' /proc/tty/driver/serial
sleep 5
grep '^2:' /proc/tty/driver/serial
```

服务在首帧发送成功后报告就绪。Debian 的状态应为 `active (running)`，Buildroot 应显示 `Running`。已开启自启时，`./service is-enabled` 输出 `enabled`。每帧 9 字节，默认 10 帧/s 时，两次输出的 `tx:` 计数应相差约 **450 字节**。`cat rate` 显示下次启动使用的速率，执行过 `--no-start` 后可能与当前发送速率不同。

两种系统都可能在网络就绪前启动服务。日志只记录首帧，首帧 IP 为全零时，后续帧仍会重新获取地址。

### 按需管理服务

在板端 `/opt/ax8860-fan-pwm` 目录中选择对应命令执行。

| 命令 | 操作 |
|---|---|
| `./service start`、`./service stop`、`./service restart` | 启动、停止或重启服务，保持自启设置 |
| `./service enable`、`./service disable` | 开启或关闭自启，保持当前运行状态 |
| `./start-npu-temp.sh --rate 50` | 保存 50 帧/s 并立即启动或重启服务 |
| `./start-npu-temp.sh --rate 25 --no-start` | 只修改下次启动的速率 |
| `./start-npu-temp.sh` | 恢复 10 帧/s 并立即启动或重启服务 |

### 日志与 UART2 调试

- Debian 日志用 `journalctl -u ax8860-npu-temp.service -b -n 30 --no-pager` 查看。原有的 `/usr/local/sbin/ax8860-npu-temp-start` 命令仍可使用。新版不再读取 `/etc/default/ax8860-npu-temp`。
- Buildroot 通过 `cat /run/ax8860-npu-temp/service.log` 查看本次启动日志，开机启动结果在 `/run/ax8860-npu-temp-boot.log`。日志随重启清空。

单独执行安装目录下的 `./enable-uart2.sh --installed` 可启用 UART2。每次启动会检查 UART2 地址和 200 MHz 时钟。Buildroot 会按需临时挂载 debugfs 并检查引脚归属，Debian 在能读取引脚信息时执行相同检查。停止服务后，已加载的 overlay 保留到本次关机。若需恢复启动设备树状态，先关闭自启，再重启板子。

## 更换内核

Debian 更新 BSP 头文件后重新部署即可。Buildroot 包中的模块适用于测试板的 Linux 6.18.33 构建，部署时检查 SHA-256、模块版本和完整的 `/proc/version`。即使 `uname -r` 相同，不同 BSP 构建也不可直接混用。运行时加载前再次核对构建信息。

给其他 Buildroot 内核打包时，在有 Python 3、make、modinfo 和对应交叉工具链的开发机上，使用**该固件实际构建产生的内核输出目录**（含 `Module.symvers`）。先确认目标板已经运行新内核，再按实际环境修改下面的 IP、路径和工具链前缀。命令会替换当前项目中的 Buildroot 模块、版本记录和校验清单，如需保留旧包，请先备份 `buildroot/`。

```bash
(
    set -e
    BOARD_IP=10.126.29.224
    export ARCH=arm64 CROSS_COMPILE=aarch64-none-linux-gnu-
    export KERNEL_BUILD_DIR=/path/to/prepared/kernel/build
    version=$(ssh "root@$BOARD_IP" cat /proc/version)
    [[ $version == "Linux version "* ]]
    release=$(awk '{print $3}' <<< "$version")
    KERNEL_RELEASE="$release" ./kernel/build-module.sh buildroot/ax8860_uart2_live.ko
    cd buildroot
    printf '%s\n' "$version" > kernel-version
    sha256sum ax8860_uart2_live.ko kernel-version python3.11-aarch64.tar.gz > SHA256SUMS
)
```

成功后重新分发和部署。仅修改版本记录不能使旧模块兼容新内核。Python 归档来自测试板的独立运行时，版权说明在归档内的 `python/COPYRIGHT`，依赖目标系统的 glibc、libm、libz 和 libexpat。

## STM32 接收协议

串口参数为 **115200、8N1、无流控**，每帧固定 **9 字节**。温度来自 `thermal_npu0` 到 `thermal_npu3`，对应四个测点。每次读齐四路原始毫摄氏度值，取最大值并四舍五入到 **0.01°C**。发送程序出错时，Debian 由 systemd、Buildroot 由后台监控脚本在约 3 秒后重试。

温度之后是 4 字节 IPv4 地址。程序通过 UDP 套接字查询系统为访问 `8.8.8.8:80` 选择的本机源地址，不发送探测数据。即使网卡已分配 IP，若没有到该目标的可用路由，地址字段也会填充 `00 00 00 00`。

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

## 本地检查

在项目根目录运行 `python3 -B -m unittest discover -s tests -v`，无需连接板子。测试覆盖自启脚本的重复启停和异常结构、非法速率、归档校验和内嵌 DTBO。

## 工程文件

- `deploy.sh` 识别系统、安装文件并配置自启。
- `service` 提供统一的服务管理命令，`start-npu-temp.sh` 保存速率并按需重启。
- `ax8860-npu-temp.service` 是 Debian 的 systemd 单元。
- `buildroot/` 包含启动脚本管理程序、预编译模块、内核构建记录、Python 归档和校验文件。
- `enable-uart2.sh` 检查 UART2 并按需加载模块，`kernel/` 包含 overlay 源码、DTBO 和内核模块源码。
- `send-npu-temp.py` 采样温度、获取本机 IP、打包并发送。
