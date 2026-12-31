# 构建、签名与发布（v3.2.8）

## 本机签名材料（严禁提交，均在 .gitignore 中）

- Android keystore：`android/keystore/stampalbum-release.jks`；配置 `android/keystore.properties`
- PC 自签名证书：`pc/signing/stampalbum-codesign.pfx`（及 .key/.crt）；配置 `pc/signing.properties`
- 发布令牌：`secrets/gitee_token.txt`（Gitee 私人令牌，需 projects 接口权限）、`secrets/github_token.txt`（GitHub 令牌，需 repo 写权限）；也可来自环境变量 `GITEE_TOKEN` / `GITHUB_TOKEN` 或本机 git 凭据

请离线备份 keystore 与密码；丢失后无法覆盖安装升级。

## 版本号

- PC：`pc/app/config.py` → `APP_VERSION = "3.2.8"`，`SYNC_FORMAT_VERSION = 2`
- Android：`android/app/build.gradle.kts` → `versionCode = 13`，`versionName = "3.2.8"`
- 自动更新模块当前版本：PC 读取 `APP_VERSION`；安卓读取 PackageManager `versionName`（回退常量 `3.2.8`）

## 构建

Android Release（自动读取 `android/keystore.properties` 签名）：

    New-Item -ItemType Junction -Path C:\stamp_ascii -Target E:\集邮管理系统\StampAlbum
    cd C:\stamp_ascii\android
    $env:JAVA_HOME = "D:\Java\jdk-21.0.11"
    $env:ANDROID_HOME = "D:\Android\SDK"; $env:ANDROID_SDK_ROOT = "D:\Android\SDK"
    gradle clean testDebugUnitTest assembleDebug assembleRelease --offline
    # app/build/outputs/apk/release/app-release.apk → StampAlbum-3.2.8-Android.apk
    # app/build/outputs/apk/debug/app-debug.apk     → StampAlbum-3.2.8-Android-debug.apk

PC（D:\Python\Python314，已安装 PySide6 / QFluentWidgets / PyInstaller）：

    cd E:\集邮管理系统\StampAlbum
    D:\Python\Python314\python.exe pc\build.py
    # dist/邮戳集邮册.exe → StampAlbum-3.2.8-PC.exe（已内置仅含省/市名称的 china_regions.json）

打包后在 `dist/` 生成校验文件：

    Get-FileHash dist\StampAlbum-3.2.8-PC.exe -Algorithm SHA256
    Get-FileHash dist\StampAlbum-3.2.8-Android.apk -Algorithm SHA256
    Get-FileHash dist\StampAlbum-3.2.8-Android-debug.apk -Algorithm SHA256
    # 写入 dist\SHA256SUMS.txt，格式："<hash>  <filename>"，每行一条

PC 签名（可选，自签名）：先用 ASCII 文件名复制/重命名，避免 signtool 命令行中文路径参数被错误转码：

    Copy-Item dist\邮戳集邮册.exe dist\StampAlbum-3.2.8-PC.exe
    signtool sign /fd SHA256 /f pc/signing/<cert>.pfx /p <password> ^
      /tr http://timestamp.digicert.com /td SHA256 dist\StampAlbum-3.2.8-PC.exe
    # 自签名根证书不受系统信任，Get-AuthenticodeSignature 显示 UnknownError / 不受信任属正常；
    # 签名后再重新生成 dist\SHA256SUMS.txt，确保校验的是签名后的最终文件。

## 测试

PC（必须禁用 pytest 第三方插件自动加载）：

    cd E:\集邮管理系统\StampAlbum
    $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
    $env:QT_QPA_PLATFORM = "offscreen"
    D:\Python\Python314\python.exe -m pytest tests -q        # 82 passed（v3.2.8）

Android：

    gradle testDebugUnitTest assembleDebug assembleRelease --offline
    # 29 项 JVM 单测通过（AchievementEngineTest 3 + V32UnitTest 8 + V325UnitTest 3 + StampCaptionTest 5 + ScenesEntriesTest 6 + V328UnitTest 4）
    # 若 Gradle 增量编译报 OfficeDetailScreen 的 Image(...) 候选错误，先 gradle --stop，
    # 删除 android/.gradle、android/.kotlin、android/app/build 后重新构建（Gradle 9.5 增量缓存问题，非源码错误）。

真实工作库迁移验证：将工作库复制到测试路径后调用 `app.db.migrate()`，对比迁移前后表行数、字段哈希、图片 blob 总字节；确认新列存在、7 天标记回填、旧列与原值不变、二次迁移幂等。

## 发布

- 版本：3.2.8，标签 `v3.2.8`。
- Release 资产：`StampAlbum-3.2.8-PC.exe`、`StampAlbum-3.2.8-Android.apk`、`StampAlbum-3.2.8-Android-debug.apk`、`SHA256SUMS.txt`。
- 远程仓库：`origin` 为 GitHub（SSH），`gitee` 为 https://gitee.com/liujitong/StampAlbum.git（HTTPS）。
- 发布脚本：

      pwsh scripts\publish_release.ps1 -Tag v3.2.8 -Title "邮戳集邮册 v3.2.8" -NotesFile docs\release-notes-v3.2.8.md
      # 可选 -SkipGitee / -SkipGitHub；令牌缺失时打印明确跳过原因，不影响另一平台
      # GitHub 令牌也可由本机 git 凭据自动读取

- 发布后验证：调用 `app_updater.check_for_update("3.2.7","auto","pc")` 应返回 `available=True, latest="3.2.8"`，且 `pick_asset` 选中对应平台资产。
- Gitee 仓库附件总配额为 1GB：发布脚本会自动清理较早的 Gitee 发行版（保留当前版本与最近 2 个历史版本），并校验上传响应；若配额仍不足会直接报错，不再假报成功。本次已清理 v2.0.0～v3.2.6 共 9 个旧发行版。
- 详细测试记录见 `docs/v3.2.8-test-report.md`。部署到工作目录时使用新文件名 `集邮管理系统-v3.2.8.exe`，确认 `Post.db`、`settings.json`、`backups/` 留在同目录后删除旧版 exe。
- 数据库、备份、同步包、keystore、pfx、令牌不得上传。