"""行政区划静态数据（仅用于省/市/县下拉与官网更新任务，不含任何地图坐标/定位能力）。"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_DATA_PATH = Path(__file__).resolve().parent / "data" / "china_regions.json"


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
        if name:
            result.append(name)
    return result