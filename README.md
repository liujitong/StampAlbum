# 邮戳集邮册（StampAlbum）v3.2.8

集邮网点与跑戳记录管理系统：PC 端（PySide6 + QFluentWidgets，Fluent 风格）与安卓端（Kotlin + Jetpack Compose，Material 3 Expressive）同步升级，功能尽量一致。v3.2.8 修复安卓端从电脑同步/下载数据后名称后缀、地址、电话、备注、图片名等空字段显示为字面量 `null` 的问题，并在双端升级时无损清理历史 `"null"` 字面量（数据库 schema v6）。v3.2.7 修复安卓端旧库升级闪退、局域网互传稳定性与同步进度显示；v3.2.6 修复 PC 端保存/写库卡顿；v3.2.5 起仅保留**中国大陆 31 个省级行政区**并自动后台补齐全国网点记录。

- **PC**：Windows，PySide6 6.11 + QFluentWidgets 1.11，浅色 / 深色主题
- **安卓**：Android 8.0+（minSdk 26），Jetpack Compose + Material 3，浅色 / 深色 / 跟随系统
- **数据库**：SQLite（WAL），表 PostOfficeInformation / Postmark / Image / ImageMeta / SyncLog；数据库 schema v6（启动清理历史 `"null"` 字面量），旧 v3/v3.1/v4/v5 库启动时自动备份并无损升级
- **同步**：同步包 v2（zip + SHA-256 + 增量 + 软删除）与局域网直传 v2（gzip + ETag + HMAC + 戳图 + 长期信任免配对码），双端互通；营业日程、营业时间、风景戳/文化日戳条目及关联图片（按 `Image.UID`）、图片自定义名称全部随同步传播
- **应用更新**：PC 与安卓内置更新模块，从 GitHub / Gitee Release 发现新版本、下载并校验 SHA-256，PC 自替换重启、安卓调起系统安装

## v3.2.8 亮点（详见 [docs/release-notes-v3.2.8.md](docs/release-notes-v3.2.8.md) 与 [docs/v3.2.8-test-report.md](docs/v3.2.8-test-report.md)）

| 方向 | 落地 |
| --- | --- |
| 名称后缀显示 `null` 修复 | 根因是安卓 `org.json` 的 `optString()` 把 JSON `null` 读成字面量 `"null"` 并写入数据库；新增 `textOrNull`/`textOrEmpty` 空值安全读取，覆盖快照合并、官网接口、同步包、更新检查等全部 JSON 入口 |
| 历史数据无损清理 | 安卓数据库 v5→v6、PC schema v5→v6 升级时自动把所有收件/历史记录中整格恰为 `null` 的字段恢复为 SQL `NULL`，不修改真实内容与 `UpdatedAt`；PC 局域网接收与同步包导入同时清洗旧客户端的 `"null"` |
| 测试与发布 | PC pytest **82 passed**、安卓 JVM **29 passed**；模拟器 v5 旧库覆盖升级实测通过（正常后缀与图片二进制保留，`"null"` 残留为 0）；PC 部署 `集邮管理系统-v3.2.8.exe` 并删除旧版 |

## v3.2.7 亮点（详见 [docs/release-notes-v3.2.7.md](docs/release-notes-v3.2.7.md) 与 [docs/v3.2.7-test-report.md](docs/v3.2.7-test-report.md)）

| 方向 | 落地 |
| --- | --- |
| 旧库升级修复 | 安卓旧库包含 2 MB+ 大图时不再因 CursorWindow 超限闪退（分块计算 SHA-256）；旧 `SyncLog` 表结构无损重建；真机 417 MB 旧库覆盖升级正常 |
| 局域网互传稳定性 | Android 17+ 申请 `ACCESS_LOCAL_NETWORK`；PC `MAX_APPLY_BODY` 64 MB；安卓分片上传（网点 4000/跑戳 8000/图片 10000）；双端确定性 UID + 自然键归并避免重复；修复重复推全库/重复传图；新增 `Postmark(PostOfficeUID)` 索引 |
| 同步进度可见 | 安卓端显示分阶段计数与百分比进度条（如 `正在合并网点 9000/54687… 25%`）；PC 端传输动态显示快照打包/发送、批次接收与图片接收 |
| 测试与发布 | PC pytest **79 passed**、安卓 JVM **25 passed**；模拟器完整同步与增量同步通过；PC / 安卓版本 **3.2.7**（安卓 `versionCode = 12`）；发布资产见下 |

