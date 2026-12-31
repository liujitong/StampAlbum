param(
    [string]$Owner = "liujitong",
    [string]$Repo = "StampAlbum",
    [string]$Tag = "v3.2.8",
    [string]$Title = "邮戳集邮册 v3.2.8",
    [string]$NotesFile = "",
    [string]$GiteeTokenFile = "",
    [string]$GithubTokenFile = "",
    [string]$GiteeToken = "",
    [string]$GithubToken = "",
    [switch]$SkipGitee,
    [switch]$SkipGithub
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (-not $NotesFile) { $NotesFile = Join-Path $root "docs\release-notes-v3.2.8.md" }
if (-not $GiteeTokenFile) { $GiteeTokenFile = Join-Path $root "secrets\gitee_token.txt" }
if (-not $GithubTokenFile) { $GithubTokenFile = Join-Path $root "secrets\github_token.txt" }
$dist = Join-Path $root "dist"
$assets = @(
    "StampAlbum-3.2.8-PC.exe",
    "StampAlbum-3.2.8-Android.apk",
    "StampAlbum-3.2.8-Android-debug.apk",
    "SHA256SUMS.txt"
)
foreach ($asset in $assets) {
    if (-not (Test-Path -LiteralPath (Join-Path $dist $asset))) { throw "缺少发布产物：dist\$asset" }
}
$body = if (Test-Path -LiteralPath $NotesFile) { Get-Content -LiteralPath $NotesFile -Raw -Encoding UTF8 } else { "邮戳集邮册 $Tag" }

function Read-Token([string]$FilePath, [string]$EnvName, [string]$HostName, [int]$MinLength = 20) {
    if (Test-Path -LiteralPath $FilePath) {
        $value = (Get-Content -LiteralPath $FilePath -Raw -Encoding UTF8).Trim()
        if ($value) { return $value }
    }
    foreach ($name in @($EnvName, ($EnvName.Replace("_TOKEN", "_ACCESS_TOKEN")))) {
        $value = [Environment]::GetEnvironmentVariable($name)
        if ($value -and $value.Trim().Length -ge $MinLength) { return $value.Trim() }
    }
    # 尝试从本机 git 凭据读取（仅接受长度足够的令牌；短密码不作为 API 令牌）
    try {
        $old = $env:GIT_TERMINAL_PROMPT
        $env:GIT_TERMINAL_PROMPT = "0"
        $lines = "protocol=https`nhost=$HostName`n`n" | git credential fill 2>$null
        $env:GIT_TERMINAL_PROMPT = $old
        foreach ($line in @($lines)) {
            if ($line -is [string] -and $line.StartsWith("password=")) {
                $value = $line.Substring(9).Trim()
                if ($value.Length -ge $MinLength) { return $value }
            }
        }
    } catch { }
    return ""
}

if (-not $GiteeToken) { $GiteeToken = Read-Token $GiteeTokenFile "GITEE_TOKEN" "gitee.com" 20 }
if (-not $GithubToken) { $GithubToken = Read-Token $GithubTokenFile "GITHUB_TOKEN" "github.com" 20 }

$summary = @()

# ---------------- GitHub Release ----------------
if (-not $SkipGithub) {
    if (-not $GithubToken) {
        Write-Output "跳过 GitHub：未找到有效令牌（secrets\github_token.txt、GITHUB_TOKEN 或本机 git 凭据）"
        $summary += "GitHub: 跳过（无令牌）"
    } else {
        $ghHeaders = @{
            Authorization = "Bearer $GithubToken"
            Accept = "application/vnd.github+json"
            "X-GitHub-Api-Version" = "2022-11-28"
            "User-Agent" = "StampAlbum-Release-Script"
        }
        $ghApi = "https://api.github.com/repos/$Owner/$Repo"
        $release = $null
        try { $release = Invoke-RestMethod -Uri "$ghApi/releases/tags/$Tag" -Headers $ghHeaders -TimeoutSec 30 } catch { $release = $null }
        if (-not $release) {
            $payload = @{ tag_name = $Tag; name = $Title; body = $body; draft = $false; prerelease = $false; target_commitish = "main" } | ConvertTo-Json -Depth 4
            $release = Invoke-RestMethod -Method Post -Uri "$ghApi/releases" -Headers $ghHeaders -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 60
            Write-Output "GitHub 已创建 Release：$($release.tag_name) (id=$($release.id))"
        } else {
            Write-Output "GitHub Release 已存在：$($release.tag_name) (id=$($release.id))，补传缺失附件"
        }
        $existing = @{}
        if ($release.assets) { foreach ($a in $release.assets) { $existing[$a.name] = $true } }
        $uploaded = 0
        foreach ($asset in $assets) {
            if ($existing.ContainsKey($asset)) { Write-Output "GitHub 跳过已存在附件：$asset"; continue }
            $path = Join-Path $dist $asset
            $encoded = [uri]::EscapeDataString($asset)
            $uploadUrl = "https://uploads.github.com/repos/$Owner/$Repo/releases/$($release.id)/assets?name=$encoded"
            Write-Output "GitHub 上传 $asset ..."
            & curl.exe -sS -L -X POST -H "Authorization: Bearer $GithubToken" -H "Accept: application/vnd.github+json" -H "X-GitHub-Api-Version: 2022-11-28" -H "Content-Type: application/octet-stream" --data-binary "@$path" $uploadUrl | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "GitHub 上传失败：$asset (curl exit $LASTEXITCODE)" }
            Write-Output "  完成：$asset"
            $uploaded++
        }
        $summary += "GitHub: Release $Tag 就绪，新增附件 $uploaded 个"
    }
}

