# v3.1.0 发布说明

## 邮戳集邮册 v3.1.0

### 新增
- **成就中心**：92 项成就（收集里程/地理足迹/集戳造诣/坚持打卡/收藏整理/隐藏彩蛋/终极荣耀），铜/银/金/铂金/传说五档位，积分等级从「初来乍到」到「传说宗师」。
- **统计可视化**：完成度环形图、近 182 天活跃热力图、连续打卡、近 12 个月活跃趋势、省份完成率排行、城市收集排行、覆盖率与成就等级概览（PC 与安卓一致）。
- **便携配置**：PC 端 `settings.json`、`cache/`、`backups/`、`error.log` 全部保存于程序所在目录，不再写入 `%APPDATA%` / `%LOCALAPPDATA%`。

### 测试
- PC pytest：49 项通过。
- 安卓 JVM 单测：11 项通过（GeoMath 8 + AchievementEngine 3）。
- 安卓 release/debug APK、PC 单文件 exe 构建通过，并通过离屏启动冒烟测试。

### 校验文件
请下载 `SHA256SUMS.txt` 核对安装包完整性。

## 下载
- `StampAlbum-3.1.0-PC.exe`：Windows PC 单文件版，建议放入 `Post.db` 同目录使用。
- `StampAlbum-3.1.0-Android.apk`：安卓正式签名版（versionCode 4）。
- `StampAlbum-3.1.0-Android-debug.apk`：安卓调试版。
- `SHA256SUMS.txt`：SHA-256 校验值。