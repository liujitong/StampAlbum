"""v3.2 新能力测试：营业日程、景图拆分/戳卡命名、旧库无损升级与应用更新。"""
from __future__ import annotations

import hashlib
import io
import json
import sqlite3

import pytest

from app import app_updater, db, repo, schedule, scenes
from conftest import make_png


# ---------------------------------------------------------------- 营业日程
def test_schedule_parse_flags_summary_and_hours_priority():
    flags = schedule.parse_day_flags_from_text("周一营业；周二营业；周三营业；周四营业；周五营业；周六营业；周日不营业")
    assert flags == [1, 1, 1, 1, 1, 1, 0]
    assert schedule.legacy_text(flags) == "周一营业；周二营业；周三营业；周四营业；周五营业；周六营业；周日不营业"
    assert schedule.summarize(flags, "") == "周一至周六"
    assert schedule.summarize(flags, "周一至周六09:00-17:00") == "周一至周六 09:00-17:00"
    assert schedule._days_label([1] * 7) == "每天"
    assert schedule._days_label([0] * 7) == "暂不营业"
    assert schedule._days_label([1, 0, 1, 1, 0, 1, 0]) == "周一、周三、周四、周六"
    assert schedule.flags_known([None] * 7) is False
    assert schedule.normalize_flags(["1", "0", "true", "false", "", None, "休息"]) == [1, 0, 1, 0, None, None, 0]
    assert schedule.pick_official_hours({"opentime": " 周一至周六 09:00-17:00 ", "todayTime": "09:00-11:00"}) == "周一至周六 09:00-17:00"
    assert schedule.pick_official_hours({"opentime": "", "todayTime": "09:00-11:00 12:00-16:00"}) == "09:00-11:00 12:00-16:00"
    assert schedule.pick_official_hours({"opentime": "", "todayTime": "", "yytime": "00:00"}) == ""
    assert schedule.pick_official_hours({"opentime": "", "todayTime": "", "yytime": "08:00-18:00"}) == "08:00-18:00"
    assert schedule.format_hours_note("") == "官网暂未公布"


# ---------------------------------------------------------------- 景图解析与戳卡名称
def test_scenes_parse_delimiters_quantities_and_cards():
    stats = scenes.scene_stats("滕王阁、八一纪念馆/滕王阁，叶坪。沙洲坝;茨坪（2枚）|黄洋界*2")
    assert [s["name"] for s in stats["scenes"]] == ["滕王阁", "八一纪念馆", "叶坪", "沙洲坝", "茨坪", "黄洋界"]
    assert stats["count"] == 6 and stats["total"] == 9
    assert scenes.parse_scenes("   、，。 ; /  ") == []
    assert scenes.parse_scenes(None) == []
    cards = scenes.parse_cards(json.dumps({"滕王阁": "纪念戳卡·滕王阁"}, ensure_ascii=False))
    assert cards == {"滕王阁": "纪念戳卡·滕王阁"}
    assert scenes.parse_cards("not-json") == {}
    assert scenes.parse_cards("[]") == {}
    # 景图未变时自动保留旧卡名；改名的景图不再保留旧卡名；新景图可提交新卡名
    merged = scenes.merge_cards(
        scenes.dump_cards({"滕王阁": "旧卡名", "已删除景图": "某卡名"}),
        "滕王阁、八一纪念馆",
        {"滕王阁": "新卡名", "八一纪念馆": "八一起义纪念卡", "已删除景图": "某卡名"},
    )
    assert merged == {"滕王阁": "新卡名", "八一纪念馆": "八一起义纪念卡"}
    assert scenes.default_image_name(1, None) == "戳图 1"
    assert scenes.default_image_name(2, " 日戳  ") == "日戳"
    with_cards = scenes.scenes_with_cards("滕王阁、八一纪念馆", scenes.dump_cards({"滕王阁": "卡A"}))
    assert with_cards[0]["card_name"] == "卡A" and with_cards[1]["card_name"] == ""


