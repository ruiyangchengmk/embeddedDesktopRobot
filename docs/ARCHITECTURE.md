# ESP32-S3 端侧控制系统 — 架构与开发文档

> **文档目标**：本文档同时服务于人类开发者和 AI Agent。阅读后应能完整理解项目结构、当前实现状态、以及如何在此基础上进行扩展开发。
>
> **当前实现口径（2026-07-26）**：旧版本记录用于解释演进过程；当前行为以
> 本节、`README.md` 与代码为准。LVGL 使用 `esp_timer` tick 回调，HC-SR04 使用
> GPIO 边沿 ISR，事件总线没有全局主队列，任务/中断看门狗已启用。

---

## 1. 项目概述

### 1.1 一句话定位
一个以 **ESP32-S3-DevKitC-1** 为核心的端侧控制节点。当前稳定固件以**本地交互链路**为主：

- `EC11` 提供旋转与按键输入
- `event_broker` 负责本地事件广播
- `SG90`、`WS2812`、`GC9A01` 在独立任务中消费事件

默认主链路不自动联网。仓库提供 ESP32 HTTPS/HMAC 客户端和可部署到腾讯云的
MiniMax 安全网关；旧 WiFi + MQTT 文件保留作历史参考，但不参与当前构建。

### 1.2 系统愿景（保留的扩展方向）

```
┌─────────────────────────────────────────────────────────────────┐
│                        云侧 (Cloud)                              │
│              大模型 API (OpenAI / Claude / 国产大模型)            │
│                  提供高层决策与推理能力                           │
└──────────────────────────┬──────────────────────────────────────┘
                           │ HTTPS / SSE
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                        边侧 (Edge Server)                        │
│  ┌─────────────────┐    ┌────────────────────────────────┐      │
│  │  MQTT Broker    │◄──►│  Python Gateway (LLM Agent)    │      │
│  │  (Mosquitto)    │    │  - 订阅传感器 Topic             │      │
│  └─────────────────┘    │  - 封装 Prompt 调用 LLM         │      │
│           ▲             │  - 解析 JSON 指令并下发          │      │
│           │ MQTT        └────────────────────────────────┘      │
│           │ TCP/IP                                               │
└───────────┼─────────────────────────────────────────────────────┘
            │
            ▼
┌─────────────────────────────────────────────────────────────────┐
│                        端侧 (Device)                             │
│                  ESP32-S3-DevKitC-1                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │   传感器层    │  │   执行器层    │  │      通信层           │  │
│  │  EC11 / 其他 │  │ SG90 / RGB   │  │  WiFi + MQTT(Client) │  │
│  └──────────────┘  └──────────────┘  └──────────────────────┘  │
│           │              ▲                      │               │
│           └──────────────┼──────────────────────┘               │
│                    FreeRTOS Queues / Events                      │
└─────────────────────────────────────────────────────────────────┘
```

### 1.3 当前进度
- ✅ **本地控制链路稳定**：`EC11 → SG90 / RGB / GC9A01`
- ✅ **显示启动链路稳定**：`hal_gc9a01_init()` 后再启动 `lvgl_task`
- ✅ **上一稳定版已完成编译 / 烧录 / monitor 实机验证**
- ⏳ **v0.16 待在装有 ESP-IDF 6.x 的环境重新构建并上板回归**
- ✅ **云网关代码就绪**：ESP32 HTTPS/HMAC 客户端 + 腾讯云 MiniMax 网关；默认不自动联网

---

## 2. 文件结构

