# 邮戳集邮册（StampAlbum）v3.1

集邮网点与跑戳记录管理系统：PC 端（PySide6 + QFluentWidgets，Fluent 风格）与安卓端（Kotlin + Jetpack Compose，Material 3 Expressive）同步升级，功能尽量一致；v3.0 带来工作台、官网更新中心、邮戳地图、统一数据同步页（同步包 + 局域网直传）与备份体检，v3.1 进一步补齐体系化成就中心、统计可视化与“配置只落程序目录”。

- **PC**：Windows，PySide6 6.11 + QFluentWidgets 1.11，浅色 / 深色主题
- **安卓**：Android 8.0+（minSdk 26），Jetpack Compose + Material 3，浅色 / 深色 / 跟随系统
- **数据库**：SQLite（WAL），表 PostOfficeInformation / Postmark / Image / SyncLog，旧库自动升级到 schema v3
- **同步**：同步包 v2（zip + SHA-256 + 增量 + 软删除）与局域网直传 v2（gzip + ETag + HMAC + 戳图），双端互通
- **地图**：高德免 Key 瓦片底图 + 内置全国 34 省 / 369 市 / 2840 区县离线定位，零配置可用

## v3.1 亮点（详见 [docs/v3.1-changelog.md](docs/v3.1-changelog.md) 与 [docs/achievements-research.md](docs/achievements-research.md)）

| 需求 | 落地 |
| --- | --- |
| 全面成就系统 | 92 项成就、七大分类、五档位（铜→传说）、积分与六级称号、隐藏彩蛋、终极荣耀；PC/安卓同一套 key/阈值/积分；PC 新增「成就中心」页，安卓新增成就中心 + 工作台等级卡 |
| 统计可视化 | 完成度环形图、近 182 天活跃热力图、连续打卡、近 12 个月活跃趋势、省份完成率/城市收集排行、覆盖率与成就概览；双端一致，保留明细表与 CSV 导出 |
| 配置只落程序目录 | PC 的 `settings.json`/`cache/`/`backups/`/`error.log` 全部位于 exe 所在目录，不写 `%APPDATA%`/`%LOCALAPPDATA%`；已清理旧遗留 |
| 测试与发布 | PC pytest 49 项、安卓 JVM 单测 11 项通过；安卓 debug/release APK、PC 单文件 exe、SHA256 校验与 Gitee Release |

## v3.0 亮点

| 需求 | 落地 |
| --- | --- |
| 现代界面 | PC 工作台 / 地图 / 更新中心 / 同步页全新设计；安卓 Material 3 Expressive 品牌主题（青绿 + 朱砂 + 暖纸）、新底部导航；调研依据见 [docs/design-research.md](docs/design-research.md) |
| 同步与局域网合一 | PC 与安卓均为同一「数据同步」页，分段切换「同步包 / 局域网直传」；局域网 v2 支持自动发现、ETag 304、gzip、HMAC、戳图传输、智能双向合并 |
| 官网数据更新 | 废弃粘贴文本导入，改为「官网更新中心」：按省/市勾选、1–8 并发、抓取并发 + 写库串行、add/smart/full 三种模式、试运行、后台运行与停止、结果/日志/历史、月度定时（安卓 AlarmManager 后台唤醒） |
| 地图 | 高德免 Key 矢量/卫星瓦片、离线区县近似定位、收藏/完成着色、只看收藏、高德导航；可选自备高德 Key 精确定位，PC 支持拖动校准 |
| 体验与安全 | 全字段搜索、状态筛选、收藏、成就徽章、备份/体检/孤儿清理、WAL、导入前自动备份、zip 白名单与大小校验、PIN 5 次锁定 60 秒、写操作签名 |
| 双端一致 | 功能对照见 [docs/feature-parity.md](docs/feature-parity.md)；同步包与局域网协议完全互通 |
| 测试与留痕 | PC pytest 45 项、安卓 JVM 单测 8 项全部通过；Git 分主题提交留痕 |

完整变更见 [docs/v3-changelog.md](docs/v3-changelog.md)。

## 目录

    StampAlbum/
    ├─ pc/                 PC 端（PySide6 + Fluent）
    │  ├─ main.py
    │  ├─ app/             配置、数据库、仓储、地图、官网更新、同步、局域网、备份、界面
    │  ├─ app/data/        china_regions.json（省市区县中心点）
    │  ├─ resources/       应用图标
    │  └─ build.py         PyInstaller 打包
    ├─ android/            安卓端（Kotlin + Compose Material 3）
    ├─ tests/              PC pytest 测试套件
    ├─ scripts/            build_regions.py 生成区县中心点数据
    ├─ data/               本地数据库（私有数据，已排除）
    ├─ backups/            自动备份（私有数据，已排除）
    ├─ docs/               设计调研、功能对照、协议、地图、发布文档
    └─ .github/workflows/  CI

## 私有数据声明

`data/`、`backups/`、`*.db`、`*.zip`、keystore、签名证书、令牌只用于本机，不会提交或上传。仓库不含任何网点、跑戳或戳图数据；安卓端首次运行为空库，可从 PC 通过同步包或局域网直传导入，也可直接在「官网更新中心」抓取。

