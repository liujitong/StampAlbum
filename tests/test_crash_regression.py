"""v3.2.1 回归测试：数据库/官网更新完成后刷新不再抛异常，状态快照线程安全。"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from app import db, official
from app.config import load_settings
from app.ui import theme, widgets


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply_theme(app, {"theme": "light", "font_scale": 100})
    return app


@pytest.fixture()
def window(qapp, seeded_db, tmp_path):
    from app.ui.main_window import MainWindow
    settings = dict(load_settings(), theme="light", font_scale=100, lan_port=18877,
                    db_path=seeded_db, window_geometry="", auto_fill_enabled=False)
    win = MainWindow(seeded_db, settings)
    win.ctx.backups_dir = tmp_path / "backups"
    win.resize(1280, 820)
    win.show()
    qapp.processEvents()
    yield win
    win.ctx.stop_lan()
    win.close()
    qapp.processEvents()


def test_clear_layout_supports_flow_layout_and_nested_layouts(qapp):
    """qfluentwidgets FlowLayout.takeAt 返回 QWidget，清理函数必须兼容。"""
    from qfluentwidgets import FlowLayout

    container = QWidget()
    flow = FlowLayout(container, needAni=False)
    cards = [QWidget() for _ in range(5)]
    for card in cards:
        flow.addWidget(card)
    qapp.processEvents()
    assert flow.count() == 5
    widgets.clear_layout(flow)
    qapp.processEvents()
    assert flow.count() == 0
    widgets.clear_layout(flow)  # 幂等，不抛异常

    outer = QWidget()
    root = QVBoxLayout(outer)
    nested = QVBoxLayout()
    nested.addWidget(QWidget())
    nested.addWidget(QWidget())
    root.addLayout(nested)
    root.addWidget(QWidget())
    widgets.clear_layout(root)
    assert root.count() == 0


def test_data_changed_refresh_is_safe_and_idempotent(window, qapp, caplog):
    """连续多次数据变更刷新（工作台/成就/统计/同步/更新）不得抛异常或丢失成就墙。"""
    window.navigate("achievements")
    qapp.processEvents()
    wall_before = window.pages["achievements"].wall_flow.count()
    assert wall_before >= 60

    with caplog.at_level(logging.ERROR, logger="app.ui.widgets"):
        for _ in range(3):
            window.ctx.notify_data_changed()
            qapp.processEvents()

    errors = [r for r in caplog.records if "界面刷新失败" in r.getMessage()]
    assert not errors, [r.getMessage() for r in errors]
    assert window.pages["achievements"].wall_flow.count() == wall_before
    assert window.pages["dashboard"].ach_flow.count() >= 1


def test_update_completion_pipeline_refreshes_cleanly(window, qapp, seeded_db, monkeypatch, caplog):
    """模拟官网更新完成：后台线程结束 → 更新页轮询 → 下一轮事件循环刷新全部页面。"""
    from app.ui import update_page as update_page_module

    def fake_fetch(province, city="", county="", **kwargs):
        log = kwargs.get("log")
        if log:
            log("回归模拟抓取")
        return official.RegionFetch(
            items=[{
                "province": "江西省", "cities": "南昌市", "county": "东湖区", "sitename": "公园邮政所",
                "sitenameSuffix": "", "zipcode": "330000", "address": "回归测试地址", "flagjr": "是",
                "phone": "", "dayFlags": [1, 1, 1, 1, 1, 0, 0],
                "opentime": "周一至周五 09:00-17:00", "todayTime": "09:00-17:00", "yytime": "",
            }],
            total=1, pages=1,
        )

    monkeypatch.setattr(official, "fetch_region_result", fake_fetch)
    window.navigate("update")
    page = window.pages["update"]
    qapp.processEvents()

    changed = []
    window.ctx.data_changed.connect(lambda: changed.append(1))
    with caplog.at_level(logging.ERROR):
        started = window.ctx.update_controller.start(
            [{"province": "江西省", "city": "南昌市", "county": ""}],
            mode="smart", concurrency=1, dry_run=False,
        )
        assert started is True
        deadline = time.time() + 8
        while time.time() < deadline:
            qapp.processEvents()
            if changed and not window.ctx.update_controller.running:
                # 再跑几轮事件循环，确保 UI 收尾刷新完成
                for _ in range(5):
                    qapp.processEvents()
                    time.sleep(0.02)
                break
            time.sleep(0.03)

        state = window.ctx.update_controller.last_state()
        assert state["status"] == "done"
        assert state["done_jobs"] == 1
        assert changed, "更新完成后应发出 data_changed 通知"
        # 直接调用也不应抛异常
        window.pages["dashboard"].refresh()
        window.pages["achievements"].refresh()
        qapp.processEvents()

    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert not errors, [r.getMessage() for r in errors]
    assert window.pages["achievements"].wall_flow.count() >= 60
    assert window.pages["dashboard"].ach_flow.count() >= 1


def test_update_controller_snapshot_is_thread_safe(seeded_db, monkeypatch):
    """后台线程持续写日志/结果时，多线程并发读取快照并 JSON 序列化不得报错。"""
    from app.update_center import UpdateController

    def noisy_fetch(province, city="", county="", **kwargs):
        log = kwargs.get("log")
        for i in range(25):
            if log:
                log(f"并发日志 {i}")
            time.sleep(0.002)
        return official.RegionFetch(
            items=[{
                "province": province, "cities": "南昌市", "county": "东湖区",
                "sitename": f"{province}回归网点", "sitenameSuffix": "", "zipcode": "330000",
                "address": "线程安全测试", "flagjr": "是", "phone": "",
                "dayFlags": [1, 1, 1, 1, 1, 0, 0], "opentime": "", "todayTime": "", "yytime": "",
            }],
            total=1, pages=1,
        )

    monkeypatch.setattr(official, "fetch_region_result", noisy_fetch)
    controller = UpdateController(seeded_db)
    jobs = official.build_jobs(["江西省", "浙江省", "湖南省", "湖北省"])
    snapshots = []
    controller.add_listener(lambda s: snapshots.append(s))
    assert controller.start(jobs, mode="smart", concurrency=4) is True

    def reader():
        local = []
        while controller.running:
            snap = controller.snapshot()
            json.dumps(snap, ensure_ascii=False)
            local.append(snap.get("done_jobs", 0))
            time.sleep(0.001)
        return local

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = [f.result(timeout=15) for f in [pool.submit(reader) for _ in range(4)]]
    controller.wait(5)

    assert all(results)
    state = controller.last_state()
    assert state["status"] == "done" and state["done_jobs"] == 4
    # 监听器拿到的是历史快照，不应随后续进展被原地修改
    assert snapshots and snapshots[0] is not snapshots[-1]
    json.dumps(snapshots[0], ensure_ascii=False)