```
embeddedDesktopRobot/                 # 项目根目录
├── CMakeLists.txt                    # ESP-IDF 顶层 CMake
├── sdkconfig                         # ESP-IDF 芯片配置
├── flash.sh                         # 跨 macOS/Linux 编译烧录脚本
├── gen_config.py                    # 配置生成器：control/*.json → 构建目录
├── cloud/minimax-gateway/           # FastAPI/Caddy/Docker 云网关
├── control/                         # 用户可编辑配置（JSON）
│   ├── servo.json     # 舵机角度映射
│   ├── rgb.json       # 颜色关键帧
│   └── encoder.json   # 编码器步进/初始角度
├── docs/
│   ├── AGENTS.md                   # AI Agent 快速介入文档
│   ├── PROJECT_LOG.md                # 过程日志（按时间线记录）
│   ├── ARCHITECTURE.md               # 本文件：架构与接口规范
│   └── TUTORIAL.md                   # 初学者教学文档
└── main/                             # 主组件（ESP-IDF 应用入口）
    ├── CMakeLists.txt                # 自动收集 hal/*.c 和 main.c
    ├── main.c                        # 顶层应用逻辑（初始化 + 多消费者任务）
    ├── hal/                          # 硬件抽象层 (Hardware Abstraction Layer)
    │   ├── hal_common.h              # 通用类型定义（颜色、错误码）
    │   ├── hal_servo.h / .c          # SG90 舵机驱动
    │   ├── hal_rgb.h   / .c          # WS2812 RGB LED 驱动
    │   ├── hal_ec11.h  / .c          # EC11 旋转编码器驱动
    │   ├── hal_gc9a01.h / .c        # GC9A01 圆形 LCD 驱动
    │   └── hal_hcsr04.h / .c        # HC-SR04 超声波测距驱动
    └── net/
        ├── minimax_gateway_client.h/.c # 当前构建：HTTPS + HMAC
        ├── net_wifi.h / .c           # 当前构建：运行时凭据 WiFi STA
        ├── net_time_sync.h / .c      # 当前构建：SNTP 校时
        └── net_mqtt.h / .c           # 历史 MQTT 代码（当前未编译）
```

> **设计原则**：
> - `hal/` 内的代码**不依赖任何应用层或网络层逻辑**，只封装底层寄存器/外设操作。
> - `net/` 内的代码**不依赖任何 HAL 细节**，只负责网络连接与协议数据收发。
> - `main.c` 作为**胶水层**，将 `hal` 和 `net` 连接起来。
> - **配置系统**：所有应用参数通过 `control/*.json` 配置，CMake 调用
>   `gen_config.py` 在构建目录生成头文件和当前模式资源清单。

---

## 3. 硬件清单与接线图

### 3.1 主控板
- **型号**：ESP32-S3-DevKitC-1 N16R8
- **芯片**：ESP32-S3 (QFN56) rev v0.2
- **特征**：240MHz 双核、Wi-Fi + BLE 5.0、16MB Flash、8MB Octal PSRAM、USB-Serial/JTAG
- **串口**：自动检测或用 `ESP_PORT` 指定
- **开发框架**：ESP-IDF v6.0

### 3.2 已接入外设

| 外设 | 型号/规格 | 功能 |
|------|----------|------|
| RGB LED | WS2812 (板载) | 状态可视化（颜色反馈） |
| 舵机 | SG90 | 角度执行器（0°~180°） |
| 编码器 | 野火小智 EC11 | 人机交互输入（旋转+按键） |
| 显示屏 | GC9A01 1.28" 圆形 SPI LCD | 本地状态显示（表情图，EC11 按键切换） |
| 超声波测距 | HC-SR04 (4 PIN) | 实时距离测量，屏幕标签 + 串口持续输出 |

### 3.3 接线表

| 外设 | 引脚/线色 | ESP32-S3 GPIO | 电源要求 | 备注 |
|------|----------|---------------|---------|------|
| **WS2812** | DIN | **GPIO48** | 板载 | 无需外部接线 |
| **SG90 信号** | 橙/黄 | **GPIO4** | 5V 供电 | USB 供电可直接驱动空载 SG90 |
| **SG90 电源** | 红 | **5V** | - | - |
| **SG90 地线** | 棕/黑 | **GND** | - | - |
| **EC11 CLK** | A相 | **GPIO5** | 3.3V 供电 | 已开启内部上拉 |
| **EC11 DT** | B相 | **GPIO6** | - | - |
| **EC11 SW** | 按键 | **GPIO7** | - | 按下为低电平 |
| **EC11 VCC** | 红 | **3.3V** | - | - |
| **EC11 GND** | 黑 | **GND** | - | - |
| **HC-SR04 VCC** | 红 | **5V** | USB 供电可直接驱动 | - |
| **HC-SR04 GND** | 黑 | **GND** | - | - |
| **HC-SR04 Trig** | 黄 | **GPIO8** | 发送脉冲 | - |
| **HC-SR04 Echo** | 白 | **电平转换后 GPIO9** | 5V 必须降到 3.3V | 禁止直连 |
| **I2S BCLK** | BCLK | **GPIO13** | 模块 VCC 支持 3.3V-5V | 功放位时钟 |
| **I2S LRCLK** | LRCLK / WS | **GPIO14** | - | 左右声道选择时钟 |
| **I2S DOUT** | SDA | **GPIO15** | - | ESP32-S3 输出到功放 |
| **I2S DIN** | DATA | **GPIO16** | - | 麦克风输入预留，当前未启用 |
| **I2S MCLK** | CLK | **GPIO17** | 可选 | 当前固件默认不驱动，用于兼容需要 MCLK 的模块 |

