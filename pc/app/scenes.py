"""景戳详细信息解析：按常见分隔符拆分景图名称，并解析数量标记。

旧版把多个景图写在一个自由文本字段里，例如：
    滕王阁、贺龙指挥部
    浪井、琵琶亭；烟水亭/能仁寺
    海昏侯国*2
本模块把自由文本无损拆分为结构化景图列表，同时保留原始文本。
"""
from __future__ import annotations

import json
import re

# 顿号、中英文逗号、中英文句号/分号、斜杠、反斜杠、竖线、换行、制表符
_SPLIT_RE = re.compile(r"[、，,。.;；/／\\|｜\r\n\t]+")
_QTY_RE = re.compile(
    r"(?:\s*[*×xX]\s*(\d{1,3})|\s*[（(]\s*(\d{1,3})\s*[枚套张个种]?\s*[)）])\s*$"
)
MAX_SCENE_NAME = 80
MAX_SCENES = 200


def parse_scenes(text: str | None) -> list[dict]:
    """返回去重后的景图列表：[{"name": "滕王阁", "qty": 1}, ...]，保持首次出现顺序。"""
    if not text:
        return []
    merged: dict[str, dict] = {}
    order: list[str] = []
    for raw_part in _SPLIT_RE.split(str(text)):
        part = raw_part.strip()
        if not part:
            continue
        qty = 1
        match = _QTY_RE.search(part)
        if match:
            qty = int(match.group(1) or match.group(2) or 1)
            qty = max(1, min(999, qty))
            part = part[:match.start()].strip()
        name = " ".join(part.split())[:MAX_SCENE_NAME]
        if not name:
            continue
        if name not in merged:
            if len(order) >= MAX_SCENES:
                continue
            merged[name] = {"name": name, "qty": qty}
            order.append(name)
        else:
            merged[name]["qty"] = min(999, merged[name]["qty"] + qty)
    return [merged[name] for name in order]


def scene_stats(text: str | None) -> dict:
    scenes = parse_scenes(text)
    return {
        "count": len(scenes),
        "total": sum(item["qty"] for item in scenes),
        "scenes": scenes,
    }


def parse_cards(raw: str | None) -> dict[str, str]:
    """解析景图 -> 戳卡名称的 JSON 映射；容错处理非法内容。"""
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    result: dict[str, str] = {}
    for key, value in data.items():
        key_text = str(key).strip()[:MAX_SCENE_NAME]
        value_text = " ".join(str(value or "").split())[:120]
        if key_text and value_text:
            result[key_text] = value_text
    return result


def dump_cards(cards: dict[str, str]) -> str:
    clean = {
        str(key).strip()[:MAX_SCENE_NAME]: " ".join(str(value or "").split())[:120]
        for key, value in cards.items()
        if str(key).strip() and str(value or "").strip()
    }
    return json.dumps(clean, ensure_ascii=False, separators=(",", ":"))


def scenes_with_cards(text: str | None, cards_raw: str | None) -> list[dict]:
    """合并景图列表与已保存的戳卡名称。"""
    cards = parse_cards(cards_raw)
    result = []
    for scene in parse_scenes(text):
        result.append({**scene, "card_name": cards.get(scene["name"], "")})
    return result


def merge_cards(existing_raw: str | None, text: str | None, submitted: dict[str, str]) -> dict[str, str]:
    """只保留当前景图对应的戳卡名；若景图未变，未提交的旧卡名自动保留。"""
    old = parse_cards(existing_raw)
    names = {scene["name"] for scene in parse_scenes(text)}
    merged: dict[str, str] = {}
    for name in names:
        value = submitted.get(name)
        if value is None:
            value = old.get(name, "")
        value = " ".join(str(value or "").split())[:120]
        if value:
            merged[name] = value
    return merged


def default_image_name(index: int, name: str | None = None) -> str:
    clean = " ".join(str(name or "").split())[:80]
    return clean or f"戳图 {index}"