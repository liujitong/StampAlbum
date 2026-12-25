"""三行戳卡文案测试：格式、兜底、长文本换行、不同窗口宽度与大字体不截断。"""
from __future__ import annotations

import io
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication, QLabel

from app import captions, db, repo
from app.captions import StampCaption, stamp_caption
from app.config import load_settings
from app.ui import theme


def _make_png(color=(31, 122, 92), size=(64, 64)) -> bytes:
    image = Image.new("RGB", size, color)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()

LONG_CARD = "日戳·首枚纪念戳卡（南昌站特别版）"
LONG_OFFICE = "中国邮政集团有限公司南昌市东湖区分公司民德路邮政支局"
LONG_REGION = ("新疆维吾尔自治区", "博尔塔拉蒙古自治州", "温泉县")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply_theme(app, {"theme": "light", "font_scale": 100})
    yield app
    theme.apply_theme(app, {"theme": "light", "font_scale": 100})


def test_caption_format_standard_three_lines():
    cap = stamp_caption("日戳", "民德路邮政支局", "江西省", "南昌市", "东湖区")
    assert isinstance(cap, StampCaption)
    assert cap.lines == ("日戳", "民德路邮政支局", "江西省·南昌市·东湖区")


def test_caption_fallbacks_suffix_and_partial_region():
    cap = stamp_caption(None, " 公园邮政所 ", " 江西省 ", "南昌市", "", "（暂停）")
    assert cap.lines == ("未命名戳卡", "公园邮政所（暂停）", "江西省·南昌市")
    # 后缀已在名称中时不重复追加
    cap2 = stamp_caption("", "东华理工邮政所（暂停）", "江西省", "南昌市", "红谷滩区", "（暂停）")
    assert cap2.lines == ("未命名戳卡", "东华理工邮政所（暂停）", "江西省·南昌市·红谷滩区")
    # 全部缺失也必须有完整可读的三行，空白被清理
    cap3 = stamp_caption("   ", "  ", None, "", "", None)
    assert cap3.lines == ("未命名戳卡", "未知网点", "未知地区")
    # 同名列全部保留（如东莞市直管镇、直辖市）
    cap4 = stamp_caption("风景", "东莞邮政支局", "广东省", "东莞市", "东莞市")
    assert cap4.lines[2] == "广东省·东莞市·东莞市"
    # 超长文本不被截断，保持原样
    long_cap = stamp_caption(LONG_CARD, LONG_OFFICE, *LONG_REGION)
    assert long_cap.lines == (LONG_CARD, LONG_OFFICE, "·".join(LONG_REGION))


def test_gallery_card_three_lines_wrap_without_clipping(qapp):
    from app.ui.gallery_page import GalleryCard

    for font_scale in (100, 125, 150):
        app = qapp
        theme.apply_theme(app, {"theme": "light", "font_scale": font_scale})
        cap = stamp_caption(LONG_CARD, LONG_OFFICE, *LONG_REGION)
        card = GalleryCard(_make_png(), cap)
        card.show()
        app.processEvents()
        assert card.name_label.text() == cap.card_name
        assert card.office_label.text() == cap.office_name
        assert card.region_label.text() == cap.region
        for label in (card.name_label, card.office_label, card.region_label):
            assert label.wordWrap() is True
            assert label.toolTip() == label.text()
            # 换行后的实际高度必须足以完整容纳文字，不得裁切
            assert label.height() >= label.heightForWidth(label.width()), (
                f"font_scale={font_scale} label={label.text()!r} "
                f"height={label.height()} need={label.heightForWidth(label.width())}"
            )
            assert label.geometry().bottom() <= card.height()
        assert card.region_label.geometry().bottom() <= card.height() - 4
        # 三行在卡片内纵向排列且互不重叠
        assert card.name_label.geometry().bottom() <= card.office_label.geometry().top()
        assert card.office_label.geometry().bottom() <= card.region_label.geometry().top()
        card.close()
    theme.apply_theme(app, {"theme": "light", "font_scale": 100})