## v3.2.6 亮点（详见 [docs/release-notes-v3.2.6.md](docs/release-notes-v3.2.6.md) 与 [docs/v3.2.6-test-report.md](docs/v3.2.6-test-report.md)）

| 方向 | 落地 |
| --- | --- |
| 写库卡顿根因与修复 | 真实库批量新增 45,000 条仅 2.96 秒（15,180 条/秒），瓶颈是保存后同步重算全部隐藏页面（4.61 秒）与详情重复解码 5 张戳图（0.70 秒）。隐藏页改为可见时才刷新，主题切换只重绘当前页；详情刷新屏蔽重复选区信号，缩略图用 512 项 LRU 缓存 + `QImageReader` 解码降采样 |
| 实测收益 | 保存单条跑戳全链路约 **5.3 秒 → 0.14 秒**；主窗口启动 **4.90 秒 → 1.26 秒**；统计中心 **1.57 → 0.93 秒**、成就中心 **1.18 → 0.46 秒**、工作台 **1.38 → 0.67 秒**；成就命名戳图查询 **0.496 → 0.001 秒** |
| 兼容与无损 | 数据库 schema 保持 v5，旧库直接可用；不改同步包与局域网协议；真实 `Post.db` 未改动，仅在副本上做基准与冒烟 |
| 测试与发布 | PC pytest **78 项全部通过**（新增 2 项性能回归）；安卓 JVM 单测 **25 项全部通过**（`versionCode = 11`）；打包版隔离副本启动 15 秒响应正常、`crash.log` 0 字节；PC / 安卓版本 **3.2.6**；部署 `集邮管理系统-v3.2.6.exe` 并删除旧版 |

## v3.2.5 亮点（详见 [docs/release-notes-v3.2.5.md](docs/release-notes-v3.2.5.md) 与 [docs/v3.2.5-test-report.md](docs/v3.2.5-test-report.md)）

| 方向 | 落地 |
| --- | --- |
| 删除港澳台 | 双端区划数据只保留大陆 31 省；旧库升级软删除港澳台网点、景戳与戳图并清空大字段、保留同步墓碑；官网抓取、写库、同步包与局域网导入均过滤港澳台；成就「走遍神州」改为 31 省 |
| 全国 31 省自动补齐 | 全新库 / 缺少任一省份 / 升级后首次校验时，启动后后台自动运行 31 个省级任务（add 模式，并发默认 4），只补缺失网点、不改既有资料；全部成功才写 `national_fill_v1` 标记，失败不标记并在下次启动或 10 分钟后重试；官网更新页显示判定原因与进度 |
| 无损过渡 | PC schema v4→v5、安卓数据库 v4→v5；真实工作库副本迁移 1.19 秒完成，9,148 个有效网点完整保留，`quick_check=ok` |
| 测试与发布 | PC pytest **76 项全部通过**（新增 8 项）；安卓 JVM 单测 **25 项全部通过**（新增 3 项）；隔离真实库冒烟启动自动补齐 31 省任务正常（13 秒完成 5 省、新增 6,111 条、0 失败）；PC / 安卓版本 **3.2.5**（安卓 `versionCode = 10`）；部署 `集邮管理系统-v3.2.5.exe` 并删除旧版 |

## v3.2.4 亮点（详见 [docs/release-notes-v3.2.4.md](docs/release-notes-v3.2.4.md) 与 [docs/v3.2.4-test-report.md](docs/v3.2.4-test-report.md)）