# ---------------------------------------------------------------- 旧库无损升级
def _make_legacy_v3_db(path):
    path = str(path)
    db.migrate(path)
    conn = sqlite3.connect(path)
    for trigger in ("trg_img_meta_ai", "trg_img_meta_au", "trg_img_meta_ad"):
        conn.execute(f'DROP TRIGGER IF EXISTS "{trigger}"')
    # 还原为 v3.1 形态：没有新列，但有旧地图坐标列
    conn.execute("PRAGMA foreign_keys = OFF")
    for column in schedule.DAY_COLUMNS:
        conn.execute(f'ALTER TABLE "PostOfficeInformation" DROP COLUMN "{column}"')
    conn.execute('ALTER TABLE "PostOfficeInformation" DROP COLUMN "OpenHours"')
    conn.execute('ALTER TABLE "Postmark" DROP COLUMN "JingCards"')
    conn.execute('ALTER TABLE "Image" DROP COLUMN "Name"')
    conn.execute('ALTER TABLE "ImageMeta" DROP COLUMN "Name"')
    for column, ddl in (("Latitude", "REAL"), ("Longitude", "REAL"), ("GeoPrecision", "TEXT"), ("GeocodedAt", "TEXT")):
        conn.execute(f'ALTER TABLE "PostOfficeInformation" ADD COLUMN "{column}" {ddl}')
    conn.execute("DELETE FROM PostOfficeInformation")
    conn.execute("DELETE FROM Postmark")
    conn.execute("DELETE FROM Image")
    conn.execute("DELETE FROM ImageMeta")
    conn.execute(
        'INSERT INTO "PostOfficeInformation" ("Province","City","County","Sitename","Address","Time","Update_time",'
        '"UID","UpdatedAt","Favorite","Latitude","Longitude","GeoPrecision","GeocodedAt") '
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("江西省", "南昌市", "东湖区", "老公园邮政所", "花园角91号",
         "周一营业；周二营业；周三营业；周四营业；周五营业；周六营业；周日不营业",
         "2024-05-01", "legacy-office-uid-1", "2024-05-01T00:00:00.000Z", 1, 28.68, 115.89, "county", "2024-05-01"),
    )
    office_id = conn.execute("SELECT ID FROM PostOfficeInformation WHERE Sitename='老公园邮政所'").fetchone()[0]
    conn.execute(
        'INSERT INTO "PostOfficeInformation" ("Province","City","County","Sitename","Address","Time","Update_time",'
        '"UID","UpdatedAt","Favorite") VALUES (?,?,?,?,?,?,?,?,?,?)',
        ("浙江省", "杭州市", "西湖区", "老断桥邮政所", "断桥边", "周一至周五 09:00-17:00", "2024-05-02",
         "legacy-office-uid-2", "2024-05-02T00:00:00.000Z", 0),
    )
    conn.execute(
        'INSERT INTO "Postmark" ("PostOfficeID","Status_ri","Status_jing","Note","JingInformation","Update_time",'
        '"UID","UpdatedAt") VALUES (?,?,?,?,?,?,?,?)',
        (office_id, 1, 1, "老备注", "滕王阁、八一纪念馆", "2024-05-03", "legacy-pm-uid", "2024-05-03T00:00:00.000Z"),
    )
    conn.execute(
        'INSERT INTO "Image" ("PostOfficeID","img","UID","UpdatedAt","SHA256") VALUES (?,?,?,?,?)',
        (office_id, make_png((12, 34, 56)), "legacy-img-uid", "2024-05-03T00:00:00.000Z", None),
    )
    conn.execute("PRAGMA user_version = 3")
    conn.commit()
    conn.close()
    return path


