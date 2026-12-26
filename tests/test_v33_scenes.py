"""v3.2.3 景戳手动条目：旧数据迁移、图片关联、规范化写出与统计口径。"""
from __future__ import annotations

import json

from app import scenes


def test_load_entries_migrates_legacy_text_and_cards_losslessly():
    cards = json.dumps({"滕王阁": "滕王阁纪念卡", "已删除景图": "某卡"}, ensure_ascii=False)
    entries = scenes.load_entries("滕王阁、八一纪念馆，大塘*2", cards)
    assert entries == [
        {"name": "滕王阁", "image": "", "legacy": "滕王阁纪念卡", "qty": 1},
        {"name": "八一纪念馆", "image": "", "legacy": "", "qty": 1},
        {"name": "大塘", "image": "", "legacy": "", "qty": 2},
        {"name": "已删除景图", "image": "", "legacy": "某卡", "qty": 1},
    ]
    assert scenes.scene_names("滕王阁、八一纪念馆，大塘*2", cards) == {
        "滕王阁", "八一纪念馆", "大塘", "已删除景图"
    }
    # 旧版戳卡文字名仍计入成就口径，避免升级后进度倒退
    assert scenes.named_card_count("滕王阁、八一纪念馆，大塘*2", cards) == 2
    # 旧 JingCards 解析保持可用，新格式不再按旧映射解析
    assert scenes.parse_cards(cards) == {"滕王阁": "滕王阁纪念卡", "已删除景图": "某卡"}


def test_dump_and_load_roundtrip_preserves_order_and_full_width_names():
    entries = [
        {"name": " 朱德旧居 ", "image": "img-uid-1", "legacy": "旧卡名", "qty": 1},
        {"name": "朱德军官教育团", "image": "", "legacy": "", "qty": 2},
        {"name": "", "image": "", "legacy": "", "qty": 1},  # 空行丢弃
        {"name": "名称里带/斜杠、顿号", "image": "img-uid-2", "legacy": "", "qty": 1},
    ]
    raw = scenes.dump_entries(entries)
    data = json.loads(raw)
    assert data["v"] == 2 and len(data["items"]) == 3
    assert data["items"][0] == {"name": "朱德旧居", "image": "img-uid-1", "legacy": "旧卡名"}
    assert data["items"][1] == {"name": "朱德军官教育团", "image": "", "qty": 2}
    restored = scenes.load_entries("ignored", raw)
    assert [(e["name"], e["image"]) for e in restored] == [
        ("朱德旧居", "img-uid-1"),
        ("朱德军官教育团", ""),
        ("名称里带/斜杠、顿号", "img-uid-2"),
    ]
    assert scenes.entries_info(entries) == "朱德旧居、朱德军官教育团、名称里带/斜杠、顿号"
    assert scenes.scene_names("ignored", raw) == {"朱德旧居", "朱德军官教育团", "名称里带/斜杠、顿号"}
    assert scenes.named_card_count("ignored", raw) == 2


def test_v2_empty_is_authoritative_and_manual_name_not_auto_split():
    # 新版明确删除所有条目后，不能再从旧 JingInformation 回填或自动拆分
    raw = scenes.dump_entries([])
    assert raw == '{"v":2,"items":[]}'
    assert scenes.load_entries("旧文本、残留", raw) == []
    manual = scenes.dump_entries([{"name": "甲/乙、丙", "image": ""}])
    entries = scenes.load_entries("", manual)
    assert len(entries) == 1 and entries[0]["name"] == "甲/乙、丙"
    assert scenes.scene_names("", manual) == {"甲/乙、丙"}


def test_valid_image_uids_and_length_limits():
    entries = [
        {"name": "景一", "image": "uid-ok"},
        {"name": "景二", "image": "uid-deleted"},
        {"name": "景三", "image": "bad uid with space"},
        {"name": "景" * 120, "image": ""},
    ]
    clean = scenes.normalize_entries(entries, {"uid-ok"})
    assert clean[0]["image"] == "uid-ok"
    assert clean[1]["image"] == ""
    assert clean[2]["image"] == ""
    assert len(clean[3]["name"]) == scenes.MAX_SCENE_NAME
    many = [{"name": f"景{i}", "image": ""} for i in range(250)]
    assert len(scenes.normalize_entries(many)) == scenes.MAX_SCENES


def test_resolve_legacy_images_prefers_exact_then_unique_contains():
    entries = [
        {"name": "滕王阁", "image": "", "legacy": "滕王阁"},
        {"name": "佑民寺", "image": "", "legacy": "佑民寺"},
        {"name": "重复", "image": "", "legacy": "风景"},
        {"name": "已选", "image": "uid-existing", "legacy": ""},
        {"name": "叶挺指挥部旧址", "image": "", "legacy": ""},
        {"name": "大塘", "image": "", "legacy": ""},
        {"name": "东北林业大学", "image": "", "legacy": "东北林业大学"},
    ]
    images = [
        {"uid": "uid-teng", "name": "滕王阁纪念戳卡"},
        {"uid": "uid-you1", "name": "佑民寺"},
        {"uid": "uid-you2", "name": "佑民寺风景戳"},
        {"uid": "uid-a", "name": "风景戳A"},
        {"uid": "uid-b", "name": "风景戳B"},
        {"uid": "uid-yeting", "name": "叶挺指挥部旧址风景戳"},
        {"uid": "uid-datang-ri", "name": "大塘日戳"},
        {"uid": "uid-nefu", "name": "东北林业大学风景戳"},
    ]
    resolved = scenes.resolve_legacy_images(entries, images)
    # 无精确匹配时互相包含唯一 → 自动关联
    assert resolved[0]["image"] == "uid-teng"
    # 精确匹配优先于包含匹配
    assert resolved[1]["image"] == "uid-you1"
    # 多候选不猜，交给用户手动选择
    assert resolved[2]["image"] == ""
    # 已有选择不覆盖
    assert resolved[3]["image"] == "uid-existing"
    # 旧信息只有景图名称时，唯一包含风景戳图片可自动关联
    assert resolved[4]["image"] == "uid-yeting"
    # 景图名称匹配排除日戳/营业类图片
    assert resolved[5]["image"] == ""
    # 旧版戳卡文字名匹配不受日戳/风景限制
    assert resolved[6]["image"] == "uid-nefu"
    assert scenes.is_entry_schema(scenes.dump_entries([])) is True
    assert scenes.is_entry_schema(None) is False
    assert scenes.is_entry_schema(json.dumps({"滕王阁": "卡"})) is False


def test_named_card_count_accepts_new_image_link():
    raw = scenes.dump_entries([
        {"name": "滕王阁", "image": "uid-1"},
        {"name": "佑民寺", "image": ""},
        {"name": "佑民寺", "image": "uid-2"},  # 同名重复项只算 1 种
    ])
    assert scenes.named_card_count("滕王阁、佑民寺", raw) == 2
    assert scenes.named_card_count("滕王阁、佑民寺", scenes.dump_entries([])) == 0