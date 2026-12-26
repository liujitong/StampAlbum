"""v3.2.5：港澳台清理、全国 31 省自动补齐与跨端同步过滤测试。"""
from __future__ import annotations

import json
from pathlib import Path

from app import db, lan, official, regions, repo, sync
from app.update_center import UpdateController
from conftest import make_png

EXCLUDED = ("台湾省", "香港特别行政区", "澳门特别行政区")


def _item(province: str, sitename: str | None = None, address: str = "官网地址") -> dict:
    return {
        "province": province, "cities": "测试市", "county": "测试区",
        "sitename": sitename or f"{province}测试网点", "sitenameSuffix": "",
        "zipcode": "100000", "address": address, "flagjr": "是", "phone": "010-12345678",
        "dayFlags": [1, 1, 1, 1, 1, 0, 0], "opentime": "周一至周五09:00-17:00",
        "todayTime": "09:00-17:00", "yytime": "00:00",
    }


def test_region_data_excludes_hk_mo_tw_and_pc_android_match():
    names = regions.province_names()
    assert len(names) == 31 and len(set(names)) == 31
    assert "北京市" in names and "新疆维吾尔自治区" in names
    for name in EXCLUDED:
        assert name not in names
        assert regions.is_excluded_province(name)
    assert regions.is_excluded_province("香港") and regions.is_excluded_province("澳门")
    assert not regions.is_excluded_province("台湾路街道")
    root = Path(__file__).resolve().parents[1]
    pc_data = json.loads((root / "pc" / "app" / "data" / "china_regions.json").read_text(encoding="utf-8"))
    android_data = json.loads((root / "android" / "app" / "src" / "main" / "assets" / "china_regions.json")
                              .read_text(encoding="utf-8"))
    assert pc_data == android_data and len(pc_data["provinces"]) == 31


def test_migrate_soft_deletes_excluded_provinces_and_keeps_normal(empty_db):
    conn = db.connect(empty_db)
    normal_id = repo.add_office(conn, "江西省", "南昌市", "东湖区", "正常邮政所")
    hk_id = repo.add_office(conn, "香港特别行政区", "香港", "", "香港邮政总局")
    repo.save_postmark(conn, hk_id, 1, "备注", 1, "景戳")
    image_id = repo.add_image(conn, hk_id, make_png())
    conn.close()

    report = db.migrate(empty_db)
    assert report["excluded_removed"] == 1
    conn = db.connect(empty_db)
    assert repo.get_office(conn, hk_id) is None
    assert repo.get_office(conn, normal_id) is not None
    assert conn.execute('SELECT DeletedAt FROM PostOfficeInformation WHERE ID=?', (hk_id,)).fetchone()[0]
    assert conn.execute('SELECT DeletedAt FROM Postmark WHERE PostOfficeID=?', (hk_id,)).fetchone()[0]
    img = conn.execute('SELECT DeletedAt, img FROM Image WHERE ID=?', (image_id,)).fetchone()
    assert img["DeletedAt"] and img["img"] is None
    meta = conn.execute(
        'SELECT DeletedAt, HasBlob FROM ImageMeta WHERE UID=(SELECT UID FROM Image WHERE ID=?)', (image_id,)
    ).fetchone()
    assert meta["DeletedAt"] and meta["HasBlob"] == 0
    assert repo.list_provinces(conn) == ["江西省"]
    conn.close()
    # 幂等：再次迁移不重复计数
    assert db.migrate(empty_db)["excluded_removed"] == 0


def test_needs_national_fill_fresh_partial_and_complete(empty_db):
    conn = db.connect(empty_db)
    needed, reason = official.needs_national_fill(conn)
    assert needed and "全新数据库" in reason
    assert len(official.coverage_missing_provinces(conn)) == 31

    for name in regions.province_names():
        repo.add_office(conn, name, "测试市", "测试区", f"{name}测试网点")
    needed, reason = official.needs_national_fill(conn)
    assert needed and "首次升级" in reason

    db.set_meta(conn, official.NATIONAL_FILL_META, "2026-12-26T00:00:00.000Z")
    conn.commit()
    assert official.needs_national_fill(conn) == (False, "")

    # 删除一个省的全部有效记录后，再次判定为数据不完整
    conn.execute(
        'UPDATE PostOfficeInformation SET DeletedAt=? WHERE Province=?',
        ("2026-12-26T00:00:00.000Z", "西藏自治区"),
    )
    conn.commit()
    needed, reason = official.needs_national_fill(conn)
    assert needed and "缺少 1 个省份" in reason and "西藏自治区" in reason
    conn.close()


def test_build_jobs_and_apply_skip_excluded(empty_db):
    jobs = official.build_jobs(include_all=True)
    assert len(jobs) == 31
    assert all(j["province"] not in EXCLUDED for j in jobs)
    scoped = official.build_jobs(list(EXCLUDED) + ["江西省", "香港"])
    assert [j["province"] for j in scoped] == ["江西省"]

    blocked = official.apply_items_to_db(empty_db, [_item("香港特别行政区")], mode="smart",
                                         scope_province="香港特别行政区")
    assert blocked["added"] == 0
    stats = official.apply_items_to_db(
        empty_db, [_item("香港特别行政区"), _item("江西省")], mode="smart",
        scope_province="江西省",
    )
    assert stats["total"] == 1 and stats["added"] == 1
    conn = db.connect(empty_db)
    assert conn.execute(
        'SELECT COUNT(*) FROM PostOfficeInformation WHERE Province LIKE "香港%"'
    ).fetchone()[0] == 0
    assert conn.execute(
        'SELECT COUNT(*) FROM PostOfficeInformation WHERE Province="江西省" AND DeletedAt IS NULL'
    ).fetchone()[0] == 1
    conn.close()