---

## 4. 硬件抽象层 (HAL) 详细规范

### 4.1 通用类型：`hal_common.h`

```c
typedef struct {
    uint8_t r;
    uint8_t g;
    uint8_t b;
} hal_rgb_color_t;

typedef enum {
    HAL_OK = 0,
    HAL_ERR = -1,
    HAL_ERR_INVALID_ARG = -2,
    HAL_ERR_NO_MEM = -3,
    HAL_ERR_NOT_INIT = -4,
    HAL_ERR_TIMEOUT = -5,     // HC-SR04 超时
} hal_err_t;
```

### 4.2 舵机模块：`hal_servo`

**文件**：`main/hal/hal_servo.h`, `main/hal/hal_servo.c`
**底层驱动**：ESP-IDF `LEDC` (PWM)
**默认 GPIO**：`GPIO4`

**接口**：
```c
hal_err_t hal_servo_init(void);               // 初始化 LEDC，默认角度 90°
hal_err_t hal_servo_deinit(void);             // 释放资源
hal_err_t hal_servo_set_angle(int angle);     // angle: 0 ~ 180
int       hal_servo_get_angle(void);          // 获取上一次设置的角度
```

**实现细节**：
- PWM 频率：50Hz（周期 20ms）
- 分辨率：14-bit（ESP32-S3 LEDC 硬件限制，最大 16383）
- 脉宽映射：
  - 0°  → 0.5ms  → duty ≈ 410
  - 90° → 1.5ms  → duty ≈ 1228
  - 180°→ 2.4ms  → duty ≈ 1966
- 默认上电后立即下发 90°，避免 SG90 上电时中位不稳定

---

### 4.3 RGB LED 模块：`hal_rgb`

**文件**：`main/hal/hal_rgb.h`, `main/hal/hal_rgb.c`
**底层驱动**：ESP-IDF `RMT` (Remote Control Transceiver)
**默认 GPIO**：`GPIO48`（板载 WS2812）

**接口**：
```c
hal_err_t hal_rgb_init(void);
hal_err_t hal_rgb_deinit(void);
hal_err_t hal_rgb_set_color(uint8_t r, uint8_t g, uint8_t b);
hal_err_t hal_rgb_set_color_by_struct(hal_rgb_color_t color);
```

**实现细节**：
- RMT 时钟：10MHz（0.1μs/tick）
- WS2812 时序：
  - `0` bit：0.3μs 高 + 0.9μs 低  → 3 ticks + 9 ticks
  - `1` bit：0.9μs 高 + 0.3μs 低  → 9 ticks + 3 ticks
  - Reset：60μs 低电平 → 600 ticks
- 颜色顺序：GRB（驱动内部自动完成转换）

> **ESP-IDF v6.0 注意事项**：`rmt_transmit()` 的 encoder 参数不可传 `NULL`，必须使用 `rmt_copy_encoder`。

---

### 4.4 编码器模块：`hal_ec11`

**文件**：`main/hal/hal_ec11.h`, `main/hal/hal_ec11.c`
**底层驱动**：ESP-IDF `GPIO` + 任务轮询 + 按键中断 (`gpio_isr_service`)
**默认 GPIO**：`CLK=GPIO5`, `DT=GPIO6`, `SW=GPIO7`

> **重要**：旋转检测已经迁移到任务轮询；ISR 仅用于 SW 按键。ISR 内**禁止调用阻塞 API**。所有实际控制操作都通过事件总线和任务上下文完成。

**接口**：
```c
typedef enum {
    EC11_EVENT_ROTATE_CW,   // 顺时针
    EC11_EVENT_ROTATE_CCW,  // 逆时针
    EC11_EVENT_BTN_PRESSED, // 按键按下
} hal_ec11_event_t;

typedef struct {
    hal_ec11_event_t event;
    int angle;
} hal_ec11_msg_t;

hal_err_t hal_ec11_init(void);
hal_err_t hal_ec11_deinit(void);
QueueHandle_t hal_ec11_get_queue(void);  // 获取 EC11 私有事件队列，元素类型为 hal_ec11_msg_t
int hal_ec11_get_angle(void);
void hal_ec11_set_angle(int angle);       // 强制设置逻辑角度，按键重置用
void hal_ec11_set_step(int step);         // 每旋转一格的步进值，默认 2°
```

