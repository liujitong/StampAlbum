"""营业日程：周一到周日营业标记与营业时间解析、格式化。

官网接口字段：
- dayFlags: 长度为 7 的布尔数组（周一..周日）
- opentime: 官网周营业时间文本，如“周一至周六09:00-17:00”
- todayTime: 当日营业时间，如“09:00-11:00 12:00-16:00”；当日不营业时为空
- yytime: 旧字段，多为无意义的“00:00”，仅在前两者为空且非 00:00 时兜底
"""
from __future__ import annotations

import re
from typing import Iterable

DAY_LABELS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
DAY_COLUMNS = ["OpenMon", "OpenTue", "OpenWed", "OpenThu", "OpenFri", "OpenSat", "OpenSun"]
_DAY_CHAR = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
_EXPLICIT_RE = re.compile(r"周([一二三四五六日天])\s*(营业|不营业|休息|开放|关闭)")


def normalize_flags(raw) -> list[int | None]:
    """把官网 dayFlags / 数据库标记规范化为长度 7 的 0/1 列表；缺失项为 None。"""
    if raw is None:
        return [None] * 7
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",") if part.strip()]
    if not isinstance(raw, Iterable):
        return [None] * 7
    values = list(raw)
    if len(values) < 7:
        values += [None] * (7 - len(values))
    result: list[int | None] = []
    for value in values[:7]:
        if value is None or value == "":
            result.append(None)
        elif isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in ("1", "true", "yes", "营业", "开放"):
                result.append(1)
            elif lowered in ("0", "false", "no", "不营业", "休息", "关闭"):
                result.append(0)
            else:
                result.append(None)
        else:
            result.append(1 if bool(value) else 0)
    return result


def parse_day_flags_from_text(text: str | None) -> list[int | None]:
    """从旧版 Time 文本中解析周一到周日营业标记，例如“周一营业；周六不营业”。"""
    flags: list[int | None] = [None] * 7
    if not text:
        return flags
    for match in _EXPLICIT_RE.finditer(str(text)):
        index = _DAY_CHAR.get(match.group(1))
        if index is not None:
            flags[index] = 0 if match.group(2) in ("不营业", "休息", "关闭") else 1
    return flags


def row_flags(row) -> list[int | None]:
    """读取 sqlite3.Row / dict 中的 7 天标记。"""
    keys = set(row.keys()) if hasattr(row, "keys") else set(row)
    flags: list[int | None] = []
    for column in DAY_COLUMNS:
        if column not in keys:
            flags.append(None)
            continue
        value = row[column]
        flags.append(None if value is None else (1 if int(value) else 0))
    return flags


def flags_known(flags: Iterable[int | None]) -> bool:
    return any(flag is not None for flag in flags)


def legacy_text(flags: Iterable[int | None]) -> str:
    flags = list(flags)
    if not flags_known(flags):
        return "未知"
    parts = []
    for label, flag in zip(DAY_LABELS, flags):
        if flag is None:
            continue
        parts.append(f"{label}{'营业' if flag == 1 else '不营业'}")
    return "；".join(parts) if parts else "未知"


def _days_label(flags: list[int | None]) -> str:
    opened = [label for label, flag in zip(DAY_LABELS, flags) if flag == 1]
    if len(opened) == 7:
        return "每天"
    if not opened:
        return "暂不营业"
    # 连续区间压缩：周一至周五
    indexes = [i for i, flag in enumerate(flags) if flag == 1]
    ranges: list[str] = []
    start = prev = indexes[0]
    for index in indexes[1:] + [None]:
        if index is not None and index == prev + 1:
            prev = index
            continue
        if prev - start >= 2:
            ranges.append(f"{DAY_LABELS[start]}至{DAY_LABELS[prev]}")
        elif prev == start:
            ranges.append(DAY_LABELS[start])
        else:
            ranges.extend([DAY_LABELS[start], DAY_LABELS[prev]])
        if index is not None:
            start = prev = index
    return "、".join(ranges)


_TIME_RE = re.compile(r"\d{1,2}[:：]\d{2}.*")


def _time_part(hours: str) -> str:
    """从“周一至周六09:00-17:00”这类官网文本中提取时间部分，避免摘要重复星期。"""
    match = _TIME_RE.search(hours)
    return match.group(0).strip() if match else hours


def summarize(flags: list[int | None], hours: str = "") -> str:
    """生成兼容旧 Time 字段的可读摘要（星期摘要 + 时间片段）。"""
    hours = normalize_hours(hours)
    if flags_known(flags):
        label = _days_label(flags)
        return f"{label} {_time_part(hours)}".strip() if hours else label
    return hours or "未知"


def normalize_hours(text: str | None) -> str:
    if text is None:
        return ""
    return " ".join(str(text).strip().split())[:200]


def pick_official_hours(item: dict) -> str:
    """从官网返回的多个时间字段中选出最完整的营业时间。"""
    opentime = normalize_hours(item.get("opentime"))
    if opentime:
        return opentime
    today = normalize_hours(item.get("todayTime"))
    if today:
        return today
    legacy = normalize_hours(item.get("yytime"))
    if legacy and legacy not in ("00:00", "00:00-00:00"):
        return legacy
    return ""


def format_hours_note(hours: str) -> str:
    hours = normalize_hours(hours)
    return hours or "官网暂未公布"