| 方向 | 落地 |
| --- | --- |
| 修复「内部又黑又白」 | 根因是 Windows 系统为深色主题时，Qt 原生控件继承系统深色调色板，而 QFluentWidgets 处于浅色主题。现在 `theme.apply_theme` 同步设置整个应用的 `QPalette`（随浅色/深色主题与品牌色切换），原生控件不再跟随系统深色变黑 |
| 原生数据控件统一美化 | 网点管理、统计中心、官网更新（区域树/结果表/历史表/实时日志）、备份恢复列表、局域网日志统一纳入应用级样式：柔和表面色、浅色表头、圆角、悬停与选中态、行分隔线、无沉陷边框；日志框使用等宽字体与主题表面色 |
| 网点管理页与详情栏 | 表格放入圆角卡片，行高 44、表头 38，列宽重新平衡，长文本保留悬停提示；营业日程列只显示星期摘要并在悬停提示中给出完整营业时间；详情栏固定舒适宽度（430–500px）且长戳卡名的选图按钮可收缩，切换网点时详情自动回到顶部，右侧卡片不再横向/纵向截断 |
| 跨主题与多尺寸验证 | 浅色/深色主题、100%–150% 字号、1100×720 / 1280×820 / 1440×900 窗口下实测；PC pytest **68 项全部通过**（新增原生控件调色板与详情栏布局回归测试）；安卓 JVM 单测 **22 项全部通过**；打包版 v3.2.4 用隔离真实库副本启动 25 秒无异常 |
| 同步发布 | PC 与安卓版本均升至 **3.2.4**（安卓 `versionCode = 9`）；部署 `集邮管理系统-v3.2.4.exe` 并删除旧版；GitHub / Gitee Release 上传 4 个资产 |

## v3.2.3 亮点（详见 [docs/release-notes-v3.2.3.md](docs/release-notes-v3.2.3.md) 与 [docs/v3.2.3-test-report.md](docs/v3.2.3-test-report.md)）

| 方向 | 落地 |
| --- | --- |
| 风景戳/文化日戳改版 | 不再自动拆分识别；标题「风景戳/文化日戳」下是 `1、2、3、…` 编号条目，可手动添加、删除；每项填写风景戳/文化日戳名称，并通过弹窗从本局已上传戳卡图片中选择对应图片（显示缩略图、`#序号 名称`，可清除选择），不再手填「对应戳卡名称」 |
| 本局无景戳 | 景戳状态为「本局无景戳」时，整个区域置灰并禁用添加/删除/编辑；切换回其他状态自动恢复，PC 与安卓一致 |
| 旧数据无损迁移 | 不新增数据库列：读取旧版 `JingInformation` + `JingCards` 自动转换为新版条目，旧手填戳卡名保留为 `legacy` 提示、旧数量保留为 `qty` 提示；首次升级按旧戳卡名或景图名称唯一匹配本局图片（排除「日戳/营业」误配），多候选/无候选留待手选，不猜测；保存写入 `JingCards` 新格式 `{"v":2,"items":[{"name":"…","image":"<Image.UID>"}]}`，并回写 `JingInformation` 供统计/搜索/导出兼容；同步与局域网按 `Image.UID` 保持图片关联 |
| 成就与体验 | 统计与「戳卡有名」成就统一兼容新旧格式，成就描述改为“为 10 种景图选择对应戳卡图片”；PC 在添加/删除/上传/改名/删除图片时保留未保存草稿，安卓选中图片高亮并打勾；双方保存后按有效图片 UID 清理 |
| 测试与发布 | PC pytest **67 项全部通过**（新增 6 项景戳条目/迁移/匹配/成就测试，并重写 UI 冒烟场景编辑器测试）；安卓 JVM 单测 **22 项全部通过**（新增 6 项 `ScenesEntriesTest`）；安卓模拟器实测添加/删除/选图/保存持久化/无景戳置灰；打包版 v3.2.3 用真实工作库副本启动无异常；GitHub / Gitee Release 上传 4 个资产 |

## v3.2.2 亮点（详见 [docs/release-notes-v3.2.2.md](docs/release-notes-v3.2.2.md) 与 [docs/v3.2.2-test-report.md](docs/v3.2.2-test-report.md)）