**实现细节**：
- 旋转检测：`ec11_reader_task` 以 `2ms` 周期轮询 `CLK/DT`
- 方向判断：检测到 `CLK` 从高到低时读取 `DT` 电平
  - `DT == 1` → 顺时针 (CW)
  - `DT == 0` → 逆时针 (CCW)
- 按键检测：`SW` 使用 GPIO 下降沿中断 + `200ms` 消抖
- `hal_ec11_get_queue()` 返回独立 EC11 事件队列；同时事件仍会发布到 `event_broker`
- 角度范围：硬限制在 `0° ~ 180°`，两端限位阻断（需反向旋转解除）
- 旋转处理在任务上下文中完成；按键 ISR 只做消抖 + 广播，不做阻塞操作

---

### 4.5 超声波测距模块：`hal_hcsr04`

**文件**：`main/hal/hal_hcsr04.h`, `main/hal/hal_hcsr04.c`
**底层驱动**：ESP-IDF `GPIO ISR` + FreeRTOS binary semaphore
**默认 GPIO**：`Trig=GPIO8`, `Echo=GPIO9`（5V Echo 必须先降到 3.3V）

**接口**：
```c
hal_err_t hal_hcsr04_init(void);
hal_err_t hal_hcsr04_deinit(void);
float     hal_hcsr04_get_distance_cm(void);  // 等待信号量，返回 cm 或 -1
```

**实现细节**：
- 测量原理：Trig 发送 10μs 脉冲 → Echo 高电平宽度 = 往返时间 → `distance = time_us × 0.01715`
- Trig 脉冲：`gpio_set_level(GPIO8, 1)` → `ets_delay_us(10)` → `gpio_set_level(GPIO8, 0)`
- Echo 检测：GPIO 双边沿 ISR 记录上升/下降时间，完成后释放二值信号量
- 调用任务最多等待 40ms；等待时让出 CPU，不进行 busy-wait
- 测量范围：2cm ~ 400cm，超出返回 -1
- 测量频率：建议间隔 ≥ 60ms（60ms = 300cm 上限对应的回波时间）

> **电气安全**：标准 HC-SR04 Echo 输出为 5V，不能直接连接 ESP32-S3。
> 使用电阻分压或电平转换器降到 3.3V。

---

## 5. 网络通信层 (NET) 详细规范

### 5.0 当前 MiniMax HTTPS 网关

- 设备客户端：`main/net/minimax_gateway_client.h/.c`
- 云端服务：`cloud/minimax-gateway/`
- 设备请求：HTTPS + `X-Device-ID` + 时间戳 + nonce + HMAC-SHA256
- 云端策略：固定模型/系统提示词/token 上限；每机限流与日配额；字段、传感器范围和输出 JSON 校验
- 密钥边界：MiniMax API Key 仅在腾讯云；设备仅保存一机一密的网关 secret
- 运行约束：调用前必须完成 Wi-Fi 和 SNTP；同步 HTTP 调用必须放在独立网络任务
- 推荐顺序：`net_wifi_init` → `net_wifi_wait_connected` → `net_time_sync` → `minimax_gateway_chat`

部署和签名格式见 `cloud/minimax-gateway/README.md`。

### 5.1 当前 WiFi 连接辅助模块

**文件**：`main/net/net_wifi.h`, `main/net/net_wifi.c`  
**底层驱动**：ESP-IDF `esp_wifi` + `esp_netif` + `nvs_flash`  
**模式**：Station (STA) 模式

**接口**：
```c
hal_err_t net_wifi_init(const net_wifi_config_t *config); // 运行时传入凭据
hal_err_t net_wifi_wait_connected(uint32_t timeout_ms); // 阻塞等待连接成功
hal_err_t net_wifi_deinit(void);
```

**实现细节**：
- 使用 FreeRTOS `EventGroup` 等待 `IP_EVENT_STA_GOT_IP` 事件。
- 断线自动重连，最多重试 10 次。
- `net_wifi_init()` 内部会负责 `nvs_flash_init()`，并处理 `ESP_ERR_NVS_NO_FREE_PAGES / ESP_ERR_NVS_NEW_VERSION_FOUND`。
- SSID/密码由应用层运行时传入，不在仓库硬编码；量产时从配网/NVS 获取。
- 取得 IP 后调用 `net_time_sync()`，网关 HMAC 时间戳才能通过服务端校验。

### 5.2 历史 MQTT 模块：`net_mqtt`

