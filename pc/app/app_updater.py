"""应用自身更新：从 Gitee / GitHub Releases 发现新版本、下载、校验并安装。

设计原则：
- 双源并行探测，任一可用即可；按语义版本选出最高且包含对应平台安装包的正式版；
- 下载仅允许 HTTPS，落盘到程序目录 cache/updates/，先写 .part 再原子改名；
- 若 Release 提供 SHA256SUMS.txt，强制校验，不匹配立即删除；
- Windows 单文件版通过独立 PowerShell 脚本等待当前进程退出后替换 exe 并重启。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote, unquote, urlparse

import requests

from .config import APP_VERSION

GITEE_RELEASES = "https://gitee.com/api/v5/repos/liujitong/StampAlbum/releases?per_page=30"
GITEE_WEB_RELEASES = "https://gitee.com/liujitong/StampAlbum/releases"
GITHUB_RELEASES = "https://api.github.com/repos/liujitong/StampAlbum/releases?per_page=30"
USER_AGENT = f"StampAlbum/{APP_VERSION} AppUpdater"
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
MAX_ASSET_BYTES = 300 * 1024 * 1024
_VERSION_RE = re.compile(r"(\d+(?:\.\d+){1,3})")


def parse_version(text: str | None) -> tuple[int, ...]:
    match = _VERSION_RE.search(str(text or ""))
    if not match:
        return (0, 0, 0)
    parts = [int(x) for x in match.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:4])


def is_newer(candidate: str | None, current: str = APP_VERSION) -> bool:
    return parse_version(candidate) > parse_version(current)


def _safe_https(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme == "https" and bool(parsed.netloc)
    except Exception:
        return False


def normalize_release(raw: dict, source: str) -> dict:
    assets = []
    for item in raw.get("assets") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        url = str(item.get("browser_download_url") or "").strip()
        api_url = str(item.get("url") or "").strip()
        # GitHub 的 API 资产地址（api.github.com/.../releases/assets/<id> + Accept: octet-stream）
        # 在 github.com 下载域名不可达或受限的网络里仍可用，优先使用它而不是网页下载地址。
        if (source == "github" and api_url.startswith("https://api.github.com/")
                and "/releases/assets/" in api_url):
            url = api_url
        if name and _safe_https(url):
            assets.append({"name": name, "url": url, "size": int(item.get("size") or 0)})
    return {
        "source": source,
        "tag": str(raw.get("tag_name") or "").strip(),
        "version": str(raw.get("tag_name") or raw.get("name") or "").strip(),
        "name": str(raw.get("name") or raw.get("tag_name") or "").strip(),
        "notes": str(raw.get("body") or "").strip(),
        "published_at": str(raw.get("created_at") or raw.get("published_at") or "").strip(),
        "html_url": str(raw.get("html_url") or "").strip(),
        "prerelease": bool(raw.get("prerelease")),
        "draft": bool(raw.get("draft")),
        "assets": assets,
    }


def _parse_gitee_release_html(text: str, tag: str) -> Optional[dict]:
    """从 Gitee 发行版网页内嵌的 release JSON 中提取版本与附件（API 限流时的回退）。"""
    marker = '"release":'
    idx = (text or "").find(marker)
    if idx < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(text, idx + len(marker))
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    rel = obj.get("release") or {}
    tag_obj = obj.get("tag") or {}
    tag_name = str(tag_obj.get("name") or tag or "").strip()
    assets = []
    for item in rel.get("attach_files") or []:
        if not isinstance(item, dict) or item.get("censor_failed"):
            continue
        name = str(item.get("name") or "").strip()
        url = str(item.get("cli_download_url") or "").strip()
        if url.startswith("/"):
            url = "https://gitee.com" + url
        if name and _safe_https(url):
            assets.append({"name": name, "url": url, "size": int(item.get("size") or 0)})
    if not tag_name:
        return None
    return {
        "source": "gitee",
        "tag": tag_name,
        "version": tag_name,
        "name": str(rel.get("title") or tag_name).strip(),
        "notes": str(rel.get("description") or "").strip(),
        "published_at": str(rel.get("created_at") or "").strip(),
        "html_url": f"{GITEE_WEB_RELEASES}/tag/{quote(tag_name, safe='')}",
        "prerelease": bool(rel.get("is_prerelease")),
        "draft": False,
        "assets": assets,
    }


def _fetch_gitee_html(timeout: float) -> list[dict]:
    """API 返回 403/限流时的回退：抓取 Gitee 发行版公开页面。"""
    headers = {"User-Agent": BROWSER_UA}
    page_timeout = max(5.0, min(float(timeout), 12.0))
    resp = requests.get(GITEE_WEB_RELEASES, headers=headers, timeout=page_timeout)
    resp.raise_for_status()
    tags: list[str] = []
    for match in re.finditer(r"/releases/tag/([^\"'#?<>\s]+)", resp.text):
        tag = unquote(match.group(1)).strip("/")
        if tag and tag not in tags:
            tags.append(tag)
    out: list[dict] = []
    for tag in tags[:5]:
        try:
            detail = requests.get(f"{GITEE_WEB_RELEASES}/tag/{quote(tag, safe='')}",
                                  headers=headers, timeout=page_timeout)
            if not detail.ok:
                continue
            parsed = _parse_gitee_release_html(detail.text, tag)
            if parsed:
                out.append(parsed)
        except Exception:  # noqa: BLE001
            continue
    if not out:
        raise RuntimeError("Gitee 页面未解析到发行版")
    return out


def _fetch_json(url: str, source: str, timeout: float) -> list[dict]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, list):
            return []
        return [normalize_release(item, source) for item in payload if isinstance(item, dict)]
    except Exception:
        if source == "gitee":
            return _fetch_gitee_html(timeout)
        raise


def fetch_releases(source: str = "auto", timeout: float = 8.0) -> tuple[list[dict], list[str]]:
    """从选定源拉取 Releases；返回 (releases, errors)。"""
    sources: list[tuple[str, str]] = []
    if source in ("auto", "gitee", "gitee+mirror"):
        sources.append(("gitee", GITEE_RELEASES))
    if source in ("auto", "github", "gitee+mirror"):
        sources.append(("github", GITHUB_RELEASES))
    releases: list[dict] = []
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=max(1, len(sources))) as pool:
        futures = {pool.submit(_fetch_json, url, name, timeout): name for name, url in sources}
        for future in as_completed(futures):
            name = futures[future]
            try:
                releases.extend(future.result())
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{name}: {exc}")
    return releases, errors


def pick_asset(release: dict, platform: str = "pc") -> Optional[dict]:
    assets = release.get("assets") or []
    if platform == "pc":
        candidates = [a for a in assets if a["name"].lower().endswith(".exe")
                      and "debug" not in a["name"].lower() and "setup" not in a["name"].lower()]
    elif platform == "android":
        candidates = [a for a in assets if a["name"].lower().endswith(".apk")
                      and "debug" not in a["name"].lower()]
    else:
        candidates = []
    if not candidates:
        return None
    version = parse_version(release.get("version"))

    def score(asset: dict) -> tuple[int, int, int]:
        name = asset["name"].lower()
        version_hit = 1 if (f"{version[0]}.{version[1]}.{version[2]}" in name or release.get("tag", "").lower() in name) else 0
        preferred = 1 if (("pc" in name) if platform == "pc" else ("android" in name)) else 0
        return (preferred, version_hit, -len(name))

    return max(candidates, key=score)


def pick_checksum_asset(release: dict) -> Optional[dict]:
    for asset in release.get("assets") or []:
        if asset["name"].lower() in ("sha256sums.txt", "sha256sum.txt", "sha256.txt"):
            return asset
    return None


def check_for_update(current: str = APP_VERSION, source: str = "auto",
                     platform: str = "pc", timeout: float = 8.0) -> dict:
    """检查可用更新。只返回带当前平台安装包的正式版本。"""
    releases, errors = fetch_releases(source, timeout=timeout)
    candidates = []
    for release in releases:
        if release.get("draft") or release.get("prerelease"):
            continue
        if not release.get("tag") or not is_newer(release.get("version"), current):
            continue
        asset = pick_asset(release, platform)
        if asset is None:
            continue
        candidates.append((parse_version(release.get("version")), release, asset))
    result = {
        "ok": bool(releases) or not errors,
        "current": current,
        "available": False,
        "latest": None,
        "asset": None,
        "checksum_asset": None,
        "errors": errors,
        "sources_tried": len(releases),
    }
    if not candidates:
        if not releases and errors:
            result["ok"] = False
            result["error"] = "；".join(errors)[:300]
        return result
    candidates.sort(key=lambda item: (item[0], {"gitee": 2, "github": 1}.get(item[1].get("source"), 0)), reverse=True)
    _, release, asset = candidates[0]
    result.update({
        "available": True,
        "latest": release,
        "asset": asset,
        "checksum_asset": pick_checksum_asset(release),
    })
    return result


def parse_checksum_text(text: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for line in (text or "").splitlines():
        match = re.match(r"^\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if match:
            mapping[Path(match.group(2)).name] = match.group(1).lower()
    return mapping


def _asset_headers(url: str) -> dict[str, str]:
    headers = {"User-Agent": USER_AGENT}
    if url.startswith("https://api.github.com/") and "/releases/assets/" in url:
        headers["Accept"] = "application/octet-stream"
    return headers


def fetch_checksum_map(checksum_asset: Optional[dict], timeout: float = 15.0) -> dict[str, str]:
    if not checksum_asset:
        return {}
    if not _safe_https(checksum_asset["url"]):
        raise ValueError("校验文件下载地址不是 HTTPS")
    resp = requests.get(checksum_asset["url"], headers=_asset_headers(checksum_asset["url"]), timeout=timeout)
    resp.raise_for_status()
    return parse_checksum_text(resp.text)


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_update(info: dict, dest_dir: str | Path,
                    progress: Optional[Callable[[int, int], None]] = None,
                    timeout: float = 120.0) -> dict:
    """下载更新安装包并校验；返回 {path, asset_name, verified, expected_sha256}。"""
    asset = info.get("asset") or {}
    url = str(asset.get("url") or "")
    name = Path(str(asset.get("name") or "StampAlbum-update.exe")).name
    if not _safe_https(url):
        raise ValueError("更新下载地址必须是 HTTPS")
    expected = fetch_checksum_map(info.get("checksum_asset"))
    expected_hash = expected.get(name)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", name) or "StampAlbum-update.exe"
    target = dest_dir / safe_name
    part = target.with_suffix(target.suffix + ".part")
    headers = _asset_headers(url)
    with requests.get(url, headers=headers, stream=True, timeout=timeout) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("Content-Length") or asset.get("size") or 0)
        if total > MAX_ASSET_BYTES:
            raise ValueError("更新包体积异常，已取消下载")
        done = 0
        with open(part, "wb") as handle:
            for chunk in resp.iter_content(chunk_size=1024 * 128):
                if not chunk:
                    continue
                done += len(chunk)
                if done > MAX_ASSET_BYTES:
                    raise ValueError("更新包超过大小上限，已取消下载")
                handle.write(chunk)
                if progress:
                    progress(done, total)
    if expected_hash:
        actual = file_sha256(part)
        if actual.lower() != expected_hash:
            try:
                part.unlink()
            except OSError:
                pass
            raise ValueError("更新包 SHA-256 校验失败，已删除下载文件")
    os.replace(part, target)
    return {"path": target, "asset_name": name, "verified": bool(expected_hash),
            "expected_sha256": expected_hash or "", "size": target.stat().st_size}


def updates_dir(cache_root: str | Path) -> Path:
    path = Path(cache_root) / "updates"
    path.mkdir(parents=True, exist_ok=True)
    return path


def build_apply_script(new_exe: str | Path, target_exe: str | Path, pid: int,
                       work_dir: str | Path) -> str:
    """生成 Windows 自替换脚本（纯文本，便于单测）。"""
    def ps(value) -> str:
        return "'" + str(value).replace("'", "''") + "'"
    log_path = Path(new_exe).with_name("apply_update.log")
    return f"""$ErrorActionPreference = 'SilentlyContinue'