def test_legacy_v3_database_upgrades_losslessly(tmp_path):
    path = _make_legacy_v3_db(tmp_path / "legacy_v3.db")
    report = db.migrate(path)
    assert report["schema_before"] == 3
    assert report["schedules"] == 2
    conn = db.connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        office = conn.execute('SELECT * FROM PostOfficeInformation WHERE UID = ?', ("legacy-office-uid-1",)).fetchone()
        # 原字段、旧地图列数据都保留
        assert office["Sitename"] == "老公园邮政所" and office["Address"] == "花园角91号"
        assert office["Favorite"] == 1 and office["Latitude"] == 28.68 and office["GeoPrecision"] == "county"
        assert office["UID"] == "legacy-office-uid-1"
        assert schedule.row_flags(office) == [1, 1, 1, 1, 1, 1, 0]
        # 自由文本营业时间进入 OpenHours，不丢原文
        free = conn.execute('SELECT * FROM PostOfficeInformation WHERE UID = ?', ("legacy-office-uid-2",)).fetchone()
        assert free["OpenHours"] == "周一至周五 09:00-17:00"
        assert schedule.row_flags(free) == [None] * 7
        assert free["Time"] == "周一至周五 09:00-17:00"
        # 跑戳、备注、景戳原文、图片内容保持原样
        pm = conn.execute('SELECT * FROM Postmark WHERE PostOfficeID = ?', (office["ID"],)).fetchone()
        assert pm["Note"] == "老备注" and pm["JingInformation"] == "滕王阁、八一纪念馆" and pm["Status_ri"] == 1
        assert (pm["JingCards"] or "") == ""
        img = conn.execute('SELECT * FROM Image WHERE UID = ?', ("legacy-img-uid",)).fetchone()
        assert bytes(img["img"]) == make_png((12, 34, 56))
        assert img["Name"] is None and img["SHA256"] == hashlib.sha256(make_png((12, 34, 56))).hexdigest()
        meta = conn.execute('SELECT * FROM ImageMeta WHERE UID = ?', ("legacy-img-uid",)).fetchone()
        assert meta["HasBlob"] == 1 and meta["Size"] == len(make_png((12, 34, 56)))
        assert conn.execute('SELECT COUNT(*) FROM PostOfficeInformation').fetchone()[0] == 2
        assert conn.execute('SELECT COUNT(*) FROM Image WHERE img IS NOT NULL').fetchone()[0] == 1
        # 迁移后仓储可以正常读取与写入新字段
        full = repo.get_office(conn, office["ID"])
        assert full["OpenMon"] == 1 and full["OpenSat"] == 1 and full["OpenSun"] == 0
        assert repo.rename_image(conn, img["ID"], "老日戳") is True
        assert conn.execute('SELECT Name FROM ImageMeta WHERE UID = ?', ("legacy-img-uid",)).fetchone()[0] == "老日戳"
    finally:
        conn.close()
    # 第二次迁移幂等，不重复回填、不改变数据
    report2 = db.migrate(path)
    assert report2["schema_before"] == db.SCHEMA_VERSION
    assert report2["schedules"] == 0 and report2["hashed"] == 0
    conn = db.connect(path)
    try:
        office = conn.execute('SELECT * FROM PostOfficeInformation WHERE UID = ?', ("legacy-office-uid-1",)).fetchone()
        assert schedule.row_flags(office) == [1, 1, 1, 1, 1, 1, 0]
        assert conn.execute('SELECT Name FROM Image WHERE UID = ?', ("legacy-img-uid",)).fetchone()[0] == "老日戳"
    finally:
        conn.close()


# ---------------------------------------------------------------- 应用更新
def _release(tag, assets, prerelease=False, draft=False, source="gitee", body="更新说明"):
    return {
        "source": source, "tag": tag, "version": tag, "name": tag, "notes": body,
        "published_at": "2026-12-25T00:00:00Z", "html_url": f"https://gitee.com/liujitong/StampAlbum/releases/tag/{tag}",
        "prerelease": prerelease, "draft": draft,
        "assets": [{"name": n, "url": f"https://example.com/{n}", "size": len(n) * 100} for n in assets],
    }