# ---------------- Gitee Release ----------------
if (-not $SkipGitee) {
    if (-not $GiteeToken) {
        Write-Output "跳过 Gitee：未找到有效私人令牌（把令牌写入 secrets\gitee_token.txt、设置 GITEE_TOKEN，或传 -GiteeToken；注意 Gitee 登录密码不能当作 API 令牌）"
        $summary += "Gitee: 跳过（无私人令牌）"
    } else {
        $headers = @{ Accept = "application/json" }
        $apiBase = "https://gitee.com/api/v5/repos/$Owner/$Repo"
        $release = $null
        try { $release = Invoke-RestMethod -Uri "$apiBase/releases/tags/$Tag`?access_token=$GiteeToken" -Headers $headers -TimeoutSec 30 } catch { $release = $null }
        if (-not $release) {
            $payload = @{
                access_token = $GiteeToken
                tag_name = $Tag
                name = $Title
                body = $body
                prerelease = $false
                target_commitish = "main"
            } | ConvertTo-Json -Depth 4
            $release = Invoke-RestMethod -Method Post -Uri "$apiBase/releases" -Headers $headers -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 60
            Write-Output "Gitee 已创建 Release：$($release.tag_name) (id=$($release.id))"
        } else {
            Write-Output "Gitee Release 已存在：$($release.tag_name) (id=$($release.id))，补传缺失附件"
        }
        # 清理更早的 Gitee 发行版，只保留当前版本与最近 2 个历史版本，避免触发仓库 1GB 附件配额
        try {
            $allReleases = @(Invoke-RestMethod -Uri "$apiBase/releases?access_token=$GiteeToken&per_page=100" -Headers $headers -TimeoutSec 30)
            $others = @($allReleases | Where-Object { $_.tag_name -ne $Tag } | Sort-Object -Property created_at -Descending)
            foreach ($old in @($others | Select-Object -Skip 2)) {
                Invoke-RestMethod -Method Delete -Uri "$apiBase/releases/$($old.id)?access_token=$GiteeToken" -Headers $headers -TimeoutSec 30 | Out-Null
                Write-Output "Gitee 清理旧发行版：$($old.tag_name)（释放附件配额）"
            }
        } catch {
            Write-Output "Gitee 清理旧发行版失败（忽略）：$($_.Exception.Message)"
        }
        $existing = @{}
        if ($release.assets) { foreach ($a in $release.assets) { $existing[$a.name] = $true } }
        $uploaded = 0
        foreach ($asset in $assets) {
            if ($existing.ContainsKey($asset)) { Write-Output "Gitee 跳过已存在附件：$asset"; continue }
            $path = Join-Path $dist $asset
            Write-Output "Gitee 上传 $asset ..."
            $uploadUrl = "$apiBase/releases/$($release.id)/attach_files"
            $uploadRaw = (& curl.exe -sS -L -X POST -H "Accept: application/json" -F "access_token=$GiteeToken" -F "file=@$path" $uploadUrl 2>&1) -join "`n"
            if ($LASTEXITCODE -ne 0) { throw "Gitee 上传失败：$asset (curl exit $LASTEXITCODE)" }
            $uploadResp = $null
            try { $uploadResp = $uploadRaw | ConvertFrom-Json } catch { }
            if (-not $uploadResp -or $uploadResp.message -or $uploadResp.name -ne $asset) {
                $reason = if ($uploadResp -and $uploadResp.message) { $uploadResp.message } else { $uploadRaw }
                throw "Gitee 上传失败：$asset -> $reason"
            }
            Write-Output "  完成：$asset"
            $uploaded++
        }
        $summary += "Gitee: Release $Tag 就绪，新增附件 $uploaded 个"
    }
}

Write-Output "---- 发布汇总 ----"
$summary | ForEach-Object { Write-Output $_ }