**文件**：`main/net/net_mqtt.h`, `main/net/net_mqtt.c`  
**底层驱动**：需要另行添加乐鑫 `esp-mqtt` 组件；当前仓库不包含且不编译
**协议**：MQTT over TCP

**接口**：
```c
typedef void (*net_mqtt_cmd_cb_t)(int angle);

hal_err_t net_mqtt_init(void);
hal_err_t net_mqtt_register_cmd_callback(net_mqtt_cmd_cb_t cb);
hal_err_t net_mqtt_publish_sensor(int angle, uint8_t r, uint8_t g, uint8_t b);
hal_err_t net_mqtt_publish_heartbeat(void);
```

**Topic 规范**：

| Topic | 方向 | 内容 |
|-------|------|------|
| `device/esp32_01/sensors` | 端 → 边 | 传感器数据 JSON |
| `device/esp32_01/commands` | 边 → 端 | 控制指令 JSON |
| `device/esp32_01/heartbeat` | 端 → 边 | 心跳包 |

**配置修改**：请在 `main/net/net_mqtt.c` 顶部修改 `MQTT_BROKER_URL` 宏为你的 Broker IP。

**JSON 格式示例**：

- **传感器上报**：
  ```json
  {"device_id":"esp32_01","angle":90,"r":0,"g":0,"b":255}
  ```
- **心跳包**：
  ```json
  {"device_id":"esp32_01","status":"online"}
  ```
- **控制指令（支持两种格式）**：
  ```json
  {"angle":120}
  ```
  或
  ```json
  {"commands":[{"type":"servo","angle":120}]}
  ```

**JSON 解析策略**：
- 为避免引入庞大的 JSON 库（当前 ESP-IDF v6.0 未默认集成 cJSON），`net_mqtt.c` 内部使用了一个**轻量级字符串解析器**：在收到的 payload 中搜索 `"angle"` 关键字，并提取其后的第一个整数值。
- 只接受与 `TOPIC_COMMANDS` **完全相等**的 topic，避免前缀误匹配。
- 解析结果必须是 `0~180` 的整数；未命中或越界会直接丢弃并记录告警。
- 这种策略对嵌入式设备非常友好，既节省了 Flash/RAM，又足够覆盖当前指令格式。

---

## 6. 应用层：`main.c`

### 6.1 职责
`main.c` 负责：
1. 初始化 `event_broker` 事件总线和各消费者私有队列
2. 启动 `consumer_task`（优先级 18）接收事件总线消息，广播给各消费者
3. 启动 `consumer_task`、`servo_task`、`rgb_task`
4. 初始化 `GC9A01`，再启动 `lvgl_task`
5. 最后启动 `EC11`
6. 所有任务创建都检查返回值；`GC9A01` 初始化失败时不会继续启动 `lvgl_task`

### 6.2 FreeRTOS 任务划分

**架构原则：输入（EC11）广播，所有消费者独立订阅，互不阻塞。**

| 任务名 | 优先级 | 周期 | 职责 |
|--------|--------|------|------|
| `ec11_reader` | **12** | 2ms 轮询 | 只读 EC11 角度，立即广播到 `event_broker` |
| `consumer_task` | **18** | 事件驱动 | 订阅事件总线，将 `broker_event_t` 转换为控制消息并广播到 4 个私有队列 |
| `servo_task` | 15 | 每 10ms | 只保留最新目标值并自适应步进 |
| `rgb_task` | 14 | 事件驱动 | 只保留最新颜色目标并立即更新 RGB |
| `hcsr04_task` | 4 | 5Hz（200ms） | **core 1**，ISR 捕获脉宽并通过 `event_broker` 发布距离 |
| `audio_task` | 7 | 事件驱动 | 初始化 I2S TX，在距离小于 10cm 时播报警告语音 |
| `lvgl_task` | 5 | LVGL 定时器驱动 | 订阅 `s_hcsr04_queue`，更新距离标签；EC11 按键切换表情图 |

**设计理由：**
- EC11 读取是最高优先级，任何时候都不能被延迟
- `consumer_task` 将事件总线消息转换为统一的控制消息，并分别发送到 4 个**私有队列**（`s_servo_queue`、`s_rgb_queue`、`s_lvgl_queue`、`s_audio_queue`），彻底避免共享队列的竞态
- `s_servo_queue`、`s_rgb_queue`、`s_lvgl_queue` 是单槽覆盖队列，消费者只保留最新目标值；`s_audio_queue` 是单槽非覆盖队列，正在播放时不抢占当前语音
- 消费者各自独立任务，一个消费者阻塞不影响其他消费者
- GC9A01 SPI 传输可能耗时数十毫秒，但舵机和 RGB 不受影响

