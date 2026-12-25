"""官网接口解析、更新引擎与月度调度测试（网络请求全部本地模拟）。"""
from __future__ import annotations

import sqlite3
import threading
import time
from datetime import datetime

import pytest

from app import db, official, repo
from app.update_center import UpdateController


def _item(province, city, county, sitename, address="地址A", phone="123", suffix="", flags=None,
          zipcode="330000", opentime="周一至周六09:00-17:00", today_time="09:00-17:00", yytime="00:00"):
    return {
        "province": province, "cities": city, "county": county, "sitename": sitename,
        "sitenameSuffix": suffix, "zipcode": zipcode, "address": address, "flagjr": "是",
        "phone": phone, "dayFlags": flags if flags is not None else [1, 1, 1, 1, 1, 1, 0],
        "opentime": opentime, "todayTime": today_time, "yytime": yytime,
    }


def test_official_fields_mapping():
    fields = official.official_fields(_item("江西省", "南昌市", "东湖区", "公园邮政所"))
    assert fields["city"] == "南昌市" and fields["flagjr"] == "是" and fields["zipcode"] == "330000"
    assert fields["open_flags"] == [1, 1, 1, 1, 1, 1, 0]
    assert fields["open_hours"] == "周一至周六09:00-17:00"
    assert fields["time"] == "周一至周六 09:00-17:00"
    # opentime 为空时回退 todayTime；再空时忽略无意义的 00:00
    fallback = official.official_fields(_item("江西省", "南昌市", "东湖区", "公园邮政所", opentime="",
                                              today_time="09:00-11:00 12:00-16:00"))
    assert fallback["open_hours"] == "09:00-11:00 12:00-16:00"
    no_hours = official.official_fields(_item("江西省", "南昌市", "东湖区", "公园邮政所", opentime="",
                                              today_time="", yytime="00:00"))
    assert no_hours["open_hours"] == ""
    unknown_item = _item("江西省", "南昌市", "东湖区", "公园邮政所", opentime="", today_time="")
    unknown_item["dayFlags"] = None
    unknown = official.official_fields(unknown_item)
    assert unknown["open_flags"] == [None] * 7 and unknown["time"] == "未知"
    assert official.generate_business_hours([1] * 7).count("营业") == 7
    assert official.generate_business_hours(None) == "未知"


class FakeSession:
    def __init__(self, pages, fail_times=0):
        self.pages = pages
        self.calls = 0
        self.fail_times = fail_times

    def post(self, url, data=None, headers=None, timeout=None):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError("temporary network error")
        page = int(data.get("page", 1))
        items = self.pages.get(page, [])
        return FakeResponse({"code": 0, "success": True, "total": sum(len(v) for v in self.pages.values()),
                             "list": items})


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status
        self.encoding = "utf-8"

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def test_fetch_region_pagination_and_retry(monkeypatch):
    pages = {1: [_item("江西省", "南昌市", "东湖区", f"网点{i}") for i in range(100)],
             2: [_item("江西省", "南昌市", "东湖区", f"网点{100 + i}") for i in range(50)]}
    session = FakeSession(pages, fail_times=1)
    result = official.fetch_region_result("江西省", "南昌市", "", size=100, session=session,
                                          retries=2, backoff=0.0)
    assert result.ok and result.total == 150 and len(result.items) == 150 and result.pages == 2
    assert session.calls == 3  # 第一次失败 + 两页成功

    bad = FakeSession({}, fail_times=10)
    failed = official.fetch_region_result("江西省", session=bad, retries=1, backoff=0.0)
    assert failed.ok is False and "请求失败" in failed.error

    empty = official.fetch_region_result("西藏自治区", session=FakeSession({}, fail_times=0))
    assert empty.ok and empty.total == 0 and empty.items == []


