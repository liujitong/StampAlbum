"""风景戳/文化日戳条目：手动维护的条目列表与对应戳卡图片。

v3.2.3 起，界面不再按分隔符自动识别景图：用户逐项添加/删除，并为每一项
选择本局已上传的戳卡图片。数据库仍沿用 ``Postmark.JingCards`` 文本列，
新格式为::

    {"v":2,"items":[{"name":"朱德旧居","image":"<Image.UID>"}]}

为兼容旧版并做到无损迁移：
- 旧 ``JingCards``（``{景图名: 戳卡文字名}``）与旧 ``JingInformation`` 自由文本
  在读取时转换为条目，旧戳卡文字名保存在 ``legacy`` 字段中；
- 旧文字名若能唯一匹配到某张已上传图片（名称相同或互相包含），自动关联该图片；
- 保存时统一写入新格式，并把条目名称用「、」回写 ``JingInformation``，
  供统计、搜索、导出和旧版成就口径继续使用。
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping

# 旧版自由文本分隔符：顿号、中英文逗号、中英文句号/分号、斜杠、反斜杠、竖线、换行、制表符
_SPLIT_RE = re.compile(r"[、，,。.;；/／\\|｜\r\n\t]+")
_QTY_RE = re.compile(
    r"(?:\s*[*×xX]\s*(\d{1,3})|\s*[（(]\s*(\d{1,3})\s*[枚套张个种]?\s*[)）])\s*$"
)
_UID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_SCENE_NAME = 80
MAX_SCENES = 200
MAX_LEGACY = 120
MAX_INFO_LEN = 5000
ENTRY_SCHEMA_VERSION = 2


def _clean_name(value) -> str:
    return " ".join(str(value or "").split())[:MAX_SCENE_NAME]


def _clean_legacy(value) -> str:
    return " ".join(str(value or "").split())[:MAX_LEGACY]


def _clean_uid(value) -> str:
    text = str(value or "").strip()
    return text if _UID_RE.match(text) else ""


def _clean_qty(value) -> int:
    try:
        return max(1, min(999, int(value)))
    except (TypeError, ValueError):
        return 1


def parse_scenes(text: str | None) -> list[dict]:
    """旧版兼容：返回去重后的景图列表：[{"name": "滕王阁", "qty": 1}, ...]。"""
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


def _json_object(raw: str | None):
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def parse_cards(raw: str | None) -> dict[str, str]:
    """解析旧版「景图 -> 戳卡文字名」JSON 映射；新格式返回空映射。"""
    data = _json_object(raw)
    if data is None:
        return {}
    if data.get("v") == ENTRY_SCHEMA_VERSION and isinstance(data.get("items"), list):
        return {}
    result: dict[str, str] = {}
    for key, value in data.items():
        key_text = str(key).strip()[:MAX_SCENE_NAME]
        if not isinstance(value, str):
            continue
        value_text = " ".join(value.split())[:MAX_LEGACY]
        if key_text and value_text:
            result[key_text] = value_text
    return result


def dump_cards(cards: dict[str, str]) -> str:
    """旧版映射写出（仅用于兼容旧调用与迁移测试）。"""
    clean = {
        str(key).strip()[:MAX_SCENE_NAME]: " ".join(str(value or "").split())[:MAX_LEGACY]
        for key, value in cards.items()
        if str(key).strip() and str(value or "").strip()
    }
    return json.dumps(clean, ensure_ascii=False, separators=(",", ":"))


def scenes_with_cards(text: str | None, cards_raw: str | None) -> list[dict]:
    """旧版兼容：合并景图列表与已保存的戳卡文字名。"""
    cards = parse_cards(cards_raw)
    result = []
    for scene in parse_scenes(text):
        result.append({**scene, "card_name": cards.get(scene["name"], "")})
    return result


def merge_cards(existing_raw: str | None, text: str | None, submitted: dict[str, str]) -> dict[str, str]:
    """旧版兼容：只保留当前景图对应的戳卡文字名。"""
    old = parse_cards(existing_raw)
    names = {scene["name"] for scene in parse_scenes(text)}
    merged: dict[str, str] = {}
    for name in names:
        value = submitted.get(name)
        if value is None:
            value = old.get(name, "")
        value = " ".join(str(value or "").split())[:MAX_LEGACY]
        if value:
            merged[name] = value
    return merged


def _parse_v2_entries(raw: str | None) -> list[dict] | None:
    """若 JingCards 是新版条目 JSON，返回条目列表；否则返回 None。"""
    data = _json_object(raw)
    if data is None or data.get("v") != ENTRY_SCHEMA_VERSION:
        return None
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        return None
    entries: list[dict] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        name = _clean_name(item.get("name"))
        image = _clean_uid(item.get("image"))
        legacy = _clean_legacy(item.get("legacy"))
        qty = _clean_qty(item.get("qty", 1))
        if not (name or image or legacy):
            continue
        entries.append({"name": name, "image": image, "legacy": legacy, "qty": qty})
        if len(entries) >= MAX_SCENES:
            break
    return entries


def is_entry_schema(raw: str | None) -> bool:
    """JingCards 是否已是新版手动条目 JSON（用于判断是否需要执行旧数据图片匹配）。"""
    return _parse_v2_entries(raw) is not None


def load_entries(jing_info: str | None, jing_cards: str | None) -> list[dict]:
    """读取条目列表；旧版数据转换为可编辑、可无损保存的新版条目。

    返回项统一为 ``{"name", "image", "legacy", "qty"}``：
    - ``name``：风景戳/文化日戳名称
    - ``image``：对应戳卡图片 UID（空串表示尚未选择）
    - ``legacy``：旧版手填的戳卡文字名（仅用于迁移提示，可选）
    - ``qty``：旧版数量标记（仅用于迁移提示，默认 1）
    """
    v2 = _parse_v2_entries(jing_cards)
    if v2 is not None:
        return v2
    old_cards = parse_cards(jing_cards)
    entries: list[dict] = []
    seen: set[str] = set()
    for scene in parse_scenes(jing_info):
        name = scene["name"]
        entries.append({
            "name": name,
            "image": "",
            "legacy": old_cards.get(name, ""),
            "qty": scene["qty"],
        })
        seen.add(name)
        if len(entries) >= MAX_SCENES:
            break
    for name, legacy in old_cards.items():
        if name in seen or len(entries) >= MAX_SCENES:
            continue
        entries.append({"name": name, "image": "", "legacy": legacy, "qty": 1})
    return entries


def normalize_entries(entries: Iterable[Mapping] | None,
                      valid_image_uids: set[str] | None = None) -> list[dict]:
    """规范化条目：清理空白/长度、丢弃完全空行，可校验图片 UID 是否仍存在。"""
    result: list[dict] = []
    for raw in entries or []:
        if not isinstance(raw, Mapping):
            continue
        name = _clean_name(raw.get("name"))
        image = _clean_uid(raw.get("image"))
        legacy = _clean_legacy(raw.get("legacy"))
        qty = _clean_qty(raw.get("qty", 1))
        if valid_image_uids is not None and image and image not in valid_image_uids:
            image = ""
        if not (name or image or legacy):
            continue
        result.append({"name": name, "image": image, "legacy": legacy, "qty": qty})
        if len(result) >= MAX_SCENES:
            break
    return result


def dump_entries(entries: Iterable[Mapping] | None, valid_image_uids: set[str] | None = None) -> str:
    """写出新版条目 JSON；不修改传入对象。"""
    items = []
    for entry in normalize_entries(entries, valid_image_uids):
        item = {"name": entry["name"], "image": entry["image"]}
        if entry["legacy"]:
            item["legacy"] = entry["legacy"]
        if entry["qty"] > 1:
            item["qty"] = entry["qty"]
        items.append(item)
    return json.dumps(
        {"v": ENTRY_SCHEMA_VERSION, "items": items}, ensure_ascii=False, separators=(",", ":")
    )


def entries_info(entries: Iterable[Mapping] | None) -> str:
    """把条目名称回写为 ``JingInformation`` 文本（顿号连接，供统计/搜索/导出）。"""
    names = [entry["name"] for entry in normalize_entries(entries) if entry["name"]]
    return "、".join(names)[:MAX_INFO_LEN]


def resolve_legacy_images(entries: Iterable[Mapping] | None, images: Iterable[Mapping] | None) -> list[dict]:
    """为旧版条目自动匹配唯一一张已上传图片。

    仅在旧数据首次升级（``not is_entry_schema``）时调用，不用于新版用户
    手动条目的自动关联。匹配关键词优先用旧戳卡文字名，否则用景图名称：
    - 先精确匹配图片名；
    - 再用名称互相包含匹配；由景图名称匹配时排除日戳/营业类图片，
      避免把「大塘」误关联到「大塘日戳」；
    - 只有唯一候选时关联，多个候选或没有候选时保持未选，交给用户手动选择。
    """
    normalized = normalize_entries(entries)
    candidates: list[tuple[str, str]] = []
    for image in images or []:
        if not isinstance(image, Mapping):
            continue
        uid = _clean_uid(image.get("uid") or image.get("UID"))
        name = _clean_name(image.get("name") or image.get("Name"))
        if uid and name:
            candidates.append((uid, name))
    for entry in normalized:
        if entry["image"]:
            continue
        keyword = entry["legacy"] or entry["name"]
        if not keyword:
            continue
        exact = {uid for uid, name in candidates if name == keyword}
        if exact:
            matches = exact
        elif entry["legacy"]:
            matches = {uid for uid, name in candidates if keyword in name or name in keyword}
        else:
            matches = {
                uid for uid, name in candidates
                if (keyword in name or name in keyword)
                and not (("日戳" in name or "营业" in name) and "日戳" not in keyword)
            }
        if len(matches) == 1:
            entry["image"] = next(iter(matches))
    return normalized


def scene_names(jing_info: str | None, jing_cards: str | None) -> set[str]:
    """当前记录包含的景图名称集合（新旧格式统一口径）。"""
    return {entry["name"] for entry in load_entries(jing_info, jing_cards) if entry["name"]}


def named_card_count(jing_info: str | None, jing_cards: str | None) -> int:
    """已关联戳卡图片（或保留旧版戳卡文字名）的景图种类数，供成就统计。"""
    names = {
        entry["name"]
        for entry in load_entries(jing_info, jing_cards)
        if entry["name"] and (entry["image"] or entry["legacy"])
    }
    return len(names)


def default_image_name(index: int, name: str | None = None) -> str:
    clean = " ".join(str(name or "").split())[:80]
    return clean or f"戳图 {index}"