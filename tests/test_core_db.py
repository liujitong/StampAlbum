"""数据库迁移、仓储查询、备份与体检测试。"""
from __future__ import annotations

import csv
import sqlite3

from app import backup, db, repo
from conftest import make_png


def test_migrate_creates_schema_and_is_idempotent(empty_db):
    report = db.migrate(empty_db)
    assert report["wal"] is True
    report2 = db.migrate(empty_db)
    assert report2["offices"] == 0 and report2["hashed"] == 0
    conn = db.connect(empty_db)
    try:
        cols = db.table_columns(conn, "PostOfficeInformation")
        for name in ("UID", "UpdatedAt", "DeletedAt", "Favorite", "OpenMon", "OpenTue", "OpenWed",
                     "OpenThu", "OpenFri", "OpenSat", "OpenSun", "OpenHours"):
            assert name in cols
        # v3.2 新库不再创建地图坐标列
        for name in ("Latitude", "Longitude", "GeoPrecision", "GeocodedAt"):
            assert name not in cols
        assert "Name" in db.table_columns(conn, "Image")
        assert "Name" in db.table_columns(conn, "ImageMeta")
        assert "JingCards" in db.table_columns(conn, "Postmark")
        assert db.get_meta(conn, "device_id")
        assert conn.execute('SELECT COUNT(*) FROM "ImageMeta"').fetchone()[0] == 0
    finally:
        conn.close()


def test_avatar_migration_upgrades_legacy_database(real_copy):
    conn = db.connect(real_copy)
    try:
        # 样本库可能已被全国补齐任务扩充，只校验旧样本仍在且迁移无损
        assert repo.database_counts(conn)["offices"] >= 1900
        total, missing_uid = conn.execute(
            'SELECT COUNT(*), SUM(CASE WHEN "UID" IS NULL OR "UID" = "" THEN 1 ELSE 0 END) '
            'FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL'
        ).fetchone()
        assert missing_uid == 0
        # ImageMeta 与 Image 行数一致，且快照元数据不依赖读取 img
        assert conn.execute('SELECT COUNT(*) FROM "ImageMeta"').fetchone()[0] == \
            conn.execute('SELECT COUNT(*) FROM "Image" WHERE "UID" IS NOT NULL').fetchone()[0]
        coverage = repo.stats_overview(conn)["coverage"]
        assert coverage["offices"] == total
        assert coverage["schedule_known"] > 0
    finally:
        conn.close()


def test_office_crud_and_filters(seeded_db):
    conn = db.connect(seeded_db)
    try:
        assert repo.count_offices(conn) == 3
        assert repo.count_offices(conn, search="西湖") == 2
        assert repo.count_offices(conn, province="江西省") == 2
        assert repo.count_offices(conn, city="杭州市", county="西湖区") == 1
        assert repo.count_offices(conn, status="done") == 1
        assert repo.count_offices(conn, status="partial") == 1
        assert repo.count_offices(conn, status="todo") == 1
        assert repo.count_offices(conn, status="ri_done") == 2
        assert repo.count_offices(conn, status="jing_todo") == 2

        rows = repo.list_offices(conn, sort="region")
        assert [r["Sitename"] for r in rows] == ["公园邮政所", "西湖邮政所", "断桥邮政所"]
        assert repo.list_offices(conn, limit=1, offset=1)[0]["Sitename"] == "西湖邮政所"

        office_id = rows[0]["ID"]
        assert repo.set_favorite(conn, office_id) is True
        assert repo.count_offices(conn, favorite=True) == 1
        assert repo.set_favorite(conn, office_id) is False

        repo.save_office(conn, office_id, ["江西省", "南昌市", "东湖区", "公园邮政所（新）", "S", "330000",
                                           "花园角91号", "是", "0791-1", "周一至周六 09:00-17:00"],
                         open_days=[1, 1, 1, 1, 1, 1, 0], open_hours="周一至周六 09:00-17:00")
        updated = repo.get_office(conn, office_id)
        assert updated["Sitename"] == "公园邮政所（新）"
        assert updated["Jinrong"] == "是"
        assert updated["Note"] == "首枚"
        assert updated["OpenMon"] == 1 and updated["OpenSun"] == 0
        assert updated["OpenHours"] == "周一至周六 09:00-17:00"
    finally:
        conn.close()


