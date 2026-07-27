# MiniMax 设备网关（腾讯云）

这个服务部署在腾讯云 CVM 上，ESP32 只连接它，不直接接触 MiniMax API Key。
网关负责设备鉴权、防重放、限流、日配额、输入边界、固定提示词和输出结构校验。

## 请求边界

- 固定上游模型和系统提示词；设备不能提交 `model`、`system`、`max_tokens`。
- 仅允许 `assistant`、`status_explain`、`expression` 三种模式。
- 默认输入最多 512 字符，输出最多 240 字符、256 tokens。
- `BLOCKED_TERMS` 同时检查设备输入和模型最终输出。
- 传感器上下文只接受 `angle`（0–180）和 `distance_cm`（0–500）。
- 每台设备默认 12 次/分钟、500 次/UTC 日。
- 每个请求使用时间戳、随机 nonce 和 HMAC-SHA256 签名；nonce 不能重放。
- 生产环境必须用 HTTPS。MiniMax 主密钥只存在腾讯云服务器的 `.env`。

当前限流和 nonce 状态保存在单进程内存，因此 Docker 固定一个 worker。需要多实例时应先把这两部分迁移到 Redis，再进行水平扩容。

## 在腾讯云 CVM 部署

要求：一台带公网 IP 的 Linux CVM、已安装 Docker/Compose。正式域名可选。
安全组放行 TCP 80、TCP/UDP 443；不要对公网开放 8000。

```bash
cd cloud/minimax-gateway
cp .env.example .env
mkdir -p secrets
python3 scripts/generate_device_secret.py robot-001 > secrets/devices.json
chmod 600 .env secrets/devices.json
sudo chown 10001:10001 secrets/devices.json
```

编辑 `.env`，填入真实域名与 `MINIMAX_API_KEY`，然后：

```bash
docker compose up -d --build
docker compose logs -f
curl https://你的域名/healthz
```

Caddy 会在域名解析正确、80/443 可达时自动申请和续期证书。
默认上游是中国区 `https://api.minimaxi.com/v1`；如果 API Key 来自 MiniMax
国际站，把 `.env` 中的 `MINIMAX_BASE_URL` 改为 `https://api.minimax.io/v1`。

### 没有域名

可以直接对公网 IP 使用 Caddy 内部 CA，不需要购买域名，也不会绕过 TLS 校验：

```dotenv
CADDYFILE_NAME=Caddyfile.internal
GATEWAY_IP=49.234.51.29
```

启动服务后，把内部 CA 导出到被 Git 忽略的文件：

```bash
docker compose up -d --build
docker compose exec -T caddy cat /data/caddy/pki/authorities/local/root.crt \
  > secrets/caddy-root.crt
```

ESP32 端点使用 `https://49.234.51.29/v1/device/chat`，并把
`secrets/caddy-root.crt` 同步到 `main/certs/minimax_gateway_ca.pem`。工程会把它
嵌入固件；把 `minimax_gateway_embedded_ca_pem()` 赋给
`minimax_gateway_config_t.server_ca_pem`。
不要用 `skip_cert_common_name_check` 或其他方式关闭证书校验。

## ESP32 请求

固件客户端位于 `main/net/minimax_gateway_client.*`。为设备烧录与
`secrets/devices.json` 中一致的 `device_id` 和 `device_secret`，端点设置为：

```text
https://你的域名/v1/device/chat
```

调用前必须先连上 Wi-Fi 并通过 SNTP 校时。签名原文精确为：

```text
timestamp + "\n" + nonce + "\n" + 原始JSON请求体
```

建议在独立 FreeRTOS 网络任务中按这个顺序调用：

```c
net_wifi_config_t wifi = {
    .ssid = provisioned_ssid,
    .password = provisioned_password,
    .max_retries = 10,
};
net_wifi_init(&wifi);
net_wifi_wait_connected(15000);
net_time_sync(NULL, 15000);  // 默认 pool.ntp.org
minimax_gateway_chat(&gateway_config, &request, &response);
```

不要在 Git 仓库、日志或固件公开发行版中放生产设备密钥。量产时应一机一密，并提供服务器端吊销/轮换流程。
设备侧优先把 secret 放在启用 Flash Encryption/NVS Encryption 的受保护分区；
不要把同一个 secret 烧进整批设备。

## 本地策略测试

测试不需要 MiniMax Key，也不会访问网络：

```bash
cd cloud/minimax-gateway
python3 -m unittest discover -s tests -v
```
