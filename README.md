# 邮戳集邮册（StampAlbum）

集邮网点与跑戳记录管理系统的第二版。保留旧版全部功能，PC 端改为 PySide6 + QFluentWidgets 的 Fluent Design 界面，安卓端使用 Kotlin + Jetpack Compose Material 3，双端通过 zip 快照对齐数据。

- PC：Windows，PySide6 6.11 + QFluentWidgets 1.11（Fluent Design，浅色/深色）
- 安卓：Android 8.0+（minSdk 26），Jetpack Compose + Material 3
- 数据库：SQLite，沿用旧版三张表 PostOfficeInformation / Postmark / Image
- 同步：zip 快照，UID + 最后修改时间合并，软删除，导入前预览与自动备份

## 目录

    StampAlbum/
    ├─ pc/                 PC 端（PySide6 + Fluent）
    │  ├─ main.py
    │  ├─ app/             配置、数据库迁移、数据访问、官网接口、同步、界面
    │  ├─ resources/       应用图标
    │  └─ build.py         PyInstaller 打包
    ├─ android/            安卓端（Kotlin + Compose Material 3）
    ├─ data/               本地数据库（私有数据，已被 .gitignore 排除）
    ├─ backups/            导入前自动备份（私有数据，已被排除）
    ├─ docs/               同步格式与功能对照
    └─ .github/workflows/  PC / 安卓自动构建

## 私有数据声明

data/、backups/、*.db、*.zip 只用于本机测试，不会提交或上传。仓库中不包含任何网点、跑戳或戳图数据；安卓端首次运行是空库，需要通过同步包从 PC 导入。

## 快速开始（PC）

    cd pc
    python -m pip install -r requirements.txt
    python main.py

首次启动会在 data/Post.db 创建空库；旧版 E:\集邮管理系统\Post.db 原文件与本目录 data/Post.db 工作副本相互独立。可在“设置”中切换数据库文件，切换后重启生效。

已有旧库升级：直接选择旧版 Post.db，程序会原地追加 UID、UpdatedAt、DeletedAt 列，并建立索引；旧版程序仍可打开升级后的库（会忽略新增列）。

打包 exe：

    python pc/build.py
    # 输出 dist/邮戳集邮册.exe
    # 将 data/Post.db 放到 exe 同目录的 data 文件夹

## 快速开始（安卓）

环境：JDK 21、Android SDK Platform 37、Build-Tools 36、Gradle 9.5。项目使用 AGP 9.3.2 的内置 Kotlin 支持。

    cd android
    gradle assembleDebug        # 或使用 Android Studio 打开 android/ 目录
    # APK: app/build/outputs/apk/debug/app-debug.apk

本机项目路径含中文时，AGP 需要 android.overridePathCheck=true（已写入 gradle.properties）。CI 使用 ASCII 路径不受影响。

首次使用：PC 端“数据同步 → 导出”，勾选“压缩图片”可把 400MB+ 的原图压到约 25MB；把 zip 传到手机，安卓端“同步 → 选择同步包 → 预览 → 应用导入”。反方向同理。

## 双端数据对齐

1. 导出包含 manifest.json、网点/跑戳/图片 JSONL 和图片文件。
2. 导入先做只读预览，显示新增/更新/删除数量；确认后事务写入，失败回滚。
3. 按 UID 匹配；同一记录以 UpdatedAt（UTC，毫秒）较新的一方为准。两台设备同时修改同一记录时后保存者胜出。
4. 删除是软删除（DeletedAt），会随同步包传播；重复导入不会重复插入图片。
5. 导入前默认备份到 backups/（PC）或应用私有 files/backups/（安卓）。

格式细节见 docs/sync-format.md。

## 局域网互传（同一 Wi-Fi）

电脑和手机在同一 Wi-Fi 时，可不出文件直接对比文字字段：

1. 电脑打开左侧导航“局域网互传”，点击“启动互传服务”，记下地址和 6 位配对码。
2. 手机打开“数据同步 → 局域网互传”，自动发现电脑或手动输入电脑 IP，输入配对码。
3. 手机会列出所有差异：网点字段（省/市/县/名称/邮编/金融/地址/电话/营业时间/名称后缀）与已有跑戳记录（日戳/景戳/备注/详情）。
4. 每个字段可选“不传 / 电脑→手机 / 手机→电脑”；也可用“全部电脑→手机”“全部手机→电脑”批量选择。
5. 点击“应用互传”：先提交手机→电脑的字段，再写入电脑→手机的字段；两端更新时间都会刷新，后续同步包按最后修改时间处理。