def test_fetch_excluded_province_skips_network():
    class BoomSession:
        def post(self, *args, **kwargs):  # noqa: D401
            raise AssertionError("港澳台不应发起官网请求")

    result = official.fetch_region_result("香港特别行政区", session=BoomSession())
    assert result.ok and result.items == [] and result.total == 0


def test_sync_and_lan_never_import_excluded_provinces(seeded_db, empty_db, tmp_path):
    conn = db.connect(seeded_db)
    repo.add_office(conn, "香港特别行政区", "香港", "", "香港邮政总局")
    conn.close()
    zip_path = tmp_path / "with_hk.zip"
    sync.export_zip(seeded_db, zip_path)
    report = sync.merge_zip(empty_db, zip_path)
    assert report["offices"]["added"] == 3
    conn = db.connect(empty_db)
    assert conn.execute(
        'SELECT COUNT(*) FROM PostOfficeInformation WHERE Province LIKE "香港%"'
    ).fetchone()[0] == 0
    conn.close()

    conn = db.connect(seeded_db)
    snap = lan.build_snapshot(conn)
    conn.close()
    assert all(
        not (not item.get("deleted_at") and regions.is_excluded_province(item.get("province")))
        for item in snap["offices"]
    )

    payload = {
        "device_id": "remote-old-device",
        "offices": [{
            "uid": "hk-incoming-uid", "province": "香港特别行政区", "city": "香港", "county": "",
            "sitename": "旧设备香港网点", "updated_at": "2099-01-01T00:00:00.000Z", "deleted_at": None,
        }],
        "postmarks": [], "images": [],
    }
    applied = lan.apply_payload(empty_db, payload, server_device="local-device")
    assert applied["offices"]["skipped"] == 1
    conn = db.connect(empty_db)
    assert conn.execute(
        'SELECT COUNT(*) FROM PostOfficeInformation WHERE Province LIKE "香港%"'
    ).fetchone()[0] == 0
    conn.close()


def test_auto_fill_controller_adds_all_provinces_without_overwriting(empty_db, monkeypatch):
    conn = db.connect(empty_db)
    existing_id = repo.add_office(conn, "江西省", "测试市", "测试区", "江西省测试网点")
    conn.execute('UPDATE PostOfficeInformation SET Address=?, Phone=? WHERE ID=?',
                 ("手工地址", "手工电话", existing_id))
    conn.commit()
    conn.close()

    def fake_fetch(province, cities="", county="", **kwargs):
        log = kwargs.get("log")
        if log:
            log("模拟抓取")
        return official.RegionFetch(
            items=[_item(province, address="官网地址")], total=1, pages=1,
        )

    monkeypatch.setattr(official, "fetch_region_result", fake_fetch)
    settings = {"auto_fill_enabled": True, "update_concurrency": 4}
    controller = UpdateController(empty_db)
    assert controller.maybe_run_auto_fill(settings) is True
    controller.wait(15)
    state = controller.last_state()
    assert state["status"] == "done" and state["auto_fill"] is True and state["mode"] == "add"
    assert state["total_jobs"] == 31 and state["failed"] == 0
    assert state["added"] == 30 and state["unchanged"] == 1
    assert "自动补齐" in state["logs"][0]

    conn = db.connect(empty_db)
    assert db.get_meta(conn, official.NATIONAL_FILL_META)
    assert len(repo.list_provinces(conn)) == 31
    assert official.needs_national_fill(conn) == (False, "")
    row = conn.execute('SELECT Address, Phone, OpenMon, OpenHours FROM PostOfficeInformation WHERE ID=?',
                       (existing_id,)).fetchone()
    assert row["Address"] == "手工地址" and row["Phone"] == "手工电话"
    # 仅新增模式不改写已有记录（包括未知的营业时间）
    assert row["OpenMon"] is None and (row["OpenHours"] or "") == ""
    conn.close()
    assert controller.maybe_run_auto_fill(settings) is False


def test_auto_fill_failure_does_not_mark_complete_and_can_retry(tmp_path, monkeypatch):
    path = str(tmp_path / "partial.db")
    db.migrate(path)

    def failing_fetch(province, cities="", county="", **kwargs):
        if province == "新疆维吾尔自治区":
            return official.RegionFetch(ok=False, error="离线")
        return official.RegionFetch(items=[_item(province)], total=1, pages=1)

    monkeypatch.setattr(official, "fetch_region_result", failing_fetch)
    settings = {"auto_fill_enabled": True, "update_concurrency": 4}
    controller = UpdateController(path)
    assert controller.maybe_run_auto_fill(settings) is True
    # 冷却期内不会重复启动
    assert controller.maybe_run_auto_fill(settings) is False
    controller.wait(15)
    state = controller.last_state()
    assert state["auto_fill"] is True and state["status"] == "done" and state["failed"] == 1
    conn = db.connect(path)
    assert not db.get_meta(conn, official.NATIONAL_FILL_META)
    needed, _ = official.needs_national_fill(conn)
    assert needed
    conn.close()

    # 新控制器（模拟下次启动）自动重试，这次全部成功
    monkeypatch.setattr(official, "fetch_region_result", lambda *a, **k: official.RegionFetch(
        items=[_item(k.get("province") or a[0])], total=1, pages=1,
    ))
    retry = UpdateController(path)
    assert retry.maybe_run_auto_fill(settings) is True
    retry.wait(15)
    state = retry.last_state()
    assert state["failed"] == 0
    conn = db.connect(path)
    assert db.get_meta(conn, official.NATIONAL_FILL_META)
    conn.close()