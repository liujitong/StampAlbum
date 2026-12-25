"""戳卡展示文案的统一格式。

需求约定（PC 与安卓保持一致）：
- 第一行：戳卡名称（图片自定义名称；未命名时显示「未命名戳卡」）
- 第二行：网点全称（Sitename，非空时附带 SiteSuffix，如「（暂停）」）
- 第三行：省·市·县（保留全部非空行政区划，用「·」连接）
任何一行都不使用省略号截断，由界面按宽度自动换行并撑高。
"""
from __future__ import annotations

from typing import Any, Mapping, NamedTuple

UNNAMED_CARD = "未命名戳卡"
UNKNOWN_OFFICE = "未知网点"
UNKNOWN_REGION = "未知地区"
REGION_SEPARATOR = "·"


class StampCaption(NamedTuple):
    card_name: str
    office_name: str
    region: str

    @property
    def lines(self) -> tuple[str, str, str]:
        return self.card_name, self.office_name, self.region

    def as_text(self) -> str:
        return " / ".join(self.lines)


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def format_region(province: Any, city: Any, county: Any) -> str:
    """第三行：省·市·县；缺失字段跳过，全部缺失时给出可读占位。"""
    parts = [_clean(part) for part in (province, city, county)]
    return REGION_SEPARATOR.join(part for part in parts if part) or UNKNOWN_REGION


def format_office_name(sitename: Any, suffix: Any = "") -> str:
    """第二行：网点全称，自动合并名称后缀且避免重复追加。"""
    site = _clean(sitename)
    suffix_text = _clean(suffix)
    if not site:
        return UNKNOWN_OFFICE
    if suffix_text and suffix_text not in site:
        return f"{site}{suffix_text}"
    return site


def stamp_caption(name: Any = "", sitename: Any = "", province: Any = "",
                  city: Any = "", county: Any = "", suffix: Any = "") -> StampCaption:
    """生成固定三行戳卡文案；返回值始终包含三个非空字段。"""
    card_name = _clean(name) or UNNAMED_CARD
    office_name = format_office_name(sitename, suffix)
    region = format_region(province, city, county)
    return StampCaption(card_name, office_name, region)


def caption_from_row(row: Mapping[str, Any] | Any) -> StampCaption:
    """从画廊查询行（sqlite3.Row / dict）或网点行生成三行文案。"""
    def pick(key: str) -> Any:
        try:
            return row[key]
        except (KeyError, IndexError, TypeError):
            return ""

    return stamp_caption(
        pick("Name"), pick("Sitename"), pick("Province"), pick("City"),
        pick("County"), pick("SiteSuffix"),
    )


def caption_filename(caption: StampCaption | str) -> str:
    """供「另存为」使用的默认文件名（保留三行核心信息，过滤非法字符）。"""
    if isinstance(caption, StampCaption):
        text = f"{caption.card_name}-{caption.office_name}"
    else:
        text = str(caption or "")
    safe = "".join(ch for ch in text if ch not in '\\/:*?"<>|\r\n\t').strip()[:80]
    return safe or "stamp"