$target = {ps(target_exe)}
$source = {ps(new_exe)}
$log = {ps(log_path)}
try {{ Wait-Process -Id {int(pid)} -Timeout 45 }} catch {{}}
Start-Sleep -Milliseconds 900
$ok = $false
for ($i = 0; $i -lt 60; $i++) {{
    try {{
        Copy-Item -LiteralPath $source -Destination $target -Force -ErrorAction Stop
        $ok = $true
        break
    }} catch {{
        Start-Sleep -Milliseconds 500
    }}
}}
if ($ok) {{
    Add-Content -LiteralPath $log -Value ("{{0}} updated to {{1}}" -f (Get-Date -Format s), $target)
    Start-Process -FilePath $target -WorkingDirectory {ps(work_dir)}
}} else {{
    Add-Content -LiteralPath $log -Value ("{{0}} failed to replace {{1}}" -f (Get-Date -Format s), $target)
}}
Remove-Item -LiteralPath $PSCommandPath -Force
"""


def prepare_apply_windows(downloaded_path: str | Path, target_exe: Optional[str | Path] = None,
                          pid: Optional[int] = None, work_dir: Optional[str | Path] = None) -> Path:
    """写出替换脚本并隐藏启动；调用方随后应立即退出应用。仅冻结 exe 模式可用。"""
    if not getattr(sys, "frozen", False):
        raise RuntimeError("源码模式下不能自替换，请运行打包后的 exe")
    downloaded_path = Path(downloaded_path)
    target = Path(target_exe or sys.executable)
    if not downloaded_path.exists():
        raise FileNotFoundError("更新包不存在")
    if target.suffix.lower() != ".exe":
        raise ValueError("仅支持替换 Windows exe")
    if downloaded_path.resolve() == target.resolve():
        raise ValueError("更新包与目标程序路径相同")
    script = downloaded_path.with_name("apply_update.ps1")
    script.write_text(build_apply_script(downloaded_path, target, pid or os.getpid(),
                                         work_dir or target.parent), encoding="utf-8-sig")
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
         "-File", str(script)],
        creationflags=flags, close_fds=True,
    )
    return script