def test_gallery_page_adapts_at_multiple_window_widths(qapp, seeded_db):
    from app.context import AppContext
    from app.config import load_settings
    from app.ui.gallery_page import GalleryPage

    # 准备超长名称 + 真实江苏/新疆等长行政区划，覆盖窄/中/宽窗口
    conn = db.connect(seeded_db)
    try:
        office_id = repo.add_office(conn, "新疆维吾尔自治区", "博尔塔拉蒙古自治州", "温泉县",
                                    LONG_OFFICE)
        conn.execute('UPDATE "PostOfficeInformation" SET "SiteSuffix" = ? WHERE "ID" = ?',
                     ("（暂停）", office_id))
        conn.commit()
        for _ in range(6):
            image_id = repo.add_image(conn, office_id, _make_png())
            repo.rename_image(conn, image_id, LONG_CARD)
    finally:
        conn.close()
    ctx = AppContext(seeded_db, dict(load_settings(), theme="light", font_scale=100))
    page = GalleryPage(ctx)
    page.show()
    for width in (760, 960, 1280, 1920):
        page.resize(width, 820)
        qapp.processEvents()
        page._reset()
        qapp.processEvents()
        assert len(page._cards) >= 6
        long_cards = [card for card in page._cards if card.caption.card_name == LONG_CARD]
        assert len(long_cards) == 6
        container_w = page.container.width()
        for card in long_cards:
            assert card.caption.office_name == LONG_OFFICE + "（暂停）"
            assert card.caption.region == "新疆维吾尔自治区·博尔塔拉蒙古自治州·温泉县"
            for label in (card.name_label, card.office_label, card.region_label):
                assert label.height() >= label.heightForWidth(label.width()), (
                    f"width={width} label={label.text()!r}"
                )
            # 卡片不应超出容器宽度（FlowLayout 自动换行）；容器尚未布局时跳过
            if container_w > 0:
                assert card.geometry().left() >= -2
                assert card.geometry().right() <= max(container_w, card.width()) + 4
    page.close()


def test_image_viewer_three_lines_at_narrow_dialog(qapp):
    from app.ui.dialogs import ImageViewerDialog

    cap = stamp_caption(LONG_CARD, LONG_OFFICE, *LONG_REGION, suffix="（疑似撤销）")
    dialog = ImageViewerDialog([(_make_png(), cap)], 0)
    dialog.show()
    for width in (920, 560, 400):
        dialog.resize(width, 640)
        qapp.processEvents()
        assert dialog.caption.text() == cap.card_name
        assert dialog.office_caption.text() == cap.office_name
        assert dialog.region_caption.text() == cap.region
        for label in (dialog.caption, dialog.office_caption, dialog.region_caption):
            assert label.isVisible()
            assert label.wordWrap() is True
            assert label.height() >= label.heightForWidth(label.width()), (
                f"viewer width={width} label={label.text()!r} "
                f"height={label.height()} need={label.heightForWidth(label.width())}"
            )
    # 兼容旧版单行标题（不显示空的第二、三行）
    legacy = ImageViewerDialog([(_make_png(), "旧版 · 标题")], 0)
    legacy.show()
    qapp.processEvents()
    assert legacy.caption.text() == "旧版 · 标题"
    assert not legacy.office_caption.isVisible()
    assert not legacy.region_caption.isVisible()
    legacy.close()
    dialog.close()


def test_office_detail_image_tiles_show_three_lines_without_clipping(qapp, seeded_db):
    from app.context import AppContext
    from app.ui.offices_page import OfficesPage

    conn = db.connect(seeded_db)
    try:
        conn.execute('UPDATE "PostOfficeInformation" SET "SiteSuffix" = ? WHERE "ID" = 1',
                     ("（暂停）",))
        conn.commit()
        office_id = conn.execute(
            'SELECT "PostOfficeID" FROM "Image" WHERE "DeletedAt" IS NULL AND "img" IS NOT NULL LIMIT 1'
        ).fetchone()[0]
    finally:
        conn.close()
    ctx = AppContext(seeded_db, dict(load_settings(), theme="light", font_scale=100))
    page = OfficesPage(ctx)
    page.show()
    page.current_id = office_id
    page._render_detail()
    qapp.processEvents()
    assert len(page._images) == 1
    cap = page._images[0]["caption"]
    for width in (860, 1120, 1440, 1920):
        page.resize(width, 820)
        qapp.processEvents()
        labels = [lbl for lbl in page.findChildren(QLabel) if lbl.text() in cap.lines]
        # 每个字段至少在明细中出现一次
        for line in cap.lines:
            matched = [lbl for lbl in labels if lbl.text() == line and lbl.isVisible()]
            assert matched, f"width={width} 缺少文案 {line!r}"
            label = matched[-1]
            assert label.wordWrap() is True
            if label.width() > 20:
                assert label.height() >= label.heightForWidth(label.width()) - 1, (
                    f"width={width} 裁切 {line!r} h={label.height()} need={label.heightForWidth(label.width())}"
                )
    page.close()


def test_repo_gallery_row_includes_suffix_and_caption(seeded_db):
    conn = db.connect(seeded_db)
    try:
        office = conn.execute('SELECT "ID" FROM "PostOfficeInformation" LIMIT 1').fetchone()
        conn.execute('UPDATE "PostOfficeInformation" SET "SiteSuffix" = ? WHERE "ID" = ?',
                     ("（暂停）", office["ID"]))
        conn.commit()
        row = repo.gallery_page(conn, 10, 0)[0]
        assert "SiteSuffix" in row.keys()
        cap = captions.caption_from_row(row)
        assert cap.lines[0] == "未命名戳卡"
        assert cap.lines[1].endswith("（暂停）")
        assert cap.lines[2].count("·") == 2
    finally:
        conn.close()