# ESP32-S3 桌面机器人控制节点

以 **ESP32-S3-DevKitC-1** 为核心的本地交互节点，当前固件聚焦一条稳定的本地控制链路：

- `EC11` 旋转控制逻辑角度
- `SG90` 平滑跟随目标角度
- `WS2812` 按角度实时变色
- `GC9A01` 在按下 `EC11` 按键时切换图片
- `HC-SR04` 超声波实时测距，屏幕顶部显示距离
- `I2S` 功放模块在距离小于 `10cm` 时播报一次“距离过近”（3 秒内最多一次）

当前版本以本地模式为主，同时提供一个可选的腾讯云 MiniMax 安全网关和
ESP32 HTTPS 客户端。云端能力不会在默认启动链路中自动联网或消耗模型额度。

## 硬件平台

- **主控**：ESP32-S3-DevKitC-1 N16R8（16MB Flash、8MB Octal PSRAM）
- **框架**：ESP-IDF v6.0
- **依赖**：LVGL 9.2.2 由 ESP-IDF Component Manager 锁定获取

## GPIO 接线

| 模块 | 信号 | GPIO |
|------|------|------|
| SG90 舵机 | PWM | GPIO4 |
| EC11 编码器 | CLK | GPIO5 |
| EC11 编码器 | DT | GPIO6 |
| EC11 编码器 | SW | GPIO7 |
| GC9A01 SPI | DC | GPIO1 |
| GC9A01 SPI | RESX | GPIO2 |
| GC9A01 SPI | CS | GPIO10 |
| GC9A01 SPI | MOSI | GPIO11 |
| GC9A01 SPI | CLK | GPIO12 |
| WS2812 RGB | DIN | GPIO48 |
| HC-SR04 超声波 | Trig | GPIO8 |
| HC-SR04 超声波 | Echo | 电阻分压/电平转换后接 GPIO9 |
| I2S 音频模块 | BCLK | GPIO13 |
| I2S 音频模块 | LRCLK / WS | GPIO14 |
| I2S 音频模块 | SDA / DOUT | GPIO15 |
| I2S 音频模块 | DATA / DIN | GPIO16 |
| I2S 音频模块 | MCLK / CLK | GPIO17（可选，当前固件未驱动） |

说明：
- **HC-SR04 Echo 是 5V 电平，不能直接接 ESP32-S3。必须先降到 3.3V。**
- 当前固件只启用 I2S 音频输出，麦克风输入引脚已预留但还未接入主流程。
- `GPIO3` 上仍保留历史蜂鸣器代码，但当前默认启动链路未启用。
- `GC9A01` 正常启动时会先执行 `hal_gc9a01_init()`，再启动 `lvgl_task`。

## 快速开始

```bash
# 编译 + 烧录 + 监控（推荐）
./flash.sh

# 仅编译
./flash.sh build

# 仅监控
./flash.sh monitor

# 指定串口（不设置时会自动检测 macOS/Linux 常见设备）
ESP_PORT=/dev/cu.usbmodem1101 ./flash.sh
```

如果你直接使用本机 ESP-IDF 环境，也可以：

```bash
source "$IDF_PATH/export.sh"
idf.py build flash monitor
```

`flash.sh` 不再依赖固定用户名、固定串口或固定工具链目录。请先安装并导出
ESP-IDF 6.x；脚本会使用当前环境中的 `idf.py`。

## 配置系统

所有应用层参数通过 `control/*.json` 配置，无需直接改 `main.c`：

```bash
control/
├── servo.json     # 舵机角度映射
├── rgb.json       # RGB 颜色关键帧
├── encoder.json   # 编码器步进/初始角度
└── modeSelect.json # 显示模式选择
```

修改 JSON 后直接运行 `idf.py build` 或 `./flash.sh` 都会重新生成配置。
生成的 `app_config.h` 位于构建目录，不提交到 Git。

当前版本会在构建前校验配置：
- `servo.json` 中 `ec11_max` 必须大于 `ec11_min`
- `rgb.json` 中 `keyframes` 至少 1 项，且角度必须严格升序、不能重复
- `encoder.json` 中 `step_size` 必须为正整数
- `modeSelect.json` 中时钟模式的 `updateIntervalMs` 必须为正整数

常用项：
- `control/encoder.json`：EC11 步进角、初始角、按键复位角
- `control/servo.json`：EC11 到舵机的映射范围
- `control/rgb.json`：角度到 RGB 关键帧映射
- `control/modeSelect.json`：在 `images_display_1`、`images_display_2`、`clockDisplay` 间切换

## 项目结构

