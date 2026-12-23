"""PC 界面离屏冒烟测试：8 个页面可实例化、可导航，关键交互不崩溃。"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app import db, geo, repo
from app.config import load_settings
from app.ui import theme


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply_theme(app, {"theme": "light", "font_scale": 100})
    return app


@pytest.fixture()
def window(qapp, seeded_db, tmp_path):
    from app.ui.main_window import MainWindow
    settings = dict(load_settings(), theme="light", font_scale=100, lan_port=18876,
                    db_path=seeded_db, window_geometry="")
    win = MainWindow(seeded_db, settings)
    win.ctx.backups_dir = tmp_path / "backups"
    win.resize(1280, 820)
    win.show()
    qapp.processEvents()
    yield win
    win.ctx.stop_lan()
    win.close()
    qapp.processEvents()


def test_all_pages_navigate_and_render(window, qapp):
    for key in ["dashboard", "offices", "map", "stats", "achievements", "gallery", "sync", "update", "settings"]:
        window.navigate(key)
        qapp.processEvents()
        assert window.stackedWidget.currentWidget() is window.pages[key]
        pixmap = window.grab()
        assert not pixmap.isNull()
    assert window.pages["dashboard"].ring._value >= 0


def test_offices_detail_favorite_edit_and_add(window, qapp, seeded_db):
    page = window.pages["offices"]
    window.navigate("offices")
    qapp.processEvents()
    assert page.table.rowCount() == 3
    page.table.selectRow(0)
    qapp.processEvents()
    assert page.current_id is not None
    page._toggle_favorite()
    conn = db.connect(seeded_db)
    assert repo.set_favorite(conn, page.current_id, True) is True
    conn.close()
    page.refresh()
    qapp.processEvents()
    # 搜索
    page.search_edit.setText("断桥")
    page._search_timer.stop()
    page._reset_and_query()
    qapp.processEvents()
    assert page.table.rowCount() == 1
    # 新增对话框数据校验
    from app.ui.dialogs import AddOfficeDialog
    dialog = AddOfficeDialog(page, "江西省", "南昌市", "东湖区")
    dialog.name_edit.setText("测试新网点")
    dialog._validate()
    assert dialog.result() == dialog.DialogCode.Accepted
    assert dialog.data()[3] == "测试新网点"


def test_map_geocode_markers_and_focus(window, qapp, seeded_db):
    window.navigate("map")
    page = window.pages["map"]
    geo.batch_geocode(seeded_db, only_missing=True)
    window.ctx.notify_data_changed()
    qapp.processEvents()
    page.reload_markers()
    qapp.processEvents()
    assert len(page.map_widget.markers) == 3
    page.map_widget.fit_markers()
    widget = page.map_widget
    # 屏幕坐标与经纬度互转一致
    sx, sy = widget._screen_of(115.89, 28.68)
    lng, lat = widget._lnglat_of(sx, sy)
    assert abs(lng - 115.89) < 0.01 and abs(lat - 28.68) < 0.01
    office = page.map_widget.markers[0]["id"]
    page.focus_office(office)
    qapp.processEvents()
    assert page.selected_id == office
    assert page.selected_card.isVisible() or page.selected_card.isVisibleTo(page)
    page.map_widget.zoom_by(1)
    page.map_widget.zoom_by(-1)


def test_stats_and_gallery(window, qapp):
    window.navigate("stats")
    qapp.processEvents()
    stats = window.pages["stats"]
    assert stats.table.rowCount() >= 1
    assert len(stats.province_bars._rows) >= 1
    assert stats.month_bars._months
    assert len(stats.heatmap._days) % 7 == 0
    window.navigate("achievements")
    qapp.processEvents()
    ach = window.pages["achievements"]
    assert ach._summary["total"] >= 60
    assert ach.wall_flow.count() >= 60
    stats.pivot.setCurrentItem("未集统计") if hasattr(stats.pivot, "setCurrentItem") else None
    qapp.processEvents()
    window.navigate("gallery")
    qapp.processEvents()
    gallery = window.pages["gallery"]
    assert gallery._total == 1 and len(gallery._cards) == 1
    gallery.search_edit.setText("不存在")
    gallery._reset()
    qapp.processEvents()
    assert len(gallery._cards) == 0


def test_sync_page_lan_toggle_and_tabs(window, qapp):
    window.navigate("sync")
    page = window.pages["sync"]
    qapp.processEvents()
    page.segment.setCurrentItem("lan")
    qapp.processEvents()
    assert page.stack.currentIndex() == 1
    page.lan_switch.setChecked(True)
    qapp.processEvents()
    assert window.ctx.lan_server is not None and window.ctx.lan_server.running
    assert page.pin_label.text().replace(" ", "") == window.ctx.lan_server.pin
    assert page.addr_combo.count() >= 1
    page._rotate_pin()
    qapp.processEvents()
    payload = page._qr_payload()
    assert payload.startswith("stampalbum://pair?") and window.ctx.lan_server.pin in payload
    page.lan_switch.setChecked(False)
    qapp.processEvents()
    assert window.ctx.lan_server is None
    page.segment.setCurrentItem("package")
    qapp.processEvents()
    assert page.stack.currentIndex() == 0


def test_update_page_tree_selection_and_schedule(window, qapp):
    window.navigate("update")
    page = window.pages["update"]
    qapp.processEvents()
    assert page.tree.topLevelItemCount() >= 34
    page._clear_all()
    assert page.collect_jobs() == []
    page._select_imported()
    jobs = page.collect_jobs()
    assert len(jobs) == 2 and {j["province"] for j in jobs} == {"江西省", "浙江省"}
    # 勾选单个城市（先清空再勾江西第一项）
    page._clear_all()
    for index in range(page.tree.topLevelItemCount()):
        top = page.tree.topLevelItem(index)
        if top.data(0, 0x0100) == "江西省":
            for c_index in range(top.childCount()):
                child = top.child(c_index)
                if child.data(0, 0x0100) == "南昌市":
                    child.setCheckState(0, __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.CheckState.Checked)
                    break
    jobs = page.collect_jobs()
    assert any(j["province"] == "江西省" and j["city"] == "南昌市" for j in jobs)
    page.pivot if hasattr(page, "pivot") else None
    page.mode_combo.setCurrentIndex(0)
    assert page.ctx.settings["update_mode"] == "add"
    page.conc_spin.setValue(6)
    assert page.ctx.settings["update_concurrency"] == 6
    page.auto_switch.setChecked(True)
    page.day_spin.setValue(20)
    assert page.ctx.settings["auto_update_enabled"] is True and page.ctx.settings["auto_update_day"] == 20
    page.auto_switch.setChecked(False)
    page._poll()


def test_settings_theme_and_save_key(window, qapp):
    window.navigate("settings")
    page = window.pages["settings"]
    qapp.processEvents()
    page.key_edit.setText("test-key-123")
    page._save_key()
    assert window.ctx.settings["amap_key"] == "test-key-123"
    assert page.key_status.text() == "已配置"
    page.theme_combo.setCurrentIndex(1)
    qapp.processEvents()
    assert window.ctx.settings["theme"] == "dark"
    assert theme.isDarkTheme()
    page.theme_combo.setCurrentIndex(0)
    qapp.processEvents()
    assert window.ctx.settings["theme"] == "light"
    page.font_combo.setCurrentIndex(2)
    qapp.processEvents()
    assert window.ctx.settings["font_scale"] == 115
    page.font_combo.setCurrentIndex(0)
    # 体检与备份
    page._backup_now()
    qapp.processEvents()
    page._check_db()
    assert "体检通过" in page.data_status.text()


def test_dialog_helpers(qapp):
    from app.ui import dialogs
    pixmap = dialogs.make_qr_pixmap("stampalbum://pair?host=127.0.0.1&port=8765&pin=123456")
    assert pixmap is None or not pixmap.isNull()