"""PC 界面离屏冒烟测试：8 个页面可实例化、可导航，关键交互不崩溃。"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app import db, repo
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


def test_all_pages_navigate_and_render(window, qapp):
    for key in ["dashboard", "offices", "stats", "achievements", "gallery", "sync", "update", "settings"]:
        window.navigate(key)
        qapp.processEvents()
        assert window.stackedWidget.currentWidget() is window.pages[key]
        pixmap = window.grab()
        assert not pixmap.isNull()
    assert window.pages["dashboard"].ring._value >= 0
    assert "map" not in window.pages
    assert len(window._key_order) == 8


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


def test_week_schedule_scene_editor_and_rename(window, qapp, seeded_db):
    from PySide6.QtWidgets import QFrame
    from app import scenes
    from app.ui.offices_page import DayToggle, OfficeEditDialog, SceneEditor, WeekScheduleBar
    window.navigate("offices")
    page = window.pages["offices"]
    qapp.processEvents()
    page.table.selectRow(0)
    qapp.processEvents()
    assert page.current_id is not None
    conn = db.connect(seeded_db)
    office = repo.get_office(conn, page.current_id)
    conn.close()
    # 周一到周日 7 个色块，未知/休息/营业三态提示
    bar = WeekScheduleBar([1, 0, None, 1, 1, 1, 0], "周一至周六 09:00-17:00")
    blocks = bar.findChildren(QFrame, "DayScheduleBox")
    assert len(blocks) == 7
    tips = [b.toolTip() for b in blocks]
    assert "周一：营业" in tips[0] and "周二：休息" in tips[1] and "周三：未知" in tips[2]
    assert "周四：营业" in tips[3] and "周日：休息" in tips[6]
    # 编辑弹窗：7 个开关可循环切换、营业时间可填写
    dialog = OfficeEditDialog(office)
    assert len(dialog.day_toggles) == 7
    toggle = DayToggle("周一", None)
    assert "未知" in toggle.text()
    toggle._cycle(); assert toggle.flag == 1 and "营业" in toggle.text()
    toggle._cycle(); assert toggle.flag == 0 and "休息" in toggle.text()
    for i, item in enumerate(dialog.day_toggles):
        item.flag = 1 if i < 6 else 0
    dialog.hours_edit.setText("09:00-17:00")
    assert dialog.open_days() == [1, 1, 1, 1, 1, 1, 0]
    assert dialog.values()[-1] == "周一至周六 09:00-17:00"
    # v3.2.3：风景戳/文化日戳改为手动添加/删除 + 选择对应戳卡图片，无景戳置灰禁用
    from app.ui.offices_page import ImagePickerDialog
    conn = db.connect(seeded_db)
    first_img = repo.list_images(conn, page.current_id)[0]
    conn.close()
    image_uid = first_img["UID"]
    img_list = [{"uid": image_uid, "name": "日戳·首枚", "data": bytes(first_img["img"])}]
    editor = SceneEditor([], img_list)
    assert "风景戳/文化日戳" not in editor.count_label.text()
    assert editor.empty_label.isVisibleTo(editor)
    assert editor.add_button.isEnabled()
    editor.add_entry()
    editor.add_entry()
    qapp.processEvents()
    assert len(editor._entries) == 2
    assert editor.entries() == []  # 空行不落库
    editor._row_widgets[0]["name_edit"].setText("朱德旧居")
    editor.set_entry_image(0, image_uid)
    assert editor.entries() == [{"name": "朱德旧居", "image": image_uid, "legacy": "", "qty": 1}]
    assert "日戳·首枚" in editor._row_widgets[0]["picker_btn"].text()
    editor.add_entry()
    editor._row_widgets[1]["name_edit"].setText("佑民寺")
    editor.add_entry()
    editor._row_widgets[2]["name_edit"].setText("待删除")
    assert len(editor.entries()) == 3
    editor.remove_entry(2)
    assert [e["name"] for e in editor.entries()] == ["朱德旧居", "佑民寺"]
    # 图片选择弹窗展示本局图片缩略图与名称
    picker = ImagePickerDialog(img_list, image_uid, "朱德旧居")
    assert any("日戳·首枚" in b.text() for b in picker.findChildren(type(editor.add_button)))
    picker.close()
    # 本局无景戳：置灰并禁止添加/删除/修改
    editor.set_disabled(True)
    qapp.processEvents()
    assert editor.is_disabled() and not editor.add_button.isEnabled()
    before = editor.entries()
    editor.add_entry()
    editor.remove_entry(0)
    editor.set_entry_image(0, "")
    editor._on_name_changed(0, "不应生效")
    assert not editor._row_widgets[0]["name_edit"].isEnabled()
    assert editor.entries() == before
    editor.set_disabled(False)
    assert editor.add_button.isEnabled()
    # 保存跑戳记录：JingInformation 回写名称、JingCards 存结构化条目和图片 UID
    from PySide6.QtWidgets import QCheckBox, QLineEdit as QtLineEdit
    from qfluentwidgets import ComboBox, LineEdit
    ri_box = QCheckBox()
    ri_box.setChecked(True)
    jing_combo = ComboBox()
    jing_combo.addItems(["未收集", "已收集", "本局无景戳"])
    jing_combo.setCurrentIndex(1)
    note_edit = LineEdit()
    note_edit.setText("测试备注")
    page._save_postmark(ri_box, jing_combo, note_edit, office=office, scene_editor=editor)
    conn = db.connect(seeded_db)
    saved = repo.get_office(conn, page.current_id)
    conn.close()
    assert saved["JingInformation"] == "朱德旧居、佑民寺"
    saved_entries = scenes.load_entries(saved["JingInformation"], saved["JingCards"])
    assert [(e["name"], e["image"]) for e in saved_entries] == [("朱德旧居", image_uid), ("佑民寺", "")]
    # 图片改名（直接走仓储并刷新画廊）
    conn = db.connect(seeded_db)
    img = repo.list_images(conn, page.current_id)[0]
    assert repo.rename_image(conn, img["ID"], "日戳·首枚") is True
    conn.close()
    window.navigate("gallery")
    qapp.processEvents()
    gallery = window.pages["gallery"]
    assert gallery._total == 1
    gallery.search_edit.setText("日戳·首枚")
    gallery._reset()
    qapp.processEvents()
    assert gallery._total == 1
    gallery.search_edit.setText("不存在")
    gallery._reset()
    qapp.processEvents()
    assert gallery._total == 0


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
    assert page.tree.topLevelItemCount() == 31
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


def test_settings_theme_update_source_and_data(window, qapp):
    window.navigate("settings")
    page = window.pages["settings"]
    qapp.processEvents()
    # 地图设置已彻底移除，更新源可切换
    assert not hasattr(page, "key_edit") and not hasattr(page, "map_style_combo")
    assert "amap_key" not in window.ctx.settings and "map_style" not in window.ctx.settings
    page.update_source_combo.setCurrentIndex(2)
    qapp.processEvents()
    assert window.ctx.settings["app_update_source"] == "github"
    page.update_source_combo.setCurrentIndex(1)
    qapp.processEvents()
    assert window.ctx.settings["app_update_source"] == "gitee"
    page.auto_check_update.setChecked(False)
    assert window.ctx.settings["app_auto_check"] is False
    page.auto_check_update.setChecked(True)
    assert window.ctx.settings["app_auto_check"] is True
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


def test_native_controls_follow_app_theme_and_detail_layout(window, qapp):
    """回归：系统深色时应用浅色界面，原生表格/树/日志不能变黑；详情栏不横向截断。"""
    from PySide6.QtGui import QColor, QPalette

    try:
        theme.apply_theme(qapp, {"theme": "light", "font_scale": 100})
        pal = theme.palette()
        assert qapp.palette().color(QPalette.ColorRole.Base).name() == QColor(pal["surface"]).name()
        assert qapp.palette().color(QPalette.ColorRole.Window).name() == QColor(pal["bg"]).name()
        assert "appDataView" in qapp.styleSheet()

        window.navigate("offices")
        qapp.processEvents()
        page = window.pages["offices"]
        assert page.table.property("appDataView") is True
        assert page.table.horizontalHeader().property("appDataHeader") is True
        base = page.table.viewport().palette().color(page.table.viewport().backgroundRole())
        assert base.name() == QColor(pal["surface"]).name()
        assert page.table.verticalHeader().defaultSectionSize() == 44
        # 选中网点后：详情卡片不超出视口（无横向截断），切换网点回到顶部
        page.table.selectRow(0)
        qapp.processEvents()
        assert page.detail_scroll.horizontalScrollBar().maximum() == 0
        assert page.detail_container.minimumSizeHint().width() <= page.detail_scroll.viewport().width()
        page.detail_scroll.verticalScrollBar().setValue(120)
        page.table.selectRow(1)
        qapp.processEvents()
        assert page.detail_scroll.verticalScrollBar().value() == 0

        # 其余页面的原生控件也都纳入统一主题
        window.navigate("stats")
        qapp.processEvents()
        stats = window.pages["stats"]
        assert stats.table.property("appDataView") is True
        assert stats.table.viewport().palette().color(QPalette.ColorRole.Base).name() == QColor(pal["surface"]).name()
        window.navigate("update")
        qapp.processEvents()
        upd = window.pages["update"]
        assert upd.tree.property("appDataView") is True
        assert upd.result_table.property("appDataView") is True
        assert upd.history_table.property("appDataView") is True
        assert upd.log_view.property("appLogView") is True

        # 切到深色主题：调色板同步为深色表面色，而不是固定浅色
        theme.apply_theme(qapp, {"theme": "dark", "font_scale": 100})
        dpal = theme.palette()
        assert qapp.palette().color(QPalette.ColorRole.Base).name() == QColor(dpal["surface"]).name()
        dark_base = page.table.viewport().palette().color(QPalette.ColorRole.Base).name()
        assert dark_base == QColor(dpal["surface"]).name()
    finally:
        theme.apply_theme(qapp, {"theme": "light", "font_scale": 100})


def test_dialog_helpers(qapp):
    from app.ui import dialogs
    pixmap = dialogs.make_qr_pixmap("stampalbum://pair?host=127.0.0.1&port=8765&pin=123456")
    assert pixmap is None or not pixmap.isNull()


def test_hidden_pages_skip_refresh_on_data_changed_and_theme(window, qapp, monkeypatch):
    """回归：写库后只刷新可见页，隐藏的统计/成就/工作台不能阻塞保存操作。"""
    window.navigate("offices")
    qapp.processEvents()
    calls = {key: 0 for key in ("dashboard", "stats", "achievements", "sync")}
    for key in calls:
        page = window.pages[key]
        original = page.refresh

        def make_wrapper(name, fn):
            def wrapped():
                calls[name] += 1
                return fn()
            return wrapped

        monkeypatch.setattr(page, "refresh", make_wrapper(key, original))

    window.ctx.notify_data_changed()
    qapp.processEvents()
    assert calls == {"dashboard": 0, "stats": 0, "achievements": 0, "sync": 0}

    # 切换主题时隐藏页只重绘，不重算整库统计
    window.on_theme_changed()
    qapp.processEvents()
    assert calls["dashboard"] == 0 and calls["stats"] == 0 and calls["achievements"] == 0

    # 可见页仍会正常响应数据变更
    window.navigate("dashboard")
    qapp.processEvents()
    assert calls["dashboard"] == 1
    window.ctx.notify_data_changed()
    qapp.processEvents()
    assert calls["dashboard"] == 2
    assert calls["stats"] == 0 and calls["achievements"] == 0

    # 切到统计页时加载一次，此后可见状态下继续响应
    window.navigate("stats")
    qapp.processEvents()
    assert calls["stats"] == 1
    window.ctx.notify_data_changed()
    qapp.processEvents()
    assert calls["stats"] == 2
    assert calls["achievements"] == 0


def test_thumbnail_cache_and_single_detail_render(window, qapp, monkeypatch):
    """回归：保存后的详情刷新必须单次渲染并复用缩略图缓存，避免重复解码大图。"""
    from app.ui import offices_page as offices_ui

    window.navigate("offices")
    qapp.processEvents()
    page = window.pages["offices"]
    page.table.selectRow(0)
    qapp.processEvents()
    assert page.current_id is not None and page._images
    entry = page._images[0]
    first = offices_ui._thumb_pixmap(entry, 54)
    second = offices_ui._thumb_pixmap(entry, 54)
    assert not first.isNull()
    assert first is second
    assert offices_ui._thumb_pixmap({"data": b"not-an-image"}, 54).isNull()

    calls = {"count": 0}
    original = page._render_detail

    def counted():
        calls["count"] += 1
        return original()

    monkeypatch.setattr(page, "_render_detail", counted)
    page.refresh()
    qapp.processEvents()
    assert calls["count"] == 1