def test_apply_items_modes_and_dry_run(seeded_db):
    # 预置一个与官网同键但地址不同的网点
    items = [
        _item("江西省", "南昌市", "东湖区", "公园邮政所", address="新地址1号", phone="999"),
        _item("江西省", "南昌市", "东湖区", "新网点邮政所", address="新街2号"),
    ]
    conn = db.connect(seeded_db)
    before = repo.database_counts(conn)["offices"]
    conn.execute('UPDATE PostOfficeInformation SET Address = ?, Phone = ? WHERE Sitename = ?',
                 ("花园角91号", "123", "公园邮政所"))
    conn.commit()
    conn.close()

    # add：只补新，不改旧
    stats = official.apply_items_to_db(seeded_db, items, mode="add", scope_province="江西省",
                                       scope_city="南昌市", scope_county="东湖区")
    assert stats["added"] == 1 and stats["updated"] == 0
    conn = db.connect(seeded_db)
    assert repo.database_counts(conn)["offices"] == before + 1
    assert conn.execute('SELECT Address FROM PostOfficeInformation WHERE Sitename = ?',
                        ("公园邮政所",)).fetchone()[0] == "花园角91号"
    conn.close()

    # dry run 不落库
    stats = official.apply_items_to_db(seeded_db, [_item("江西省", "南昌市", "东湖区", "干跑邮政所")],
                                       mode="smart", dry_run=True, scope_province="江西省",
                                       scope_city="南昌市", scope_county="东湖区")
    assert stats["added"] == 1
    conn = db.connect(seeded_db)
    assert conn.execute('SELECT COUNT(*) FROM PostOfficeInformation WHERE Sitename = ?',
                        ("干跑邮政所",)).fetchone()[0] == 0
    conn.close()

    # smart：更新字段
    stats = official.apply_items_to_db(seeded_db, items, mode="smart", scope_province="江西省",
                                       scope_city="南昌市", scope_county="东湖区")
    assert stats["updated"] == 1 and stats["added"] == 0 and stats["unchanged"] == 1
    conn = db.connect(seeded_db)
    row = conn.execute('SELECT Address, Phone, OpenMon, OpenSat, OpenSun, OpenHours FROM PostOfficeInformation WHERE Sitename = ?',
                       ("公园邮政所",)).fetchone()
    assert row["Address"] == "新地址1号" and row["Phone"] == "999"
    assert row["OpenMon"] == 1 and row["OpenSat"] == 1 and row["OpenSun"] == 0
    assert row["OpenHours"] == "周一至周六09:00-17:00"
    conn.close()

    # 第二次相同数据：全部未变
    stats = official.apply_items_to_db(seeded_db, items, mode="smart", scope_province="江西省",
                                       scope_city="南昌市", scope_county="东湖区")
    assert stats["updated"] == 0 and stats["unchanged"] == 2

    # 官网某次返回营业时间为空时，不覆盖已保存的营业时间
    cleared = [_item("江西省", "南昌市", "东湖区", "公园邮政所", address="新地址1号", phone="999",
                     opentime="", today_time="", yytime="00:00")]
    official.apply_items_to_db(seeded_db, cleared, mode="smart", scope_province="江西省",
                               scope_city="南昌市", scope_county="东湖区")
    conn = db.connect(seeded_db)
    assert conn.execute('SELECT OpenHours FROM PostOfficeInformation WHERE Sitename = ?',
                        ("公园邮政所",)).fetchone()[0] == "周一至周六09:00-17:00"
    conn.close()

    # full：本次返回中没有的网点标记疑似撤销（不删除）
    stats = official.apply_items_to_db(seeded_db, items, mode="full", scope_province="江西省",
                                       scope_city="南昌市", scope_county="")
    assert stats["missing"] == 1  # 西湖邮政所（本次抓取范围南昌市，未返回）
    conn = db.connect(seeded_db)
    marked = conn.execute(
        "SELECT COUNT(*) FROM PostOfficeInformation WHERE SiteSuffix LIKE ? AND DeletedAt IS NULL",
        (f"%{official.MISSING_MARK}%",)).fetchone()[0]
    assert marked == stats["missing"]
    # 再次 full 不重复累加标记
    stats2 = official.apply_items_to_db(seeded_db, items, mode="full", scope_province="江西省",
                                        scope_city="南昌市", scope_county="")
    assert stats2["missing"] == 0
    conn.close()

    # 空结果不触发任何写入
    assert official.apply_items_to_db(seeded_db, [], mode="full", scope_province="江西省")["missing"] == 0


