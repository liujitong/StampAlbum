# 构建、签名与发布（v3.1.0）

## 本机签名材料（严禁提交，均在 .gitignore 中）

- Android keystore：`android/keystore/stampalbum-release.jks`；配置 `android/keystore.properties`
- PC 自签名证书：`pc/signing/stampalbum-codesign.pfx`（及 .key/.crt）；配置 `pc/signing.properties`
- Gitee 令牌：`secrets/gitee_token.txt`

请离线备份 keystore 与密码；丢失后无法覆盖安装升级。

## 版本号

- PC：`pc/app/config.py` → `APP_VERSION = "3.1.0"`，`SYNC_FORMAT_VERSION = 2`
- Android：`android/app/build.gradle.kts` → `versionCode = 4`，`versionName = "3.1.0"`

## 构建

Android Release（自动读取 `android/keystore.properties` 签名）：

    New-Item -ItemType Junction -Path C:\stamp_ascii -Target E:\集邮管理系统\StampAlbum   # 可选：英文路径便于跑单测
    cd C:\stamp_ascii\android
    gradle testDebugUnitTest assembleDebug assembleRelease --offline
    # app/build/outputs/apk/release/app-release.apk
    # app/build/outputs/apk/debug/app-debug.apk

PC（D:\Python\Python314，已安装 PySide6 / QFluentWidgets / PyInstaller）：

    cd E:\集邮管理系统\StampAlbum
    D:\Python\Python314\python.exe pc\build.py
    # dist/邮戳集邮册.exe（已内置 china_regions.json）

PC 签名（可选，自签名）：

    signtool sign /fd SHA256 /f pc/signing/<cert>.pfx /p <password> ^
      /tr http://timestamp.digicert.com /td SHA256 dist/<asset>.exe

## 测试

PC（必须禁用 pytest 第三方插件自动加载）：

    cd E:\集邮管理系统\StampAlbum
    $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
    D:\Python\Python314\python.exe -m pytest tests -q

Android：

    gradle testDebugUnitTest    # 11 项 JVM 单测（GeoMath 8 + AchievementEngine 3）

## 发布

- 版本：3.1.0，标签 `v3.1.0`。
- Release 资产：`StampAlbum-3.1.0-PC.exe`、`StampAlbum-3.1.0-Android.apk`、`StampAlbum-3.1.0-Android-debug.apk`、`SHA256SUMS.txt`。
- 远程仓库：`origin` 为 GitHub（SSH），`gitee` 为 https://gitee.com/liujitong/StampAlbum.git（HTTPS）。
- 数据库、备份、同步包、keystore、pfx、令牌不得上传。