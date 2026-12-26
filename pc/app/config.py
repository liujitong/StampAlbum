"""应用配置与路径解析。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

APP_NAME = "邮戳集邮册"
APP_VERSION = "3.2.5"
SYNC_FORMAT_VERSION = 2


def app_root() -> Path:
    """返回应用根目录（源码运行时为 StampAlbum，打包后为 exe 所在目录）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def home_root() -> Path:
    """所有配置/缓存/备份的唯一根目录。

    - 打包运行：exe 所在目录（绿色便携，不在 APPDATA/LOCALAPPDATA 留任何文件）
    - 源码运行：仓库根（测试通过 STAMPALBUM_HOME 指向临时目录隔离）
    - 可用环境变量 STAMPALBUM_HOME 显式覆盖。
    """
    override = os.environ.get("STAMPALBUM_HOME", "").strip()
    root = Path(override).expanduser() if override else app_root()
    root.mkdir(parents=True, exist_ok=True)
    return root


def resource_path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", app_root()))
    candidates = [base / "resources" / name, base / name, app_root() / "pc" / "resources" / name]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def bundled_data_path(name: str) -> Path:
    """读取随程序分发的数据文件（如省市区县行政区划）。"""
    base = Path(getattr(sys, "_MEIPASS", app_root()))
    candidates = [
        Path(__file__).resolve().parent / "data" / name,
        base / "app" / "data" / name,
        base / "data" / name,
        app_root() / "pc" / "app" / "data" / name,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def default_db_path() -> Path:
    env_path = os.environ.get("STAMPALBUM_DB")
    if env_path:
        return Path(env_path).expanduser()
    root = app_root()
    for candidate in (root / "data" / "Post.db", root / "Post.db"):
        if candidate.exists():
            return candidate
    return root / "data" / "Post.db"


def settings_path() -> Path:
    """设置文件只保存在程序目录（home_root），不再写入 APPDATA。"""
    return home_root() / "settings.json"


def cache_root() -> Path:
    """缓存（更新包等）只保存在程序目录下的 cache/。"""
    folder = home_root() / "cache"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def backups_dir() -> Path:
    folder = home_root() / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def log_path() -> Path:
    return home_root() / "error.log"


DEFAULT_SETTINGS = {
    "db_path": "",
    "theme": "light",
    "page_size": 20,
    "font_scale": 100,
    "app_update_source": "auto",
    "app_auto_check": True,
    "update_concurrency": 4,
    "update_mode": "smart",
    "auto_fill_enabled": True,
    "auto_update_enabled": False,
    "auto_update_day": 1,
    "auto_update_hour": 3,
    "auto_update_scope": "imported",
    "window_geometry": "",
    "lan_port": 8765,
    "lan_auto_start": True,
}


def load_settings() -> dict:
    path = settings_path()
    data = dict(DEFAULT_SETTINGS)
    try:
        if path.exists():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data.update({k: v for k, v in loaded.items() if k in DEFAULT_SETTINGS})
    except Exception:
        pass
    return data


def save_settings(data: dict) -> None:
    try:
        payload = {k: data.get(k, v) for k, v in DEFAULT_SETTINGS.items()}
        tmp = settings_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(settings_path())
    except Exception:
        pass