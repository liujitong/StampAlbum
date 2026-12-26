"""行政区划静态数据（仅用于省/市/县下拉与官网更新任务，不含任何地图坐标/定位能力）。"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

_DATA_PATH = Path(__file__).resolve().parent / "data" / "china_regions.json"

# 仅中国大陆 31 个省级行政区属于中国邮政网点范围，港澳台不纳入。
_EXCLUDED_KEYS = {"台湾", "香港", "澳门"}


def _province_key(name: object) -> str:
    text = re.sub(r"\s+", "", str(name or ""))
    for suffix in ("特别行政区", "自治区", "省", "市"):
        if text.endswith(suffix) and len(text) > len(suffix):
            text = text[:-len(suffix)]
            break
    return text


def is_excluded_province(name: object) -> bool:
    """港澳台（含常见简称/全称）不属于中国邮政数据范围。"""
    key = _province_key(name)
    return bool(key) and key in _EXCLUDED_KEYS


@lru_cache(maxsize=1)
def regions_data() -> dict:
    try:
        return json.loads(_DATA_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"provinces": []}


def province_names() -> list[str]:
    result = []
    for item in regions_data().get("provinces", []):
        name = str(item.get("name") or "").strip()
        if name and not is_excluded_province(name):
            result.append(name)
    return result