**LVGL 9 关键配置：**
- `lv_tick_set_cb()` 读取 `esp_timer_get_time()/1000`，tick 不受任务循环抖动影响
- `lv_timer_handler()` 返回值决定休眠，但为保证输入响应，单次休眠最多 10ms
- `hal_gc9a01_draw_bitmap()` 内部实现 BGR565 位交换 + 字节交换，`lvgl_flush_cb` 无需额外处理

### 6.3 数据流（广播-订阅模式）

```
EC11 旋转/按键 → hal_ec11.c: ec11_reader_task（2ms 轮询）/ SW ISR
               → event_broker_publish(EVENT_TYPE_ENCODER_ROTATE/CLICK)
               → consumer_task: xQueueReceive(s_consumer_queue)
                        → 计算 servo_target 和 RGB 颜色
                        → 广播到 4 个私有队列：
                             xQueueOverwrite(s_servo_queue, &msg)
                             xQueueOverwrite(s_rgb_queue, &msg)
                             xQueueOverwrite(s_lvgl_queue, &msg)
                             xQueueSend(s_audio_queue, &warning_req, 0)

HC-SR04 测距 → hal_hcsr04.c: GPIO 双边沿 ISR + semaphore → hcsr04_task（core 1，5Hz）
            → event_broker_publish(EVENT_TYPE_HCSR04_DISTANCE, dist_mm)
            → consumer_task: 缓存 latest_distance_cm_x10
            → lvgl_task: xQueueReceive(s_hcsr04_queue)
                        → lv_label_set_text(s_dist_label, ...)
                        → LVGL 自动标记并刷新 label

私有队列分别消费：
  → servo_task（优先级 15）：只跟踪最新目标，按误差自适应步进
  → rgb_task（优先级 14）：直接更新颜色，无延迟
  → audio_task（优先级 7）：距离小于 10cm 时完整播报固定中文告警，3 秒内最多一次
  → lvgl_task（优先级 5）：EC11 按下时切换表情图；实时更新距离标签
```

> **为什么使用私有队列而不是共享队列？**
> `xQueueReceive` 是取走语义。如果 3 个任务共享一个队列，高优先级的 `servo_task` 和 `rgb_task` 会抢走绝大多数消息，`lvgl_task` 几乎拿不到。私有队列确保每个消费者都能收到完整的事件流。
>
> **为什么不需要全局锁？**
> 所有共享数据通过队列传递，不存在多任务同时读写同一变量的情况。

> **事件总线节流现在是什么？**
> `event_broker_publish()` 现在使用 `1ms burst guard` 过滤极端机械抖动，不是历史文档里曾出现过的“100Hz 节流”。

### 6.4 颜色策略（应用层决策）

`color_from_angle()` 在 `main.c` 中实现，使用 `app_config.h` 中的 `s_rgb_keyframes[]` 数组进行线性插值，**不属于 HAL 职责**：

| 角度 | 颜色 | RGB 值 |
|------|------|--------|
| 0° | 绿色 | `(0, 255, 0)` |
| 90° | 蓝色 | `(0, 0, 255)` |
| 180° | 红色 | `(255, 0, 0)` |
| 中间 | 线性插值 | 自动计算 |

- **0° ~ 90°**：绿色 → 蓝色（G↓ B↑）
- **90° ~ 180°**：蓝色 → 红色（R↑ B↓）

---

## 7. 编译与烧录

### 7.1 编译命令

```bash
cd embeddedDesktopRobot
source "$IDF_PATH/export.sh"
./flash.sh build
```

### 7.2 烧录与监控

```bash
./flash.sh
# 或指定串口
ESP_PORT=/dev/cu.usbmodem1101 ./flash.sh
```

> 脚本会检测 macOS/Linux 常见 USB 串口。
> 若复位后停留在 `waiting for download`，请手动按板载 **RST** 按钮进入正常运行。

### 7.3 外部组件说明

`main/idf_component.yml` 将 LVGL 固定到 9.2.2，由 ESP-IDF Component Manager
下载并写入 `dependencies.lock`。仓库不再内置近 100MB 的 LVGL 源码副本。

---

## 8. HAL 硬件隔离原则（强制规范）

### 8.1 核心原则：单一硬件变更不得影响其他硬件

