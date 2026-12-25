# 局域网直传协议 v2（v3.2.1 信任自动连接）

PC 端作为服务端（默认端口 8765，打开程序即自动监听），安卓端（或其他 PC）作为客户端。协议在 v2 中保持与 PC `pc/app/lan.py`、安卓 `data/LanClient.kt` 的字段与语义一致。

## 1. 发现

- UDP 广播端口 **8766**；服务端亦开放 `GET /api/info` 供客户端直连探测。
- 客户端发送 ASCII 魔数 `STAMPALBUM_DISCOVER_V2`。
- 服务端回包为 JSON：`{ "protocol": 2, "device_id": "...", "device_name": "...", "version": "3.2.1", "port": 8765 }`。
- 安卓客户端发现顺序：已信任/上次 IP 快路径 → UDP 广播 `255.255.255.255` + 各网卡 /24 定向广播 → 未发现时 48 线程并发 TCP 探测本机 /24（端口 8765，单连接 220ms 超时）→ 兜底扫描热点常见网段 `192.168.43/44/137`。因此手机开热点给电脑连接后一般可自动发现。
- 发现失败（如路由器/热点开启 AP 隔离）时，客户端可直接输入 `IP` 或 `IP:端口`。

## 2. 配对、长期信任与令牌

`POST /api/handshake`

首次配对（6 位 PIN）：

```json
{ "pin": "123456", "device_id": "客户端设备ID", "device_name": "我的手机" }
```

成功响应：

```json
{ "ok": true, "token": "<随机令牌>", "expires_in": 43200, "protocol": 2,
  "trusted": true, "device_secret": "<64位随机长期密钥>",
  "features": ["snapshot-gzip", "etag", "images", "smart-merge", "hmac", "trusted-auto"],
  "server": { "device_id": "...", "device_name": "...", "version": "3.2.1" } }
```

后续免配对码连接（`pin` 留空）：

```json
{ "trust_secret": "<device_secret>", "device_id": "客户端设备ID", "device_name": "我的手机" }
```

- PC 端在数据库 `AppMeta.lan_trusted_devices` 保存长期信任设备：`device_id`、`name`、`secret_hash=SHA-256(secret)`、`last_ip`、`created`、`last_seen`，最多 16 台；手机端在私有 SharedPreferences `stampalbum_lan_trust` 保存 `device_secret` 与设备信息。
- 每次响应仍发放 12 小时短期令牌；信任连接响应同样可带新的 `device_secret`（如有）。错误信任密钥返回 `401` + `{"error":"trust_failed"}`，客户端删除本机信任并在用户输入 PIN 后重新配对。
- PIN 为 6 位数字，由 PC 端显示/可在页面轮换；轮换 PIN 会作废旧令牌但保留长期信任。同 IP 连续 5 次错误后锁定 60 秒，返回 `429` 并带 `Retry-After`。
- PC 端「清除信任设备」、手机端「清除本机信任」可撤销免码权限；除 `/api/ping`、`/api/info`、`/api/handshake` 外的接口均需请求头 `X-Auth: <token>`。

## 3. 读取快照

`GET /api/snapshot`

- 支持 `Accept-Encoding: gzip`（响应约数十 KB 到数 MB，按数据量而定）。
- 响应带 `ETag`；客户端再次请求时带 `If-None-Match`，数据未变返回 `304 Not Modified`（零传输）。
- 响应 JSON（旧版接入方缺少 `open_days`/`open_hours`/`jing_cards`/`name` 字段时，合并端保留本机原值，不清空）：

```json
{
  "protocol": 2, "device_id": "...", "device_name": "...", "version": "3.2.1",
  "offices":   [ { "uid", "province", "city", "county", "sitename", "zipcode", "jinrong",
                   "address", "phone", "time", "site_suffix", "update_time", "updated_at",
                   "deleted_at", "favorite", "open_days": [1,1,1,1,1,0,null], "open_hours": "周一至周五 09:00-17:00" } ],
  "postmarks": [ { "uid", "office_uid", "status_ri", "note", "status_jing", "jing_information",
                   "jing_cards": "{\"黄山迎客松\":\"风景戳\"}", "update_time", "updated_at", "deleted_at" } ],
  "images":    [ { "uid", "office_uid", "sha256", "size", "updated_at", "deleted_at", "has_blob", "name": "日戳" } ]
}
```