| 方向 | 落地 |
| --- | --- |
| 固定三行戳图文案 | 画廊卡片、大图查看、网点详情戳记图片统一三行：第一行「戳卡名称」（已改名则显示自定义名，如“日戳”，未命名为“未命名戳卡”）；第二行「网点全称」（如“王岗邮政支局”，自动附带“（暂停）/（疑似撤销）”等后缀）；第三行「省·市·县」（以 `·` 连接，如“黑龙江省·哈尔滨市·南岗区”），所有字段完整输出 |
| 跨分辨率完整显示 | PC 卡片按字体度量动态撑高、三行均允许换行；安卓卡片移除固定 58dp 文案高度与 `maxLines=1` 省略，大图标题与网点详情 FlowRow 三行完整换行；PC 覆盖 760/960/1280/1920 窗口宽度与 100%/125%/150% 字号，安卓模拟器实测 411dp / 360dp / 320dp 宽度、1.3 倍系统字体及超长名称+超长省市区压力样例，均无截断 |
| 兼容与无损 | 不修改数据库 schema，直接读取既有 `Sitename` / `SiteSuffix` / `Province` / `City` / `County` / `Image.Name`；旧库、旧配置、旧图片和旧同步包无需迁移，升级零风险；大图“另存为”文件名改用三行中前两行生成 |
| 测试与发布 | PC pytest 61 项通过（新增 7 项文案/换行/多宽度测试）；安卓 JVM 单测 16 项通过（新增 5 项）；debug/release APK 构建成功；打包版 v3.2.2 使用真实工作库副本启动正常；部署 `集邮管理系统-v3.2.2.exe` 并删除 v3.2.1 旧版；GitHub / Gitee Release 均上传 4 个资产并校验 |

## v3.2.1 亮点（详见 [docs/release-notes-v3.2.1.md](docs/release-notes-v3.2.1.md) 与 [docs/v3.2.1-test-report.md](docs/v3.2.1-test-report.md)）

| 方向 | 落地 |
| --- | --- |
| 官网更新后闪退修复 | 定位 `FlowLayout` 清理时把 `QWidget` 当 `QLayoutItem` 调用 `.widget()` 的异常；统一 `clear_layout()` + `safe_connect()`，更新状态锁内深拷贝快照，收尾刷新延后到事件循环；打包版全局异常/线程异常/Qt Critical 与 `faulthandler` 日志 |
| 局域网互传 · 互传式体验 | PC 打开即自动监听（`lan_auto_start`）；安卓进入同步页自动发现：已信任设备/上次 IP → UDP/定向广播 → /24 并发扫描 + 热点网段兜底；首次 6 位配对码后保存信任密钥，后续免 IP、免配对码、免点击自动同步并补齐戳图；双端可清除信任 |
| 打包版验证 | 隔离真实工作库副本，打包版自动执行 34 个省级全量官网更新任务（54,669 条返回、0 失败），任务完成后进程存活、局域网 API 正常、无 ERROR/traceback |
| 测试与构建 | PC pytest 54 项通过（含 4 项闪退回归）；安卓 JVM 单测 11 项通过，debug/release APK 构建成功；Redmi K90 真机覆盖安装 v3.2.1 保留原数据（123 已集 / 185 戳图 / 32 成就） |

## v3.2 亮点（详见 [docs/v3.2-changelog.md](docs/v3.2-changelog.md) 与 [docs/release-notes-v3.2.0.md](docs/release-notes-v3.2.0.md)）