**每调整一个硬件，必须只影响那一个硬件的驱动层代码。调整过程中，其他所有硬件的正常工作不受干扰。**

这是嵌入式项目的最重要的工程质量要求。历史上多次调试经验（包括 GC9A01 黑屏数小时、LVGL timer 不工作排查等）证明，违反此原则会导致问题传播——修 A 硬件的代码时 B 硬件的行为悄然改变，导致调试成本急剧增加。

### 8.2 架构保证

```
┌──────────────────────────────────────────────────────┐
│                      main.c                          │
│               （胶水层，应用逻辑）                      │
│                                                       │
│   ec11_task  ──→  hal_servo_set_angle()             │
│       │           hal_rgb_set_color()                 │
│       │           lv_gc9a01_image_rotate()           │
└──────────────────────────────────────────────────────┘
                          │
        ┌─────────────────┼─────────────────┐
        ▼                 ▼                 ▼
   hal_servo.c       hal_rgb.c       hal_ec11.c
   (仅操作 LEDC       (仅操作 RMT       (仅操作 GPIO
    和 GPIO4)         和 GPIO48)       中断和队列)
        │                 │                 │
        ▼                 ▼                 ▼
   不持有任何       不持有任何         不持有任何
   其他外设状态     其他外设状态       其他外设状态
```

**隔离手段：**

| 原则 | 说明 |
|------|------|
| **无共享状态** | `hal_*.c` 之间不共享全局变量。每个模块的状态封装在自己的 `static` 变量里 |
| **无跨层调用** | `hal_servo.c` 不调用 `hal_rgb.c` 的函数，也不引用其头文件 |
| **独立初始化** | 每个 HAL 模块独立初始化，互不依赖。初始化顺序由 `app_main()` 控制 |
| **接口即边界** | `hal_xxx.h` 头文件里声明的接口是模块对外的唯一通道；内部实现细节绝不外泄 |
| **独立 ISR** | GPIO 中断处理函数各自独立，不在 ISR 里调用其他 HAL 模块的函数 |

### 8.3 实际约束（代码层面）

**✅ 正确做法：**
```c
// 在 hal_gc9a01.c 中修复 GC9A01 init，不动其他任何 .c 文件
hal_err_t hal_gc9a01_init(void)
{
    // 只操作 SPI/GPIO1/GPIO2/GPIO10
    // 不调用 hal_servo / hal_rgb / hal_ec11 的任何函数
}
```

**❌ 错误做法：**
```c
// 在 hal_gc9a01.c 的 init 里偷偷改了 SPI 总线配置
// → 导致 hal_ec11 的 GPIO 中断响应异常（同一 SPI 总线共享时钟！）
spi_bus_config_t buscfg = { ... };  // 改了全局 SPI 总线
```

### 8.4 调试时的隔离验证

每次修改一个 HAL 模块后，按以下顺序验证其他硬件**行为未变**：

| 被影响硬件 | 验证方法 |
|-----------|----------|
| 舵机 SG90 | EC11 旋转，舵机角度是否平滑变化 |
| RGB LED | EC11 旋转，颜色是否连续变化 |
| EC11 编码器 | EC11 按键是否触发 GC9A01 图片旋转 |
| GC9A01 LCD | SPI 测试 RED→GREEN→BLUE 三色是否全彩正确 |

---

## 9. 如何扩展新硬件（AI / 开发者指南）

### 9.1 添加新传感器的标准步骤

以添加 "超声波测距模块 HC-SR04" 为例（已实现，可直接参考）：

**Step 1**：在 `main/hal/` 下新建 `hal_hcsr04.h` 和 `hal_hcsr04.c`

```c
// hal_hcsr04.h
#ifndef HAL_HCSR04_H
#define HAL_HCSR04_H
#include "hal_common.h"

hal_err_t hal_hcsr04_init(void);
hal_err_t hal_hcsr04_deinit(void);
float     hal_hcsr04_get_distance_cm(void);  // 阻塞式，返回 cm 或 -1

#endif
```

**Step 2**：在 `hal_hcsr04.c` 中实现驱动，不引用应用层变量。用 GPIO
双边沿 ISR 捕获 Echo 脉宽，并通过二值信号量唤醒任务；ISR 内禁止阻塞、日志和分配内存。

**Step 3**：`main/CMakeLists.txt` **无需修改**（会收集 `hal/*.c`）。