def test_postmark_image_and_soft_delete(seeded_db):
    conn = db.connect(seeded_db)
    try:
        office_id = conn.execute('SELECT "ID" FROM "PostOfficeInformation" WHERE "Sitename" = ?',
                                 ("公园邮政所",)).fetchone()[0]
        repo.save_postmark(conn, office_id, 1, "已盖", 2, "")
        row = repo.get_office(conn, office_id)
        assert row["Status_ri"] == 1 and row["Status_jing"] == 2
        assert repo.status_text(row["Status_ri"], row["Status_jing"])[0] == "已集(无景)"
        assert len(repo.list_images(conn, office_id)) == 1
        assert conn.execute('SELECT COUNT(*), SUM(HasBlob) FROM "ImageMeta"').fetchone()[:] == (1, 1)

        img_id = repo.add_image(conn, office_id, make_png((200, 30, 30)), name="日戳特写")
        assert conn.execute('SELECT COUNT(*) FROM "ImageMeta"').fetchone()[0] == 2
        assert repo.get_image(conn, img_id)["Name"] == "日戳特写"
        assert repo.rename_image(conn, img_id, "风景戳·断桥") is True
        assert repo.get_image(conn, img_id)["Name"] == "风景戳·断桥"
        assert any(r["ID"] == img_id for r in repo.gallery_page(conn, 20, 0, "风景戳"))
        image_id = conn.execute('SELECT "ID" FROM "Image" ORDER BY "ID" LIMIT 1').fetchone()[0]
        repo.delete_image(conn, image_id)
        assert conn.execute('SELECT COUNT(*) FROM "ImageMeta" WHERE "HasBlob" = 1').fetchone()[0] == 1
        assert len(repo.list_images(conn, office_id)) == 1

        repo.delete_office(conn, office_id)
        assert repo.get_office(conn, office_id) is None
        assert repo.count_offices(conn) == 2
        assert conn.execute('SELECT "DeletedAt" FROM "Postmark" WHERE "PostOfficeID" = ?',
                            (office_id,)).fetchone()[0] is not None
    finally:
        conn.close()


def test_dashboard_stats_progress_and_achievements(seeded_db):
    conn = db.connect(seeded_db)
    try:
        stats = repo.dashboard_stats(conn)
        assert stats["counts"] == {"offices": 3, "postmarks": 3, "images": 1}
        assert stats["postmark"]["ri_done"] == 2
        assert stats["postmark"]["jing_done"] == 1
        assert stats["completion"]["total"] == 3
        assert stats["completion"]["completed"] == 1
        assert stats["completion"]["partial"] == 1
        assert stats["completion"]["not_completed"] == 1
        provinces = {p["province"]: p for p in stats["provinces"]}
        assert provinces["江西省"]["total"] == 2 and provinces["江西省"]["completed"] == 1
        achievements = {a["key"]: a for a in stats["achievements"]}
        assert achievements["first"]["unlocked"] is True
        assert achievements["ri10"]["unlocked"] is False
        assert stats["logs"][0]["Summary"] == "初始化测试数据"
    finally:
        conn.close()


def test_backup_restore_integrity_csv_and_orphans(seeded_db, tmp_path):
    backup_dir = tmp_path / "backups"
    created = backup.create_backup(seeded_db, backup_dir, "测试")
    assert created.exists()
    ok, message = backup.verify_backup(created)
    assert ok, message
    assert backup.integrity_check(seeded_db)[0] is True
    assert len(backup.list_backups(backup_dir)) == 1

    conn = db.connect(seeded_db)
    try:
        csv_path = tmp_path / "out.csv"
        count = backup.export_csv(conn, csv_path)
        assert count == 3
        with open(csv_path, encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        assert rows[0][1] == "省" and len(rows) == 4

        # 篡改数据后恢复
        conn.execute("UPDATE PostOfficeInformation SET Sitename = '被改坏' WHERE ID = 1")
        conn.commit()
    finally:
        conn.close()
    safety = backup.restore_backup(seeded_db, created, backup_dir)
    assert safety.exists()
    conn = db.connect(seeded_db)
    try:
        assert conn.execute('SELECT Sitename FROM PostOfficeInformation WHERE ID = 1').fetchone()[0] == "公园邮政所"
        # 孤儿记录：外键关闭时制造
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute('INSERT INTO Postmark (PostOfficeID, Status_ri, Status_jing, Update_time, UID, UpdatedAt) '
                     "VALUES (999999, 0, 0, '2024-01-01', 'orphanpm', '2024-01-01T00:00:00.000Z')")
        conn.commit()
        assert backup.orphan_counts(conn)["postmarks"] == 1
    finally:
        conn.close()
    removed = backup.cleanup_orphans(seeded_db, backup_dir)
    assert removed["postmarks"] == 1
    conn = db.connect(seeded_db)
    try:
        assert backup.orphan_counts(conn)["postmarks"] == 0
    finally:
        conn.close()


def test_auto_backup_once_per_day(seeded_db, tmp_path):
    backup_dir = tmp_path / "auto"
    first = backup.auto_backup_if_needed(seeded_db, backup_dir, keep=5)
    assert first is not None
    second = backup.auto_backup_if_needed(seeded_db, backup_dir, keep=5)
    assert second is None