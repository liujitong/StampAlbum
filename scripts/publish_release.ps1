param(
    [string]$Owner = "liujitong",
    [string]$Repo = "StampAlbum",
    [string]$Tag = "v3.1.0",
    [string]$Title = "邮戳集邮册 v3.1.0",
    [string]$NotesFile = "",
    [string]$TokenFile = ""
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (-not $TokenFile) { $TokenFile = Join-Path $root "secrets\gitee_token.txt" }
if (-not $NotesFile) { $NotesFile = Join-Path $root "docs\release-notes-v3.1.0.md" }
if (-not (Test-Path -LiteralPath $TokenFile)) { throw "缺少 Gitee 令牌文件：$TokenFile（写入 Gitee 私人令牌后重试）" }
$token = (Get-Content -LiteralPath $TokenFile -Raw -Encoding UTF8).Trim()
if (-not $token) { throw "Gitee 令牌文件为空：$TokenFile" }
$dist = Join-Path $root "dist"
$assets = @(
    "StampAlbum-3.1.0-PC.exe",
    "StampAlbum-3.1.0-Android.apk",
    "StampAlbum-3.1.0-Android-debug.apk",
    "SHA256SUMS.txt"
)
foreach ($asset in $assets) {
    if (-not (Test-Path -LiteralPath (Join-Path $dist $asset))) { throw "缺少发布产物：dist\$asset" }
}
$body = if (Test-Path -LiteralPath $NotesFile) { Get-Content -LiteralPath $NotesFile -Raw -Encoding UTF8 } else { "邮戳集邮册 $Tag" }
$apiBase = "https://gitee.com/api/v5/repos/$Owner/$Repo"
$headers = @{ Accept = "application/json" }

$release = $null
try {
    $release = Invoke-RestMethod -Uri "$apiBase/releases/tags/$Tag" -Headers $headers -TimeoutSec 30
} catch { $release = $null }
if (-not $release) {
    $payload = @{
        access_token = $token
        tag_name = $Tag
        name = $Title
        body = $body
        prerelease = $false
        target_commitish = "main"
    } | ConvertTo-Json -Depth 4
    $release = Invoke-RestMethod -Method Post -Uri "$apiBase/releases" -Headers $headers -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 60
    Write-Output "已创建 Release：$($release.tag_name) (id=$($release.id))"
} else {
    Write-Output "Release 已存在：$($release.tag_name) (id=$($release.id))，继续补传缺失附件"
}
$existing = @{}
if ($release.assets) { foreach ($a in $release.assets) { $existing[$a.name] = $true } }
$releaseId = $release.id
foreach ($asset in $assets) {
    if ($existing.ContainsKey($asset)) { Write-Output "跳过已存在附件：$asset"; continue }
    $path = Join-Path $dist $asset
    Write-Output "上传 $asset ..."
    $form = @{
        access_token = $token
        file = Get-Item -LiteralPath $path
    }
    Invoke-RestMethod -Method Post -Uri "$apiBase/releases/$releaseId/attach_files" -Headers $headers -Form $form -TimeoutSec 600 | Out-Null
    Write-Output "  完成：$asset"
}
Write-Output "全部发布资产已上传到 Gitee Release $Tag"