def test_app_updater_versions_assets_and_source_selection(monkeypatch):
    assert app_updater.parse_version("v3.2.0") == (3, 2, 0)
    assert app_updater.parse_version("release-3.10.2-beta") == (3, 10, 2)
    assert app_updater.parse_version("") == (0, 0, 0)
    assert app_updater.is_newer("v3.2.1", "3.2.0") is True
    assert app_updater.is_newer("v3.2.0", "3.2.0") is False
    assert app_updater.is_newer("v3.1.9", "3.2.0") is False
    assets = ["StampAlbum-3.2.1-Android.apk", "StampAlbum-3.2.1-debug.apk",
              "StampAlbum-3.2.1-PC.exe", "SHA256SUMS.txt"]
    assert app_updater.pick_asset(_release("v3.2.1", assets), "pc")["name"] == "StampAlbum-3.2.1-PC.exe"
    assert app_updater.pick_asset(_release("v3.2.1", assets), "android")["name"] == "StampAlbum-3.2.1-Android.apk"
    assert app_updater.pick_asset(_release("v3.2.1", ["StampAlbum-3.2.1-debug.apk"]), "android") is None
    assert app_updater.pick_checksum_asset(_release("v3.2.1", assets))["name"] == "SHA256SUMS.txt"
    assert app_updater.parse_checksum_text(
        "a" * 64 + "  StampAlbum-3.2.1-PC.exe\n" + "B" * 64 + " *other.apk\ninvalid\n"
    ) == {"StampAlbum-3.2.1-PC.exe": "a" * 64, "other.apk": "b" * 64}
    # GitHub 资产优先使用 API 地址（api.github.com 可达性更好），Gitee 保持原下载地址
    gh = app_updater.normalize_release({
        "tag_name": "v3.2.0",
        "assets": [{
            "name": "StampAlbum-3.2.0-PC.exe", "size": 12,
            "browser_download_url": "https://github.com/o/r/releases/download/v3.2.0/StampAlbum-3.2.0-PC.exe",
            "url": "https://api.github.com/repos/o/r/releases/assets/42",
        }],
    }, "github")
    assert gh["assets"][0]["url"] == "https://api.github.com/repos/o/r/releases/assets/42"
    assert app_updater._asset_headers(gh["assets"][0]["url"])["Accept"] == "application/octet-stream"
    assert "Accept" not in app_updater._asset_headers("https://gitee.com/x.exe")
    gy = app_updater.normalize_release({
        "tag_name": "v3.2.0",
        "assets": [{
            "name": "StampAlbum-3.2.0-PC.exe", "size": 12,
            "browser_download_url": "https://gitee.com/o/r/releases/download/v3.2.0/StampAlbum-3.2.0-PC.exe",
            "url": "https://gitee.com/api/v5/repos/o/r/releases/assets/42",
        }],
    }, "gitee")
    assert gy["assets"][0]["url"].startswith("https://gitee.com/o/r/")
    # Gitee API 限流时可以从发行版网页内嵌 JSON 回退解析
    embedded = json.dumps({"tag": {"name": "v3.2.0"}, "release": {
        "title": "邮戳集邮册 v3.2.0", "description": "说明", "created_at": "2026-12-25T21:54:04+08:00",
        "is_prerelease": False,
        "attach_files": [
            {"name": "StampAlbum-3.2.0-PC.exe", "cli_download_url": "https://gitee.com/liujitong/StampAlbum/releases/download/v3.2.0/StampAlbum-3.2.0-PC.exe"},
            {"name": "bad.exe", "cli_download_url": "http://insecure/x.exe"},
        ],
    }}, ensure_ascii=False)
    parsed = app_updater._parse_gitee_release_html("xx\"release\":" + embedded + "}</script>", "v3.2.0")
    assert parsed["version"] == "v3.2.0" and parsed["name"] == "邮戳集邮册 v3.2.0"
    assert [a["name"] for a in parsed["assets"]] == ["StampAlbum-3.2.0-PC.exe"]
    assert parsed["assets"][0]["url"].startswith("https://gitee.com/")

    releases = [
        _release("v3.1.0", ["StampAlbum-3.1.0-PC.exe", "StampAlbum-3.1.0-Android.apk"]),
        _release("v3.3.0", ["StampAlbum-3.3.0-PC.exe"], prerelease=True),
        _release("v3.4.0", ["StampAlbum-3.4.0-PC.exe"], draft=True),
        _release("v3.2.5", ["README.md"]),
        _release("v3.2.1", assets, source="github"),
        _release("v3.2.1", assets, source="gitee"),
        _release("v3.2.0", ["StampAlbum-3.2.0-PC.exe", "StampAlbum-3.2.0-Android.apk"]),
    ]
    monkeypatch.setattr(app_updater, "fetch_releases", lambda source="auto", timeout=8.0: (releases, []))
    result = app_updater.check_for_update("3.2.0", "auto", "pc")
    assert result["ok"] and result["available"]
    assert result["latest"]["version"] == "v3.2.1"
    # 同一版本同时存在于 Gitee 与 GitHub 时优先 Gitee（国内下载更快）
    assert result["latest"]["source"] == "gitee"
    assert result["asset"]["name"] == "StampAlbum-3.2.1-PC.exe"
    assert result["checksum_asset"]["name"] == "SHA256SUMS.txt"
    android = app_updater.check_for_update("3.2.0", "auto", "android")
    assert android["asset"]["name"] == "StampAlbum-3.2.1-Android.apk"
    none = app_updater.check_for_update("3.2.1", "auto", "pc")
    assert none["ok"] and not none["available"]

    monkeypatch.setattr(app_updater, "fetch_releases", lambda source="auto", timeout=8.0: ([], ["gitee: timeout", "github: timeout"]))
    failed = app_updater.check_for_update("3.2.0", "auto", "pc")
    assert failed["ok"] is False and not failed["available"] and "timeout" in failed["error"]
    # 更新源选择参数会原样传给抓取函数
    seen = []
    monkeypatch.setattr(app_updater, "fetch_releases",
                        lambda source="auto", timeout=8.0: (seen.append(source) or releases, []))
    app_updater.check_for_update("3.2.0", "gitee", "pc")
    app_updater.check_for_update("3.2.0", "github", "pc")
    assert seen == ["gitee", "github"]


