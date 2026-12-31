"""v3.1 测试：成就引擎、统计概览与配置/缓存仅落程序目录。"""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta

from app import achievements, config, db, repo


def test_achievement_system_shape_and_progress(seeded_db):
    conn = db.connect(seeded_db)
    try:
        summary = repo.achievement_summary(conn)
        items = {a["key"]: a for a in summary["items"]}
        assert summary["total"] >= 60
        assert summary["unlocked"] >= 2  # first + 十戳入门? 至少第一枚
        assert items["first"]["unlocked"] is True
        assert items["ri10"]["unlocked"] is False
        assert items["ri10"]["current"] == 2 and items["ri10"]["target"] == 10
        assert 0 < items["ri10"]["progress"] < 1
        assert items["gallery10"]["current"] == 1
        # 每个分类都有成就，且档位/积分/单位字段齐全
        assert {c["key"] for c in summary["categories"]} == {
            "collection", "exploration", "mastery", "dedication", "curation", "secret", "meta",
        }
        for item in summary["items"]:
            assert item["tier"] in (1, 2, 3, 4, 5)
            assert item["points"] == achievements.TIER_POINTS[item["tier"]]
            assert item["target"] > 0
            assert item["unit"]
            assert 0.0 <= item["progress"] <= 1.0
            assert item["unlocked"] == (item["current"] >= item["target"])
        # 分类汇总积分与条目一致
        assert sum(c["total"] for c in summary["categories"]) == summary["total"]
        assert sum(c["unlocked"] for c in summary["categories"]) == summary["unlocked"]
        # 等级信息
        lv = summary["level"]
        assert lv["level"] >= 1 and lv["title"]
        assert 0.0 <= lv["progress"] <= 1.0
        # 接近解锁推荐不超过 6 条且都未解锁
        assert len(summary["upcoming"]) <= 6
        assert all(not a["unlocked"] for a in summary["items"] if a["key"] in {u["key"] for u in summary["upcoming"]})
    finally:
        conn.close()


def test_achievement_dedication_curation_and_secret(tmp_path):
    path = tmp_path / "ach.db"
    db.migrate(path)
    conn = db.connect(str(path))
    try:
        ids = []
        for i in range(12):
            ids.append(repo.add_office(conn, "江西省", "南昌市", f"区{i}", f"网点{i}"))
        repo.save_postmark(conn, ids[0], 1, "手写备注", 1, "滕王阁")
        repo.save_postmark(conn, ids[1], 1, "第二条备注", 0, "")
        repo.add_image(conn, ids[0], b"fake-image-bytes")
        repo.set_favorite(conn, ids[0], True)
        # 连续 7 天日志（含一个凌晨时间）+ 备份/同步日志
        today = date.today()
        for offset in range(7):
            day = today - timedelta(days=offset)
            moment = datetime(day.year, day.month, day.day, 2 if offset == 0 else 14, 0, 0)
            conn.execute('INSERT INTO "SyncLog" ("Ts","Kind","Summary","Device") VALUES (?,?,?,?)',
                         (moment.astimezone().isoformat(), "backup" if offset < 2 else "sync", "测试", "pc"))
        conn.commit()
        summary = achievements.compute_achievements(conn)
        items = {a["key"]: a for a in summary["items"]}
        assert items["streak3"]["unlocked"] is True
        assert items["streak7"]["unlocked"] is True
        assert items["days7"]["unlocked"] is True
        assert items["backup1"]["unlocked"] is True
        assert items["backup5"]["unlocked"] is False
        assert items["sync5"]["unlocked"] is True
        assert items["note10"]["unlocked"] is False
        assert items["note10"]["current"] == 2
        assert items["fav5"]["unlocked"] is False and items["fav5"]["current"] == 1
        assert items["triple1"]["unlocked"] is True
        assert items["secret_night"]["unlocked"] is True
        base_unlocked = sum(1 for a in summary["items"] if a["unlocked"] and a["category"] != "meta")
        assert items["meta10"]["current"] == base_unlocked
        # 等级随积分单调
        assert achievements.level_info(0)["level"] == 1
        assert achievements.level_info(3000)["level"] == len(achievements.LEVELS)
    finally:
        conn.close()


def test_stats_overview_structure(seeded_db):
    conn = db.connect(seeded_db)
    try:
        overview = repo.stats_overview(conn)
        assert overview["completion"]["total"] == 3
        assert overview["completion"]["completed"] == 1
        assert len(overview["months"]) == 12
        assert len(overview["heatmap"]) % 7 == 0 and len(overview["heatmap"]) >= 182
        assert overview["active_days"] >= 1
        assert overview["streak_current"] >= 1 and overview["streak_longest"] >= 1
        assert len(overview["province_buckets"]) == 6
        assert sum(b["count"] for b in overview["province_buckets"]) == len(overview["provinces"])
        assert isinstance(overview["top_cities"], list)
        cov = overview["coverage"]
        assert cov["counties_total"] == 3 and cov["counties_collected"] == 2
        assert cov["cities_total"] == 2 and cov["cities_collected"] == 1
        assert cov["provinces_lit"] == 1
        assert overview["achievements"]["total"] == 92
        assert "hours_known" in cov and "schedule_known" in cov
        assert "located" not in cov
    finally:
        conn.close()


def test_settings_cache_backups_only_in_program_dir(tmp_path, monkeypatch):
    home = tmp_path / "home"
    fake_appdata = tmp_path / "appdata"
    fake_local = tmp_path / "localappdata"
    monkeypatch.setenv("STAMPALBUM_HOME", str(home))
    monkeypatch.setenv("APPDATA", str(fake_appdata))
    monkeypatch.setenv("LOCALAPPDATA", str(fake_local))
    assert config.settings_path() == home / "settings.json"
    assert config.cache_root() == home / "cache"
    assert config.backups_dir() == home / "backups"
    assert config.log_path() == home / "error.log"
    settings = config.load_settings()
    settings["app_update_source"] = "github"
    config.save_settings(settings)
    assert (home / "settings.json").exists()
    assert config.load_settings()["app_update_source"] == "github"
    assert config.cache_root().parent == home
    # 不再写入 APPDATA / LOCALAPPDATA
    assert not (fake_appdata / "StampAlbum").exists()
    assert not (fake_local / "StampAlbum").exists()
    # 旧版遗留的地图设置项不会再写回配置文件
    config.save_settings({"theme": "dark", "amap_key": "legacy-key", "map_style": "satellite"})
    raw = (home / "settings.json").read_text(encoding="utf-8")
    assert "amap_key" not in raw and "map_style" not in raw
    assert config.load_settings()["theme"] == "dark"
    monkeypatch.delenv("STAMPALBUM_HOME", raising=False)
    assert config.settings_path().parent == config.app_root()