仅电脑有的网点可选“复制到手机”，仅手机有的网点可选“上传到电脑”。
限制：只同步文字字段，戳图请用同步包；局域网 HTTP 没有 TLS，配对码只用于防止误连，请只在可信 Wi-Fi 使用。
防火墙首次拦截时请允许“专用网络”访问；自动发现失败时手动填写电脑 IP（端口 8765）。

## 功能对照与旧版修正

完整清单见 docs/feature-parity.md。要点：

- 网点检索、省/市/县三级联动、分页、状态底色、详情编辑、新增/删除
- 从官网批量导入（县已存在则跳过）、单条下载并字段级对比更新、未查到可标记疑似撤销
- 日戳/景戳状态、备注、景戳详情
- 戳图上传/删除/查看、戳卡画廊分页与全屏
- 跑戳统计（日戳/景戳/未集）、完成度统计（省市县筛选、卡片、彩色明细）
- 数据同步、导入预览、自动备份、浅色/深色主题
- 同一 Wi-Fi 下的局域网互传：逐字段选择“电脑→手机”或“手机→电脑”，不需要先导出文件

对旧实现的修正（不改变功能语义）：

- 启用外键约束：旧版删除网点时实际不会级联，库中留下 26 条孤儿跑戳与 1 张 2MB 孤儿图片；新版删除改为软删除并级联标记，统计排除孤儿。
- 跨设备主键冲突：保留自增 ID，新增全局 UID，解决两台设备合并时 ID 冲突。
- 集邮状态列：旧版 hideColumn(11) 把状态列隐藏了；新版正常显示，可切换“精简列/全部列”。
- 保存后保持选中：旧版保存后 refresh_table() 清空 current_post_id，随后定位无效；新版按 ID 重新定位。
- 网络请求移入后台线程：旧版官网查询期间界面卡死且先弹阻塞提示；新版使用 QThread / 协程，带进度与日志。
- 下拉框数据：迁移到 QFluentWidgets 时 addItem(text, value) 的第二个参数是图标，会导致 currentData() 为空；新版使用 userData=value。
- 统计一致性：完成度与跑戳统计只统计未删除网点及其有效记录。
- 图片校验：迁移时为图片补 SHA256，同步包按 UID + SHA 校验，重复导入不重复插入。

## 下载

- GitHub Release：https://github.com/liujitong/StampAlbum/releases/tag/v2.0.1
- Gitee Release：https://gitee.com/liujitong/StampAlbum/releases/tag/v2.0.1

资产：StampAlbum-2.0.1-PC.exe（64MB，自签名）、StampAlbum-2.0.1-Android.apk（12MB，正式签名）、SHA256SUMS.txt。

2.0.1 修复：安卓画廊读取超过 2MB 的原图时触发 SQLiteBlobTooBigException 闪退；改为分块读取大图并按可见顺序渐进加载缩略图。PC 局域网互传新增网卡选择，多网卡时默认选择 WLAN，可手动切换。

## 版本管理

- GitHub：https://github.com/liujitong/StampAlbum
- Gitee：https://gitee.com/liujitong/StampAlbum

仓库只包含源码、图标与文档；数据库、备份、同步包、构建产物均被 .gitignore 排除。

## 已知限制

- 安卓端不内置数据，必须先从 PC 导入同步包。
- 图片压缩导出只影响同步包内的副本，不改动本机原图；重新导入后该副本会成为对应记录的新版本。
- 两台设备时钟偏差较大时，“最后修改时间优先”可能不符合直觉，建议开启系统自动对时。
- Android Release APK 使用项目本地 keystore 签名；PC exe 使用自签名 Authenticode 证书签名。自签名证书不会获得 Windows 公共信任，SmartScreen 仍可能提示“未知发布者”。
- 局域网互传需要同一网段且允许 8765/TCP 与 8766/UDP；部分企业 Wi-Fi 会隔离客户端。