```
embeddedDesktopRobot/
├── CMakeLists.txt
├── sdkconfig
├── sdkconfig.defaults          # N16R8、PSRAM、看门狗等可重建默认值
├── flash.sh
├── gen_config.py
├── cloud/minimax-gateway/      # 腾讯云 Docker/Caddy/FastAPI 网关
├── control/                    # 用户配置
├── main/
│   ├── main.c
│   ├── event_broker.c/.h      # 本地事件总线
│   ├── net/
│   │   ├── net_wifi.c/.h      # 运行时凭据的 Wi-Fi STA
│   │   ├── net_time_sync.c/.h # SNTP 校时
│   │   └── minimax_gateway_client.c/.h # HTTPS + HMAC 客户端
│   └── hal/
│       ├── hal_common.h
│       ├── hal_servo.h/.c     # SG90 舵机
│       ├── hal_rgb.h/.c       # WS2812 RGB
│       ├── hal_ec11.h/.c      # EC11 编码器
│       ├── hal_gc9a01.h/.c    # GC9A01 SPI LCD
│       ├── hal_audio_out.h/.c # I2S 音频输出
│       └── hal_buzzer.h/.c    # 蜂鸣器（代码保留，当前默认未启用）
│   ├── voice_assets.h/.c      # 语音素材索引
│   ├── voice_prompt.h/.c      # 固定中文语音播报
│   └── audio_assets/*.pcm     # 内嵌语音片段（16kHz/16-bit PCM）
└── docs/
    ├── AGENTS.md              # AI Agent 快速介入文档
    ├── ARCHITECTURE.md        # 架构/API 文档
    ├── PROJECT_LOG.md         # 开发日志
    ├── DEBUG_LOG.md           # 根因分析手册
    └── TUTORIAL.md            # 初学者教学文档
```

## 文档

- [AI Agent 快速介入文档](docs/AGENTS.md) — 项目全貌、接线表、配置说明
- [架构文档](docs/ARCHITECTURE.md) — HAL 接口、任务设计
- [过程日志](docs/PROJECT_LOG.md) — 接线备忘、开发记录
- [调试记录](docs/DEBUG_LOG.md) — 根因分析手册
- [教学文档](docs/TUTORIAL.md) — 初学者入门指南

## 当前运行行为

- 上电后先初始化 `servo/rgb`，再初始化 `GC9A01`，最后启动 `EC11`
- 所有任务创建都会检查返回值；若 `GC9A01` 初始化失败，则不会继续启动 `lvgl_task`
- `EC11` 旋转检测采用 `2ms` 轮询，按键采用 GPIO 中断 + `200ms` 消抖
- `hal_ec11_get_queue()` 返回独立的 EC11 事件队列，队列元素类型为 `hal_ec11_msg_t`
- `event_broker_publish()` 带 `1ms` burst guard，用于过滤极端机械抖动
- `event_broker` 只向实际订阅者广播，不再维护无人消费的主队列
- `servo_task` 只保留最新目标值，并按误差自适应步进，避免快速旋转时严重滞后
- `rgb_task` 也只保留最新颜色目标，避免无意义的旧颜色积压
- `lvgl_task` 默认使用 `images_display_2` 模式，按下 `EC11` 会在 4 张表情图间切换
- `audio_task` 会在 `HC-SR04` 距离小于 `10cm` 时播报一次“距离过近”，并做 `3s` 节流
- HC-SR04 Echo 由 GPIO 双边沿中断捕获，任务等待信号量，不再用几十毫秒忙等
- LVGL tick 直接读取 `esp_timer` 单调时钟，不依赖固定循环周期累加
- 任务/中断看门狗保持启用；Octal PSRAM 按 N16R8 硬件配置

## 腾讯云 MiniMax 网关

部署与设备配对说明见
[`cloud/minimax-gateway/README.md`](cloud/minimax-gateway/README.md)。架构为：

```text
ESP32 --HTTPS + 每机 HMAC--> 腾讯云网关 --Bearer API Key--> MiniMax
```

网关固定模型、系统提示词和最大输出，只允许三种业务模式；同时执行时间戳校验、
nonce 防重放、每机分钟限流、每日配额、输入字段/传感器范围校验以及模型输出 JSON
校验。MiniMax 主密钥不会下发到设备。

固件中的 `minimax_gateway_chat()` 是同步调用，请从独立网络任务调用，不要在 ISR、
LVGL 刷新回调或实时控制任务中直接调用。调用前需要先完成 Wi-Fi 连接和 SNTP 校时。
`net_wifi_init()`、`net_wifi_wait_connected()` 与 `net_time_sync()` 已纳入构建，
但默认 `app_main()` 不会读取或硬编码你的无线/设备密钥。

## 本地检查

不连接硬件和 MiniMax 也能运行配置生成器与云端策略测试：

```bash
./tests/run_host_tests.sh
```