def test_run_update_job_concurrent_background(seeded_db, monkeypatch):
    calls = []

    def fake_fetch(province, city="", county="", **kwargs):
        calls.append((province, city))
        log = kwargs.get("log")
        if log:
            log("模拟抓取")
        if province == "江西省":
            return official.RegionFetch(
                items=[_item("江西省", "南昌市", "东湖区", "公园邮政所", address="并发更新地址"),
                       _item("江西省", "南昌市", "东湖区", "并发新增邮政所")],
                total=2, pages=1)
        return official.RegionFetch(items=[], total=0, pages=0, ok=False, error="模拟故障")

    monkeypatch.setattr(official, "fetch_region_result", fake_fetch)
    jobs = [{"province": "江西省", "city": "南昌市", "county": ""},
            {"province": "湖南省", "city": "长沙市", "county": ""}]
    progress = []
    state = official.run_update_job(seeded_db, jobs, mode="smart", concurrency=2,
                                    on_change=lambda s: progress.append(dict(s)))
    assert state["status"] == "done"
    assert state["done_jobs"] == 2 and state["failed"] == 1
    assert state["added"] >= 1 and state["updated"] >= 1
    assert state["fetched"] == 2 and len(state["results"]) == 2
    assert len(calls) == 2 and progress
    # 状态与历史已持久化
    conn = db.connect(seeded_db)
    assert db.get_meta(conn, "update_job")
    assert official.update_history(conn)[0]["id"] == state["id"]
    assert conn.execute('SELECT Address FROM PostOfficeInformation WHERE Sitename = ?',
                        ("公园邮政所",)).fetchone()[0] == "并发更新地址"
    conn.close()

    # 恢复中断状态
    conn = db.connect(seeded_db)
    stale = db.get_meta(conn, "update_job")
    import json
    data = json.loads(stale)
    data["status"] = "running"
    db.set_meta(conn, "update_job", json.dumps(data, ensure_ascii=False))
    conn.commit()
    official.recover_stale_state(conn)
    assert json.loads(db.get_meta(conn, "update_job"))["status"] == "interrupted"
    conn.close()


def test_update_controller_background_and_stop(seeded_db, monkeypatch):
    started = threading.Event()

    def slow_fetch(province, city="", county="", **kwargs):
        started.set()
        time.sleep(0.3)
        return official.RegionFetch(items=[_item(province, "南昌市", "东湖区", "控制器网点")], total=1, pages=1)

    monkeypatch.setattr(official, "fetch_region_result", slow_fetch)
    controller = UpdateController(seeded_db)
    jobs = official.build_jobs(["江西省", "浙江省"])
    assert controller.start(jobs, mode="add", concurrency=2) is True
    assert controller.start(jobs) is False  # 不允许重复启动
    assert started.wait(2)
    controller.stop()
    controller.wait(5)
    state = controller.last_state()
    assert state["status"] in ("stopped", "done")
    assert state["done_jobs"] >= 1
    assert controller.history()


def test_schedule_helpers():
    settings = {"auto_update_enabled": True, "auto_update_day": 15, "auto_update_hour": 3}
    now = datetime(2026, 12, 10, 8, 0)
    status = official.schedule_status(settings, "", now=now)
    assert status["due"] is False and status["next_run"].startswith("2026-12-15T03:00")

    now = datetime(2026, 12, 15, 4, 0)
    status = official.schedule_status(settings, "", now=now)
    assert status["due"] is True

    status = official.schedule_status(settings, "2026-12-15", now=now)
    assert status["due"] is False and status["executed_this_month"] is True
    assert status["next_run"].startswith("2027-01-15T03:00")

    # 1 月 31 日设置、2 月自动收敛到月末
    status = official.schedule_status({"auto_update_enabled": True, "auto_update_day": 31, "auto_update_hour": 3},
                                      "2026-01-31", now=datetime(2026, 2, 1, 4, 0))
    assert status["next_run"].startswith("2026-02-28T03:00")
    assert official.schedule_status({"auto_update_enabled": False}, "", now=now)["due"] is False


def test_maybe_run_scheduled(seeded_db, monkeypatch):
    import json
    started_jobs = {}

    def fake_run(db_path, jobs, **kwargs):
        started_jobs["jobs"] = jobs
        return {"status": "done", "total_jobs": len(jobs), "done_jobs": len(jobs)}

    monkeypatch.setattr(official, "run_update_job", fake_run)
    controller = UpdateController(seeded_db)
    settings = {"auto_update_enabled": True, "auto_update_day": 1, "auto_update_hour": 0,
                "auto_update_scope": "imported", "update_mode": "smart", "update_concurrency": 4}
    assert controller.maybe_run_scheduled(settings, now=datetime(2026, 12, 23, 10, 0)) is True
    controller.wait(5)
    assert len(started_jobs["jobs"]) == 2  # 已导入的江西省、浙江省
    conn = db.connect(seeded_db)
    assert db.get_meta(conn, "auto_update_last") == "2026-12-23"
    conn.close()
    # 同月不会重复触发
    assert controller.maybe_run_scheduled(settings, now=datetime(2026, 12, 24, 10, 0)) is False


def test_build_jobs():
    jobs = official.build_jobs(["江西省", "浙江省", "江西省"])
    assert [j["province"] for j in jobs] == ["江西省", "浙江省"]
    all_jobs = official.build_jobs(include_all=True)
    assert len(all_jobs) == 34 and all(j["city"] == "" for j in all_jobs)