## 快速开始（PC）

    cd pc
    python -m pip install -r requirements.txt
    python main.py

首次启动会在 `data/Post.db` 创建空库；已有旧库直接选择即可自动升级。可在「设置」中切换数据库路径。

运行测试（注意需要禁用第三方 pytest 插件自动加载，避免本机无关插件依赖冲突）：

    $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
    D:\Python\Python314\python.exe -m pytest tests -q

打包 exe（已内置 `china_regions.json`）：

    python pc/build.py
    # 输出 dist/邮戳集邮册.exe；data/Post.db 放在 exe 同目录 data 文件夹

## 快速开始（安卓）

环境：JDK 21、Android SDK Platform 37、Build-Tools 36、Gradle 9.5（AGP 9.3.2 内置 Kotlin）。

    cd android
    gradle assembleDebug          # 或 gradle assembleRelease（读取 keystore.properties 正式签名）
    gradle testDebugUnitTest      # JVM 单元测试（GeoMath / 协议 HMAC）

> **Windows 中文路径提示**：Gradle 9 的测试工作进程在项目路径含中文时（如 `E:\集邮管理系统\...`）会出现 `ClassNotFoundException`（编译与打包不受影响）。运行单测时可先建立英文路径联接再执行：
>
>     New-Item -ItemType Junction -Path C:\stamp_ascii -Target E:\集邮管理系统\StampAlbum
>     cd C:\stamp_ascii\android
>     gradle testDebugUnitTest
>
> `assembleDebug / assembleRelease` 在中文路径下可直接运行（`android.overridePathCheck=true` 已写入 `gradle.properties`）。

## 官网更新中心

1. 打开「官网更新中心」，勾选要更新的省份（可展开只选部分城市）；首次使用可点「已导入省份」或「全国」。
2. 选择模式：**智能**（推荐，新增 + 只更新变化字段）、**仅新增**、**全量核对**（并把本区域未返回的存量网点标记「（疑似撤销）」，不删除，供人工复核）。
3. 设置并发（1–8）、可先开「试运行」看统计；点「开始后台更新」。任务在后台运行，可切换页面，随时可停止。
4. 在「月度自动更新」中设置每月执行日与时间、范围（只更新已导入省份 / 全国）。安卓通过 AlarmManager 后台唤醒，PC 在应用运行期间检查到期并补跑。
5. 数据来源为中国邮政官网网点查询接口；请合理设置并发，更新失败不会影响本地数据。

## 数据同步（同一页面）

- **同步包**：导出（可选压缩图片、可选仅导出自某时间之后的增量）→ 通过任意方式传到另一设备 → 导入页「预览」查看新增/更新/删除数量 → 「应用」。导入前自动备份；包内每个文件校验 SHA-256。
- **局域网直传**（同一 Wi-Fi）：
  1. PC 端「数据同步 → 局域网直传」启动服务，显示地址、6 位配对码与二维码；
  2. 安卓端同一页面点「自动发现」或手动输入电脑 IP，输入配对码；
  3. 点「一键同步」：拉取 PC 较新数据与缺失戳图，并推送手机较新数据，完成后显示报告。

协议细节见 [docs/lan-sync.md](docs/lan-sync.md)，同步包格式见 [docs/sync-format.md](docs/sync-format.md)。防火墙首次提示请允许专用网络；公共 Wi-Fi 若开启 AP 隔离，请改用手动 IP 或同步包。

## 邮戳地图

- 默认零配置：高德免 Key 瓦片（矢量 / 卫星）+ 内置区县中心点离线定位（精度 county / city / province）。
- 可在设置中填写自备的高德 Web 服务 Key 以启用精确地理编码（可选）；PC 端支持拖动标记手动校准。
- 详见 [docs/map.md](docs/map.md)。

## 目录文档

- [docs/design-research.md](docs/design-research.md) — 界面、同步、并发、地图与集邮需求调研
- [docs/v3-changelog.md](docs/v3-changelog.md) — 3.0.0 更新日志
- [docs/feature-parity.md](docs/feature-parity.md) — PC 与安卓功能对照
- [docs/sync-format.md](docs/sync-format.md) — 同步包 v2 格式
- [docs/lan-sync.md](docs/lan-sync.md) — 局域网直传 v2 协议
- [docs/map.md](docs/map.md) — 地图与定位方案
- [docs/release.md](docs/release.md) — 构建、签名与发布流程

## 版本管理

- GitHub：https://github.com/liujitong/StampAlbum
- Gitee：https://gitee.com/liujitong/StampAlbum

## 已知限制

- 安卓端不内置网点数据；首次使用请从 PC 同步或直接使用官网更新中心。
- 离线定位为区县级近似（同区县内为确定性微偏移），不代表真实门牌位置。
- 局域网 HTTP 无 TLS，配对码与签名用于防误连与防篡改，请只在可信 Wi-Fi 使用；服务仅 PC 端监听。
- 图片压缩导出只影响同步包内副本，不改动本机原图。
- 两台设备时钟偏差较大时「最后修改时间优先」可能不符合直觉，建议开启自动对时。
- PC exe 为自签名证书，SmartScreen 可能提示未知发布者；Android Release APK 使用项目本地 keystore 正式签名。