| 需求 | 落地 |
| --- | --- |
| 营业日程 | 周一至周日拆成 7 个独立色块：营业绿、休息红、未知灰；点按循环切换；同时解析并展示官网 `opentime` / `todayTime` / `yytime` 营业时间，写入 `OpenHours`，旧的 `Time` 保持兼容摘要 |
| 旧库无损升级 | `schema v4`：新增 OpenMon..OpenSun / OpenHours / Postmark.JingCards / Image.Name / ImageMeta.Name；旧 `Time` 文本（如“周一营业；周六不营业”）自动回填 7 天标记，其余字段、图片 BLOB、跑戳记录、旧历史列全部原样保留；PC 启动升级前自动备份；迁移幂等 |
| 景戳拆分与戳卡命名 | （v3.2.3 起已改为手动添加/删除条目并选择对应戳卡图片）历史：按顿号、逗号、句号、分号、斜杠、竖线、换行拆分景图，支持 `*2`、`×3`、`（2枚）` 数量后缀；实时显示“识别到 N 种景图 · 合计 M 枚”；为每种景图填写对应戳卡名称（JingCards JSON），保留未变化景图的旧名称 |
| 图片自定义命名 | 每张上传图片可改名（如“日戳”“风景戳·黄山迎客松”），PC 与安卓详情页、画廊标题、大图查看、导出/同步、画廊搜索均使用自定义名称 |
| 应用内更新 | 更新源可选自动（Gitee + GitHub）/ 仅 Gitee / 仅 GitHub；版本比较、资产筛选、HTTPS 下载、SHA-256 强制校验、失败清理；PC 仅打包版支持自替换重启；安卓通过 FileProvider 调起系统安装 |
| 移除早期地图功能 | 删除 PC/安卓地图页面、地理计算、定位设置、高德 Key 配置与相关文档/测试/构建说明；区划数据仅保留省/市名称用于筛选与官网更新任务；旧库历史列仅作兼容保留，不再读取写入 |
| 界面与体验 | PC 对话框统一边距/标签宽度/按钮等宽右对齐，成就墙卡片固定尺寸与描述/进度对齐，筛选栏与空状态补齐；安卓成就卡片固定高度、描述/进度/数值对齐，工作台徽章卡片对齐，设置页重写 |
| 测试与发布 | PC pytest 49 项通过（含真实工作库副本迁移验证）；安卓 JVM 单测 10 项通过，debug/release APK 构建通过；PC 单文件 exe、安卓 APK、SHA256SUMS 与 Release |

## 历史版本亮点

- **v3.1**：92 项成就、七大分类、五档位与六级称号；统计可视化（完成度环形图、活跃热力图、趋势、省份/城市排行）；PC 配置/缓存/备份只落程序目录。详见 [docs/v3.1-changelog.md](docs/v3.1-changelog.md)。
- **v3.0**：现代界面；统一「数据同步」页（同步包 + 局域网直传）；官网更新中心（按省/市并发、后台、月度定时）；备份与体检。详见 [docs/v3-changelog.md](docs/v3-changelog.md)。

## 目录

    StampAlbum/
    ├─ pc/                 PC 端（PySide6 + Fluent）
    │  ├─ main.py
    │  ├─ app/             配置、数据库、仓储、区划、官网更新、同步、局域网、备份、应用更新、界面
    │  ├─ app/data/        china_regions.json（仅省/市名称）
    │  ├─ resources/       应用图标
    │  └─ build.py         PyInstaller 打包
    ├─ android/            安卓端（Kotlin + Compose Material 3）
    ├─ tests/              PC pytest 测试套件
    ├─ scripts/            发布脚本
    ├─ data/               本地数据库（私有数据，已排除）
    ├─ backups/            自动备份（私有数据，已排除）
    ├─ docs/               设计调研、功能对照、协议、更新日志与发布文档
    └─ .github/workflows/  CI

## 私有数据声明

`data/`、`backups/`、`*.db`、`*.zip`、keystore、签名证书、令牌只用于本机，不会提交或上传。仓库不含任何网点、跑戳或戳图数据；安卓端首次运行为空库，可从 PC 通过同步包或局域网直传导入，也可直接在「官网更新中心」抓取。

## 快速开始（PC）

    cd pc
    python -m pip install -r requirements.txt
    python main.py

首次启动会在 `data/Post.db` 创建空库；已有旧库直接选择即可自动升级（升级前自动在 `backups/` 生成一份“升级前v3”备份，失败会中止启动）。配置、缓存、备份、错误日志、更新下载均只保存在 exe/程序目录。

运行测试：

    $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
    $env:QT_QPA_PLATFORM = "offscreen"
    D:\Python\Python314\python.exe -m pytest tests -q

打包 exe（已内置 `china_regions.json`）：

    python pc/build.py
    # 输出 dist/邮戳集邮册.exe；发布资产重命名为 StampAlbum-3.2.7-PC.exe
    # 数据库 Post.db 放在 exe 同目录（或同目录 data/ 下）

## 快速开始（安卓）

