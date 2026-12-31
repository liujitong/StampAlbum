# 邮戳集邮册 v3.2.8 发布说明

v3.2.8 主题是「修复同步/下载后名称后缀显示为 null」：安卓端从 PC 拉取快照或导入数据时，JSON 里的 `null` 被 `org.json` 的 `optString` 读成字面量字符串 `"null"`，导致网点「名称后缀」、地址、电话、跑戳备注、图片名称等显示为 `null`。本版统一改用空值安全的 JSON 读取方式，并在升级时无损清理两端数据库里已经被旧版本写坏的 `"null"` 字面量。PC 与安卓同步升级至 **3.2.8**（安卓 `versionCode = 13`），数据库 schema v6。

## 重点修复

- **根因**：Android 运行时（AOSP `org.json`）对 JSON `null` 调用 `optString()` 会返回字面量 `"null"`。PC 端快照中大量空字段（`site_suffix`、`zipcode`、`address`、`phone`、`time`、`note`、`jing_information`、`jing_cards`、图片 `name`、`deleted_at` 等）是 JSON `null`，旧版 `LanClient` 直接 `optString` 后写进手机数据库；手机再把 `"null"` 推回电脑，造成两端污染。
- **安卓端**：
  - 新增 `JsonKit.kt`（`textOrNull` / `textOrEmpty` / `cleanNullLiteral`）：先判断 `has()` 与 `isNull()` 再取文本，所有快照字段、官网接口字段、更新接口、区划/场景 JSON、同步包清单统一使用。
  - 安卓数据库 `VERSION` 5 → 6：启动升级时清理 `PostOfficeInformation`（ZipCode/Jinrong/Address/Phone/Time/SiteSuffix/OpenHours/DeletedAt）、`Postmark`（Note/JingInformation/JingCards/DeletedAt）、`Image`（Name/DeletedAt）中整格恰为 `null`（忽略大小写与首尾空白）的字面量，恢复为 SQL `NULL`；不改 `UpdatedAt`，不影响真实内容和同步合并。
  - 更新下载资产名额外剥离 `.null` 后缀并把字面量 `null` 当作空名，避免下载文件名异常。
- **PC 端**：
  - 数据库 schema v6：`db.cleanup_null_literals()` 在每次启动迁移时无损清理同样字段（含 `ImageMeta`），启动日志报告清理数量。
  - `lan.apply_payload` / `store_image` / `sync.merge_zip` 入口统一把整格字面量 `"null"` 清洗为 `None`，旧版手机仍可连接但不会再把 `"null"` 写入电脑。
  - 迁移前自动备份（`backups/Post_YYYYMMDD_HHMMSS_升级前v5.db`）。

## 验证摘要

- PC pytest：**82 项全部通过**（新增 3 项 `null` 字面量清理与入口清洗测试）；安卓 JVM 单测：**29 项全部通过**（新增 4 项 JSON null / 更新资产名测试）。
- 模拟器（Android 17 / API 37.1）：构造含 `"null"` 字面量的 v5 旧库（网点后缀/邮编/地址/电话/营业时间、跑戳备注/景戳信息/戳卡、图片名/删除标记，以及正常后缀「（暂停）」和图片二进制），覆盖安装 v3.2.8 debug 后正常启动不闪退；数据库升至 v6，所有 `"null"` 字段恢复为 `NULL`，正常后缀与 185 字节图片完整保留；后台自动补齐全国网点后全库 `"null"` 残留为 0。
- PC 部署：`E:\集邮\集邮管理系统` 已替换为 `集邮管理系统-v3.2.8.exe` 并删除 v3.2.7；启动自动备份并升级 v5→v6，`quick_check=ok`，原有一个被旧手机写入的 `Address = "null"` 已清理，网点/跑戳/戳图数量完整保留。
- GitHub 与 Gitee Release `v3.2.8` 均已上传四个资产并校验可下载；Gitee 发布时清理了 v2.0.0～v3.2.6 旧发行版以释放 1GB 附件配额。
- 本次按「先在虚拟机实验、之后再动实机」执行，未改动真机上的数据与安装包。

## 升级方式

- Windows：用 `StampAlbum-3.2.8-PC.exe` 替换程序目录旧 exe（保留同目录 `Post.db`、`settings.json`、`backups/`、`cache/`），或应用内检查更新。
- 安卓：`StampAlbum-3.2.8-Android.apk` 覆盖安装（同签名保留全部数据），启动后自动清理历史 `"null"` 字面量；也可在应用内检查更新安装。

## 发布资产

| 资产 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `StampAlbum-3.2.8-PC.exe` | 68,445,903 | `5856476c91a79d5df1173a40cbb3cddf678c19ce712cf3feee970d924d72cf6b` |
| `StampAlbum-3.2.8-Android.apk` | 12,570,383 | `74b65c6e90fcec97ff19d64cdf098b96e1c3acd84a7c136c97e3b3df139048d8` |
| `StampAlbum-3.2.8-Android-debug.apk` | 19,458,646 | `81d7c849a7971b60f5cfeb3273cd64b4a6bc5ceeebb66291084dbc396215e9e5` |

详细测试记录见 `docs/v3.2.8-test-report.md`。
