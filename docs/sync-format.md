# 同步包格式 v2（`stamp-album-sync`）

PC 端 `pc/app/sync.py` 与安卓端 `data/SyncManager.kt` 互通，`VERSION = 2`。

## 包结构

    manifest.json
    data/offices.jsonl
    data/postmarks.jsonl
    data/images.jsonl
    images/<uid>.<ext>      # png / jpg / jpeg / webp / gif，ZIP_STORED

## manifest.json

```json
{
  "format": "stamp-album-sync",
  "version": 2,
  "app_version": "3.2.1",
  "device_id": "设备唯一 ID",
  "device_name": "设备名",
  "exported_at": "2026-12-23T05:00:00.000Z",
  "incremental_since": "",
  "counts": { "offices": 0, "postmarks": 0, "images": 0 },
  "checksums": {
    "data/offices.jsonl":   { "sha256": "…", "size": 0 },
    "data/postmarks.jsonl": { "sha256": "…", "size": 0 },
    "data/images.jsonl":    { "sha256": "…", "size": 0 }
  }
}
```

## 记录字段（JSONL，每行一条 JSON）

- **offices**：`uid, province, city, county, sitename, zipcode, jinrong, address, phone, time, site_suffix, update_time, updated_at, deleted_at, favorite, open_days`（周一至周日 7 项：1 营业 / 0 休息 / null 未知）, `open_hours`（官网营业时间）
- **postmarks**：`uid, office_uid, status_ri, status_jing, note, jing_information, jing_cards`（景图→戳卡名称 JSON 字符串）, `update_time, updated_at, deleted_at`
- **images**：`uid, office_uid, sha256, size, updated_at, deleted_at, name`（自定义图片名称，可空）（图片二进制在 `images/<uid>.<ext>`；压缩图片导出时按缩略副本重新计算 sha256）
- **旧包兼容**：v3.2 以前的包不含 `open_days`/`open_hours`/`jing_cards`/`name`；导入时字段缺失表示沿用本机值，字段存在但为空字符串表示显式清空（图片改名同样适用）。

## 合并规则

1. 按 UID 匹配；没有则新增。
2. `updated_at`（UTC，毫秒）较新者胜出；较旧或相同则跳过。
3. 同一毫秒且 `device_id` 不同时，按 `device_id` 字典序裁决，保证两端最终收敛到同一结果。
4. `deleted_at` 非空为软删除墓碑，同样按上述规则传播。
5. 图片按 UID 合并，导入时校验 SHA-256；重复导入不会重复插入。
6. 增量导出：`incremental_since` 非空时只导出该时间之后有变更（含墓碑）的记录。

## 导入校验与安全

- 仅允许成员：`manifest.json`、`data/offices.jsonl`、`data/postmarks.jsonl`、`data/images.jsonl` 以及匹配 `^images/[A-Za-z0-9_-]{1,80}\.(png|jpg|jpeg|webp|gif)$` 的图片；其它成员一律拒绝（防路径穿越与可执行文件）。
- 限制：成员数 ≤ 5000、单图 ≤ 80 MB、总解压体积 ≤ 1500 MB（防 zip 炸弹）。
- 校验各 jsonl 的 SHA-256 与大小；`version` 高于当前程序支持的版本时拒绝导入。
- 任何校验失败抛出 `IllegalArgumentException`（消息包含「校验失败」「不允许的文件」「版本高于」等），整体不落库。
- 导入前自动用 `VACUUM INTO` 备份当前数据库（PC：`backups/`；安卓：应用私有 `files/backups/`，保留最近 12 份）。
- 支持「仅预览」（apply=false）查看新增/更新/跳过数量后再应用。