### 图片上传与改名

- `POST /api/image` 仍以二进制上传，新增可选请求头 `X-Image-Name`（UTF-8 URL 编码，最长 80 字）；返回值 `result` 可为 `added` / `updated`，仅改名也会返回 `updated`。
- `GET /api/image/<uid>` 响应头新增 `X-Image-Name`（UTF-8 URL 编码），客户端下载时同步恢复图片自定义名称。

## 4. 写入（智能合并）

`POST /api/apply`，请求头 `X-Auth` 与 `X-Sign: HMAC-SHA256(token, 原始请求体) 的小写十六进制`。

```json
{ "device_id": "发送方设备ID",
  "offices": [ /* 与快照相同的扁平字段 */ ],
  "postmarks": [ /* 同上 */ ],
  "images": [ /* 同上（仅元数据） */ ] }
```

响应：

```json
{ "ok": true,
  "stats": { "offices":   { "added": 0, "updated": 0, "skipped": 0 },
             "postmarks": { "added": 0, "updated": 0, "skipped": 0 },
             "images":    { "added": 0, "updated": 0, "skipped": 0 } } }
```

合并规则（两端一致）：

1. 按 UID 匹配；不存在则新增（`added`）。
2. `updated_at` 较新者覆盖（`updated`）；较旧或相同则保留本地（`skipped`）。
3. `updated_at` 相同但 `device_id` 不同：按 `device_id` 字典序决定胜负，保证两端最终收敛。
4. `deleted_at` 非空为软删除墓碑，同样按时间参与合并。
5. 每个网点保留一条跑戳记录；对已有跑戳的更新计为 `postmarks.updated`。
6. 请求体上限 16 MB；字段白名单过滤；写操作在单个 SQLite 事务内完成。

## 5. 戳图传输

- 下载：`GET /api/image/<uid>`，需 `X-Auth`。响应体为原始图片字节，带响应头 `X-Sha256`、`X-Office-Uid`、`X-Updated-At`。客户端必须校验 SHA-256 后再入库。
- 上传：`POST /api/image`，需 `X-Auth` 与 `X-Sign`（对图片字节签名），请求头 `X-Image-Uid`、`X-Office-Uid`、`X-Sha256`、`X-Updated-At`；响应 `{ "ok": true, "result": "added" | "updated" | "skipped" }`。上限 60 MB。

## 6. 一次完整的「一键同步」（安卓 `LanClient.syncAll`）

1. 读取 `/api/info` 获取电脑 `device_id`；若有本机保存的信任密钥则直接用 `trust_secret` 握手（无需 PIN，响应 `401 trust_failed` 时清除本机信任并提示输入 PIN）；首次无信任时要求输入 6 位 PIN，成功后保存 `device_secret`；
2. 握手取得令牌；
3. 拉取快照（gzip + ETag）；
4. 本地按上述规则合并网点、跑戳、图片元数据（同一事务，合并前自动备份）；
5. 对「本地缺失或快照更新」且 `has_blob` 的图片逐张下载并校验 SHA-256；
6. 将本地较新（或本地新增）的网点/跑戳/图片元数据（含墓碑）打包，带签名推送 `/api/apply`；
7. 将本地有 blob、远端没有或较旧的图片上传 `/api/image`；
8. 记录到 SyncLog 并在界面展示报告（拉取/推送/图片/冲突数量）。

## 7. 安全与运维

- 服务端仅监听局域网网卡；电脑打开程序即自动开启监听（`lan_auto_start` 默认 true），开启服务时展示 PIN 与二维码，可一键轮换 PIN；「清除信任设备」可撤销全部长期信任。
- 安卓端不开放服务端口，仅作为客户端连接电脑；进入「同步」页自动发现，发现已信任电脑会自动同步。
- Windows 首次监听会触发防火墙提示，请允许「专用网络」。
- 手机个人热点（如 `192.168.43.1`）或同一 Wi-Fi 均可；热点/路由器若开启 AP 隔离导致自动发现失败，手动填写 PC 的局域网 IP 即可。
- 协议版本不匹配（v1 客户端）会被拒绝并提示升级。