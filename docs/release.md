# 正式签发与发布

## 本机签名材料（严禁提交）

- Android keystore：android/keystore/stampalbum-release.jks
- Android 配置：android/keystore.properties
- PC 自签名证书：pc/signing/stampalbum-codesign.pfx（及 .key/.crt）
- PC 配置：pc/signing.properties
- Gitee 令牌：secrets/gitee_token.txt

以上路径均已写入 .gitignore。请离线备份 keystore 与密码；丢失后无法覆盖安装升级。

## 签名主体

- Android：CN=刘纪彤, O=StampAlbum, C=CN；alias stampalbum；RSA 4096；有效期 25 年。
- PC：CN=刘纪彤, O=StampAlbum, C=CN；OpenSSL 自签名；有效期 5 年；SHA-256 时间戳。

PC 证书是自签名，证书链不会被 Windows 公共信任，SmartScreen 可能提示未知发布者；如需公共信任请购买代码签名证书后替换 pc/signing.properties。

## 构建

Android Release（已配置 signingConfigs，读取 android/keystore.properties）：

    cd android
    gradle assembleRelease
    # app/build/outputs/apk/release/app-release.apk

PC：

    python pc/build.py
    # dist/邮戳集邮册.exe

PC 签名：

    signtool sign /fd SHA256 /f pc/signing/<cert>.pfx /p <password> ^
      /tr http://timestamp.digicert.com /td SHA256 dist/<asset>.exe

## 发布

- 版本：2.0.0，标签 v2.0.0。
- GitHub Release 资产：StampAlbum-2.0.0-PC.exe、StampAlbum-2.0.0-Android.apk、SHA256SUMS.txt。
- Gitee Release 资产同上；Gitee 单附件大小有限制，如 exe 超限则至少上传 APK 与校验文件。
- 数据库、备份、同步包、keystore、pfx、令牌不得上传。