环境：JDK 21、Android SDK Platform 37、Build-Tools 36、Gradle 9.5（AGP 9.3.2 内置 Kotlin）。

    cd android
    gradle clean testDebugUnitTest assembleDebug assembleRelease --offline
    # 产物：app/build/outputs/apk/debug/app-debug.apk、.../release/app-release.apk

> **Windows 中文路径提示**：Gradle 9 的测试工作进程在项目路径含中文时可能出现 `ClassNotFoundException`。运行单测时可先建立英文路径联接再执行：
>
>     New-Item -ItemType Junction -Path C:\stamp_ascii -Target E:\集邮管理系统\StampAlbum
>     cd C:\stamp_ascii\android
>     gradle clean testDebugUnitTest assembleDebug assembleRelease --offline

安卓正式包使用 `android/keystore.properties` 签名；应用内更新使用 FileProvider 把下载到应用缓存 `updates/` 的 APK 交给系统安装，首次需在系统设置允许“安装未知应用”。

## 官网更新中心

1. 打开「官网更新中心」，勾选要更新的省份（可展开只选部分城市）；首次使用可点「已导入省份」或「全国」。
2. 选择模式：**智能**（推荐，新增 + 只更新变化字段）、**仅新增**、**全量核对**（并把本区域未返回的存量网点标记「（疑似撤销）」，不删除，供人工复核）。
3. 设置并发（1–8）、可先开「试运行」看统计；点「开始后台更新」。任务在后台运行，可切换页面，随时可停止。
4. 更新会写入周一至周日营业标记与官网营业时间（`opentime` 优先，其次 `todayTime`，最后非空的 `yytime`）；官网未返回时间时不会覆盖已有营业时间。
5. 在「月度自动更新」中设置每月执行日与时间、范围（只更新已导入省份 / 全国）。安卓通过 AlarmManager 后台唤醒，PC 在应用运行期间检查到期并补跑。
6. 数据来源为中国邮政官网网点查询接口；请合理设置并发，更新失败不会影响本地数据。

## 数据同步（同一页面）

- **同步包**：导出（可选压缩图片、可选仅导出自某时间之后的增量）→ 通过任意方式传到另一设备 → 导入页「预览」查看新增/更新/删除数量 → 「应用」。导入前自动备份；包内每个文件校验 SHA-256。营业日程、营业时间、风景戳/文化日戳条目（关联图片按 `Image.UID`）、图片自定义名称均随包同步；旧版同步包缺少这些字段时保留本地值，旧格式景戳文字在接收端按同样规则无损转换。
- **局域网直传**（手机个人热点 → 电脑，或同一 Wi-Fi）：
  1. PC 端打开程序即自动监听 8765（设置 `lan_auto_start=true`，默认开启）；同步页显示地址、6 位配对码与二维码；
  2. 手机开「个人热点」让电脑连接（或两者连同一 Wi-Fi），安卓端打开「数据同步 → 局域网直传」会自动发现电脑；
  3. **首次**输入电脑端 6 位配对码并点「一键同步」；PC 在数据库保存设备信任（仅存密钥哈希），手机保存信任密钥；
  4. **以后**再次进入同步页，发现已信任电脑会自动同步并补齐戳图，无需输入 IP、配对码或点按钮；界面同时保留「自动发现 / 一键同步 / 手动 IP」入口。PC「清除信任设备」与手机「清除本机信任」可随时撤销。
  5. 注意：应用无法自动打开手机个人热点，需先在系统里打开热点开关；自动发现失败（如 AP 隔离）时可手动填写电脑 IP（端口 8765）。仅改图片名称也会通过 `X-Image-Name` 同步。

协议细节见 [docs/lan-sync.md](docs/lan-sync.md)，同步包格式见 [docs/sync-format.md](docs/sync-format.md)。防火墙首次提示请允许专用网络；公共 Wi-Fi 若开启 AP 隔离，请改用手动 IP 或同步包。

## 应用程序内更新