**Step 4**：在 `main.c` 的 `app_main()` 中创建独立任务并绑定 **core 1**：
```c
// app_main() 中
xTaskCreatePinnedToCore(hcsr04_task, "hcsr04", 3072, NULL, 4, NULL, 1);

static void hcsr04_task(void *arg)
{
    hal_hcsr04_init();
    while (1) {
        float dist = hal_hcsr04_get_distance_cm();
        if (dist >= 0) {
            event_broker_publish(EVENT_TYPE_HCSR04_DISTANCE, (int32_t)(dist * 100));
        }
        vTaskDelay(pdMS_TO_TICKS(200));  // 5Hz，避免与 SPI 总线争抢
    }
}
```

> **关键**：传感器等待期间应让出 CPU；不要通过关闭看门狗掩盖忙等或饥饿问题。

### 9.2 添加新执行器的标准步骤

以添加 "直流减速电机 + L298N 驱动" 为例：

**Step 1**：新建 `hal_motor.h/.c`，提供：
```c
hal_err_t hal_motor_init(void);
hal_err_t hal_motor_set_speed(int left, int right);  // -100 ~ 100
```

**Step 2**：在 `main.c` 中接收 MQTT 指令后调用 `hal_motor_set_speed(...)`。

### 8.3 添加新的网络协议

如果未来需要把 MQTT 换成其他协议（如 WebSocket、HTTP）：
- **不要改 `hal/` 目录**。
- 在 `main/net/` 下新建 `net_ws.h/.c` 或 `net_http.h/.c`。
- 修改 `main.c` 中网络初始化代码，从 `net_mqtt_init()` 切换到新的网络模块。
- HAL 层对此完全无感知。

---

## 10. 版本与变更记录

| 日期 | 版本 | 变更内容 |
|------|------|----------|
| 2026-04-13 | v0.1 | 完成 HAL 层重构（SG90 + WS2812 + EC11），编译验证通过。 |
| 2026-04-13 | v0.2 | 完成 Phase 1：接入 WiFi + MQTT，增加 `net_wifi` 和 `net_mqtt` 模块，编译验证通过。 |
| 2026-04-15 | v0.3 | EC11 ISR 重构为队列模式（修复 `Interrupt wdt timeout`）；颜色映射 90° 修复；移除 RGB 渐变；EC11 步进 5°→2°；flash.sh toolchain PATH 修复。 |
| 2026-04-16 | v0.4 | JSON 配置层（control/ + gen_config.py）；舵机角度映射（EC11→Servo 可配置）。 |
| 2026-04-16 | v0.5 | GC9A01 驱动完全重写（Bodmer init sequence 逐条修正）；LVGL 9 方块旋转（`lv_refr_now()` workaround）；舵机增加角度平滑插值消除抖动；增加 HAL 硬件隔离原则文档。 |
| 2026-04-16 | v0.6 | 广播-订阅架构重构：EC11 广播角度队列 → 4 个独立消费者任务（ec11_reader/servo/rgb/lvgl），彻底消除 SPI 阻塞导致的延迟和输入丢包问题。 |
| 2026-04-17 | v0.7 | **事件总线 + 私有队列**：引入 `event_broker.c` 做本地事件路由；修复 EC11 GPIO 定义错误（5/6/7）；修复 `vTaskDelay(0)` 导致的 CPU 饿死；`hal_gc9a01_init()` 每次调用都执行硬复位+清屏；LVGL 方块设置旋转中心 pivot；**修复 `lv_tick_inc` 缺失导致方块不旋转**；**修复 RGB565 小端字节序导致颜色偏差**；GC9A01 颜色驱动（RGB565→BGR565 像素交换，MADCTL/INVERSION 宏可调）。 |
| 2026-07-26 | v0.16 | 可靠性收敛：ISR+信号量测距、单调 LVGL tick、WDT/Octal PSRAM 恢复、SPI 固定 DMA 行缓冲、配置/资源自动生成、LVGL 组件管理依赖，以及腾讯云 MiniMax 安全网关。 |
| 2026-05-08 | v0.12 | **HC-SR04 超声波测距**：新增 `hal_hcsr04.h/.c`，GPIO8=Trig/GPIO9=Echo，busy-wait 精确定时；`hcsr04_task` 运行于 **core 1**（避免 SPI 总线争抢导致任务饿死）；`EVENT_TYPE_HCSR04_DISTANCE` 通过 `event_broker` 广播；距离标签显示于 GC9A01 屏幕顶部中央（青色文字 + 黑色不透明背景），lvgl 每秒更新多次。 |