class _FakeResp:
    def __init__(self, payload: bytes):
        self._payload = payload
        self.headers = {"Content-Length": str(len(payload))}
        self.status_code = 200

    @property
    def text(self):
        return self._payload.decode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def raise_for_status(self):
        return None

    def iter_content(self, chunk_size=131072):
        for i in range(0, len(self._payload), 4096):
            yield self._payload[i:i + 4096]


def test_app_updater_download_verify_progress_and_failure(tmp_path, monkeypatch):
    payload = b"MZ" + b"fake-installer" * 1000
    digest = hashlib.sha256(payload).hexdigest()
    info = {"asset": {"name": "StampAlbum-3.2.1-PC.exe", "url": "https://example.com/pc.exe", "size": len(payload)},
            "checksum_asset": {"name": "SHA256SUMS.txt", "url": "https://example.com/SHA256SUMS.txt"}}
    monkeypatch.setattr(app_updater.requests, "get", lambda *a, **k: _FakeResp(payload))
    checksum_text = f"{digest}  StampAlbum-3.2.1-PC.exe\n"
    monkeypatch.setattr(app_updater.requests, "get",
                        lambda url, **k: _FakeResp(checksum_text.encode()) if "SHA" in url else _FakeResp(payload))
    progress = []
    result = app_updater.download_update(info, tmp_path, progress=lambda d, t: progress.append((d, t)))
    assert result["path"].read_bytes() == payload
    assert result["verified"] is True and result["expected_sha256"] == digest
    assert progress and progress[-1] == (len(payload), len(payload))
    # 校验失败：抛错并清理下载文件
    bad_text = "0" * 64 + "  StampAlbum-3.2.1-PC.exe\n"
    monkeypatch.setattr(app_updater.requests, "get",
                        lambda url, **k: _FakeResp(bad_text.encode()) if "SHA" in url else _FakeResp(payload))
    with pytest.raises(ValueError, match="SHA-256"):
        app_updater.download_update(info, tmp_path)
    assert not (tmp_path / "StampAlbum-3.2.1-PC.exe.part").exists()
    # 非 HTTPS 拒绝
    with pytest.raises(ValueError, match="HTTPS"):
        app_updater.download_update({"asset": {"name": "x.exe", "url": "http://example.com/x.exe"}}, tmp_path)


def test_app_updater_apply_script_and_frozen_guard(tmp_path):
    new_exe = tmp_path / "new.exe"
    new_exe.write_bytes(b"x")
    target = tmp_path / "O'Brien" / "集邮管理系统.exe"
    script = app_updater.build_apply_script(new_exe, target, 4321, tmp_path)
    assert "Wait-Process -Id 4321" in script
    assert str(new_exe) in script
    assert "O''Brien" in script and "集邮管理系统.exe" in script
    assert "Copy-Item" in script and "Start-Process" in script
    with pytest.raises(RuntimeError):
        app_updater.prepare_apply_windows(new_exe, target, 1, tmp_path)


def test_updates_dir_is_inside_program_home(tmp_path):
    path = app_updater.updates_dir(tmp_path / "cache")
    assert path == tmp_path / "cache" / "updates" and path.is_dir()