- 入口：PC「设置 → 应用更新」，安卓「设置 → 应用更新」；更新源可选自动（Gitee + GitHub）、仅 Gitee、仅 GitHub；支持打开设置/启动时自动检查。
- Release 资产命名：`StampAlbum-3.2.8-PC.exe`、`StampAlbum-3.2.8-Android.apk`、`StampAlbum-3.2.8-Android-debug.apk`、`SHA256SUMS.txt`。
- 安全：只接受 HTTPS 资产链接；下载先写 `.part`，APK 检查 ZIP 文件头；Release 附带校验文件时强制比对 SHA-256，不匹配立即删除；PC 安装脚本做 PID 等待与重试并记录 `apply_update.log`；安卓通过 FileProvider 授权安装。
- 发布：`scripts/publish_release.ps1` 可把 `dist/` 资产发布到 Gitee 与 GitHub Release。

## 目录文档

- [docs/design-research.md](docs/design-research.md) — 界面、同步与并发调研
- [docs/v3.2.8-test-report.md](docs/v3.2.8-test-report.md) — v3.2.8 测试总结
- [docs/release-notes-v3.2.8.md](docs/release-notes-v3.2.8.md) — v3.2.8 Release 说明
- [docs/v3.2.7-test-report.md](docs/v3.2.7-test-report.md) — v3.2.7 测试总结
- [docs/release-notes-v3.2.7.md](docs/release-notes-v3.2.7.md) — v3.2.7 Release 说明
- [docs/v3.2.6-test-report.md](docs/v3.2.6-test-report.md) — v3.2.6 测试总结
- [docs/release-notes-v3.2.6.md](docs/release-notes-v3.2.6.md) — v3.2.6 Release 说明
- [docs/v3.2.5-test-report.md](docs/v3.2.5-test-report.md) — v3.2.5 测试总结
- [docs/release-notes-v3.2.5.md](docs/release-notes-v3.2.5.md) — v3.2.5 Release 说明
- [docs/v3.2.4-test-report.md](docs/v3.2.4-test-report.md) — v3.2.4 测试总结
- [docs/release-notes-v3.2.4.md](docs/release-notes-v3.2.4.md) — v3.2.4 Release 说明
- [docs/v3.2.3-test-report.md](docs/v3.2.3-test-report.md) — v3.2.3 测试总结
- [docs/release-notes-v3.2.3.md](docs/release-notes-v3.2.3.md) — v3.2.3 Release 说明
- [docs/v3.2.2-test-report.md](docs/v3.2.2-test-report.md) — v3.2.2 测试总结
- [docs/release-notes-v3.2.2.md](docs/release-notes-v3.2.2.md) — v3.2.2 Release 说明
- [docs/v3.2.1-test-report.md](docs/v3.2.1-test-report.md) — v3.2.1 测试总结
- [docs/release-notes-v3.2.1.md](docs/release-notes-v3.2.1.md) — v3.2.1 Release 说明
- [docs/v3.2-changelog.md](docs/v3.2-changelog.md) — 3.2.0 更新日志
- [docs/release-notes-v3.2.0.md](docs/release-notes-v3.2.0.md) — v3.2.0 Release 说明
- [docs/feature-parity.md](docs/feature-parity.md) — PC 与安卓功能对照
- [docs/sync-format.md](docs/sync-format.md) — 同步包 v2 格式
- [docs/lan-sync.md](docs/lan-sync.md) — 局域网直传 v2 协议
- [docs/release.md](docs/release.md) — 构建、签名与发布流程

## 版本管理

- GitHub：https://github.com/liujitong/StampAlbum
- Gitee：https://gitee.com/liujitong/StampAlbum

## 已知限制

- 安卓端不内置网点数据；首次使用请从 PC 同步或直接使用官网更新中心。
- 官网不提供经纬度，因此本版本不包含任何地图相关功能。
- 局域网 HTTP 无 TLS，配对码与签名用于防误连与防篡改，请只在可信 Wi-Fi 使用；服务仅 PC 端监听。
- 图片压缩导出只影响同步包内副本，不改动本机原图。
- 两台设备时钟偏差较大时「最后修改时间优先」可能不符合直觉，建议开启自动对时。
- PC exe 为自签名证书，SmartScreen 可能提示未知发布者；Android Release APK 使用项目本地 keystore 正式签名。