# 局域网互传设计

## 角色与端口

- PC：HTTP 服务端，监听 8765/TCP；UDP 8766 用于自动发现。
- 手机：HTTP 客户端，先握手拿会话 token，再读取快照、提交覆盖。
- 配对码：PC 每次启动生成 6 位数字，可手动重置；握手成功后发放随机 token。
- 传输为 HTTP 明文，仅面向可信局域网；不传输图片。

## 接口

    GET  /api/info
    POST /api/handshake      {"pin":"123456"}
    GET  /api/snapshot       Header: X-Auth: <token>
    POST /api/apply          Header: X-Auth: <token>

/api/snapshot 返回：

    {
      "app": "StampAlbum",
      "device": "JiTong_Y7000X",
      "server_time": "2026-12-04T06:28:07.023Z",
      "offices": [{ "uid": "...", "province": "...", "sitename": "...", ... }],
      "postmarks": [{ "uid": "...", "office_uid": "...", "status_ri": 1, ... }],
      "counts": { "offices": 1911, "postmarks": 250 }
    }

/api/apply 接受两种模式：

- patch：只覆盖 fields 中出现的字段，保留其他字段。
- full：新增记录或整条覆盖；用于“仅电脑有/仅手机有”的网点。

## 手机端差异模型

- 以 UID 取并集；两端都有时逐字段比较。
- 每个差异字段可选：不传 / 电脑→手机 / 手机→电脑，默认不传。
- 仅一端存在的网点作为整条记录处理：复制到手机 / 上传到电脑。
- 跑戳记录在两端都存在时按字段比较；缺失的一端在应用时整条写入。
- 应用顺序：先提交手机→电脑的 patch/full，成功后写入电脑→手机的本地字段；两端 UpdatedAt 都刷新为当前时间。
- 不传删除标记；删除请使用同步包（软删除墓碑）。

## 安全与限制

- 配对码只防误连，不提供加密；不要在公共 Wi-Fi 使用。
- 需要允许 Windows 防火墙的专用网络入站 8765/TCP、8766/UDP。
- 企业 Wi-Fi/访客网络可能开启客户端隔离，导致无法互连。
- 图片体积大，仍通过同步包传输，避免局域网协议复杂化。
