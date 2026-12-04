"""应用配置与路径解析。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

APP_NAME = "邮戳集邮册"
APP_VERSION = "2.0.0"
SYNC_FORMAT_VERSION = 1


def app_root() -> Path:
    """返回应用根目录（源码运行时为 StampAlbum，打包后为 exe 所在目录）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def resource_path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", app_root()))
    candidates = [base / "resources" / name, base / name, app_root() / "pc" / "resources" / name]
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
    base = Path(os.environ.get("APPDATA") or (Path.home() / ".config"))
    folder = base / "StampAlbum"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "settings.json"


DEFAULT_SETTINGS = {
    "db_path": "",
    "theme": "light",
    "page_size": 20,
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
        settings_path().write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
