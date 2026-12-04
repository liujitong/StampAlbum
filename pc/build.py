"""打包 PC 端为单个 exe（数据库不打包，放在 exe 同目录 data/Post.db）。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent
APP_ROOT = ROOT.parent
RES = ROOT / "resources"
ICON = RES / "邮戳.ico"

args = [
    str(ROOT / "main.py"),
    "--name=邮戳集邮册",
    "--onefile",
    "--windowed",
    "--clean",
    "--noconfirm",
    "--collect-data=qfluentwidgets",
    "--exclude-module=PyQt5",
    "--exclude-module=PyQt6",
    "--exclude-module=PySide2",
    f"--distpath={APP_ROOT / 'dist'}",
    f"--workpath={APP_ROOT / 'build'}",
    f"--specpath={APP_ROOT / 'build'}",
    f"--add-data={RES / '邮戳 (1).png'};resources",
    f"--add-data={RES / '邮戳.ico'};resources",
]
if ICON.exists():
    args.append(f"--icon={ICON}")
PyInstaller.__main__.run(args)
print("完成：dist/邮戳集邮册.exe")
print("请将 data/Post.db 放到 exe 同目录的 data 文件夹下；数据库不会被打包。")