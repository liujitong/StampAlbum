"""同步包 v2 测试：导出结构、校验、合并规则、冲突裁决与安全防护。"""
from __future__ import annotations

import json
import zipfile

import pytest

from app import db, repo, sync
from conftest import make_png


def test_export_manifest_v2_and_stored_images(seeded_db, tmp_path):
    zip_path = tmp_path / "pack.zip"
    result = sync.export_zip(seeded_db, zip_path)
    assert zip_path.exists() and result["counts"]["offices"] == 3
    manifest = sync.read_manifest(zip_path)
    assert manifest["version"] == 2 and manifest["format"] == "stamp-album-sync"
    for name in ("data/offices.jsonl", "data/postmarks.jsonl", "data/images.jsonl"):
        assert name in manifest["checksums"]
    with zipfile.ZipFile(zip_path) as zf:
        infos = {i.filename: i for i in zf.infolist()}
        image_names = [n for n in infos if n.startswith("images/")]
        assert len(image_names) == 1
        assert infos[image_names[0]].compress_type == zipfile.ZIP_STORED
        offices = [json.loads(line) for line in zf.read("data/offices.jsonl").decode().splitlines()]
        assert {"open_days", "open_hours", "favorite", "uid"} <= set(offices[0])
        assert not ({"latitude", "longitude", "geo_precision"} & set(offices[0]))
        other_names = [n for n in infos if n.startswith("images/")]
        assert len(other_names) == 1


def test_merge_roundtrip_idempotent_and_fields(seeded_db, empty_db, tmp_path):
    # 先在源库里设置收藏、营业日程、景图戳卡名称与图片名称
    conn = db.connect(seeded_db)
    office = conn.execute('SELECT * FROM PostOfficeInformation WHERE Sitename = ?', ("公园邮政所",)).fetchone()
    repo.set_favorite(conn, office["ID"], True)
    repo.save_office_schedule(conn, office["ID"], [1, 1, 1, 1, 1, 1, 0], "周一至周六 09:00-17:00")
    repo.save_postmark(conn, office["ID"], 1, "首枚", 1, "纪念戳",
                       jing_cards=json.dumps({"纪念戳": "首日戳"}, ensure_ascii=False))
    img = repo.list_images(conn, office["ID"])[0]
    repo.rename_image(conn, img["ID"], "日戳·首枚")
    conn.close()

    zip_path = tmp_path / "pack.zip"
    sync.export_zip(seeded_db, zip_path)
    report = sync.merge_zip(empty_db, zip_path, backup_dir=tmp_path / "bk")
    assert report["offices"]["added"] == 3
    assert report["postmarks"]["added"] == 3
    assert report["images"]["added"] == 1
    assert (tmp_path / "bk").exists() and report["backup"]

    conn = db.connect(empty_db)
    row = conn.execute('SELECT * FROM PostOfficeInformation WHERE Sitename = ?', ("公园邮政所",)).fetchone()
    assert row["Favorite"] == 1
    assert row["OpenMon"] == 1 and row["OpenSat"] == 1 and row["OpenSun"] == 0
    assert row["OpenHours"] == "周一至周六 09:00-17:00"
    pm = conn.execute('SELECT * FROM Postmark WHERE PostOfficeID = ?', (row["ID"],)).fetchone()
    assert json.loads(pm["JingCards"]) == {"纪念戳": "首日戳"}
    assert repo.list_images(conn, row["ID"])[0]["Name"] == "日戳·首枚"
    assert conn.execute('SELECT COUNT(*) FROM Image WHERE img IS NOT NULL').fetchone()[0] == 1
    conn.close()

    # 再导入一次：全部跳过
    again = sync.merge_zip(empty_db, zip_path)
    assert again["offices"]["added"] == 0 and again["offices"]["updated"] == 0
    assert again["postmarks"]["updated"] == 0 and again["images"]["added"] == 0


def test_lww_newer_wins_and_tombstone(seeded_db, empty_db, tmp_path):
    zip1 = tmp_path / "base.zip"
    sync.export_zip(seeded_db, zip1)
    sync.merge_zip(empty_db, zip1)

    # 源库更新跑戳（时间更新）
    conn = db.connect(seeded_db)
    office = conn.execute('SELECT * FROM PostOfficeInformation WHERE Sitename = ?', ("西湖邮政所",)).fetchone()
    repo.save_postmark(conn, office["ID"], 1, "新备注", 2, "")
    conn.close()

    # 目标库把同一条记录手动设为更晚时间，应保留目标版本
    conn = db.connect(empty_db)
    conn.execute('UPDATE Postmark SET Note = ?, UpdatedAt = ? WHERE PostOfficeID = ?',
                 ("目标更新", "2099-01-01T00:00:00.000Z", office["ID"]))
    conn.commit()
    conn.close()
    zip2 = tmp_path / "new.zip"
    sync.export_zip(seeded_db, zip2)
    report = sync.merge_zip(empty_db, zip2)
    conn = db.connect(empty_db)
    assert conn.execute('SELECT Note FROM Postmark WHERE PostOfficeID = ?', (office["ID"],)).fetchone()[0] == "目标更新"

    # 目标库删除网点，导出后源库合并应收到墓碑
    repo.delete_office(conn, office["ID"])
    conn.close()
    zip3 = tmp_path / "del.zip"
    sync.export_zip(empty_db, zip3)
    report = sync.merge_zip(seeded_db, zip3)
    assert report["offices"]["deleted"] >= 1
    conn = db.connect(seeded_db)
    assert repo.get_office(conn, office["ID"]) is None
    conn.close()


def test_same_timestamp_conflict_deterministic(empty_db, tmp_path):
    a, b = empty_db, str(tmp_path / "b.db")
    db.migrate(b)
    conn = db.connect(a)
    office_id = repo.add_office(conn, "江西省", "南昌市", "东湖区", "冲突邮政所")
    office = conn.execute('SELECT * FROM PostOfficeInformation WHERE ID = ?', (office_id,)).fetchone()
    uid = office["UID"]
    conn.close()
    conn = db.connect(b)
    repo.add_office(conn, "江西省", "南昌市", "东湖区", "冲突邮政所")
    conn.execute('UPDATE PostOfficeInformation SET UID = ? WHERE Sitename = ?', (uid, "冲突邮政所"))
    conn.commit()
    conn.close()

    ts = "2026-12-01T00:00:00.000Z"
    conn = db.connect(a)
    conn.execute('UPDATE PostOfficeInformation SET Address = ?, UpdatedAt = ? WHERE UID = ?', ("A地址", ts, uid))
    conn.commit()
    conn.close()
    conn = db.connect(b)
    conn.execute('UPDATE PostOfficeInformation SET Address = ?, UpdatedAt = ? WHERE UID = ?', ("B地址", ts, uid))
    conn.commit()
    conn.close()

    dev_a = db.device_id(db.connect(a))
    dev_b = db.device_id(db.connect(b))
    winner = "B地址" if dev_b > dev_a else "A地址"

    za, zb = tmp_path / "a.zip", tmp_path / "b.zip"
    sync.export_zip(a, za)
    sync.export_zip(b, zb)
    sync.merge_zip(b, za)
    sync.merge_zip(a, zb)
    for path in (a, b):
        conn = db.connect(path)
        assert conn.execute('SELECT Address FROM PostOfficeInformation WHERE UID = ?', (uid,)).fetchone()[0] == winner
        conn.close()


def test_incremental_export(seeded_db, tmp_path):
    conn = db.connect(seeded_db)
    conn.execute('UPDATE PostOfficeInformation SET UpdatedAt = ? WHERE Sitename = ?',
                 ("2020-01-01T00:00:00.000Z", "断桥邮政所"))
    conn.execute('UPDATE Postmark SET UpdatedAt = ?', ("2020-01-01T00:00:00.000Z",))
    conn.execute('UPDATE Image SET UpdatedAt = ?', ("2020-01-01T00:00:00.000Z",))
    conn.commit()
    conn.close()
    zip_path = tmp_path / "inc.zip"
    result = sync.export_zip(seeded_db, zip_path, incremental_since="2025-01-01T00:00:00.000Z")
    manifest = sync.read_manifest(zip_path)
    assert manifest["incremental_since"].startswith("2025-01-01")
    assert result["counts"]["offices"] == 2
    assert result["counts"]["postmarks"] == 0 and result["counts"]["image_files"] == 0


def test_invalid_archives_rejected_and_db_untouched(seeded_db, empty_db, tmp_path):
    # 非 zip / 错误格式
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    with pytest.raises(sync.SyncError):
        sync.read_manifest(bad)

    zip_path = tmp_path / "ok.zip"
    sync.export_zip(seeded_db, zip_path)

    # 携带非法路径成员
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(zip_path) as src, zipfile.ZipFile(evil, "w") as dst:
        for info in src.infolist():
            dst.writestr(info, src.read(info.filename))
        dst.writestr("../evil.txt", "boom")
    with pytest.raises(sync.SyncError, match="不允许"):
        sync.merge_zip(empty_db, evil)

    # 数据被篡改（清单校验失败）
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(zip_path) as src, zipfile.ZipFile(tampered, "w") as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "data/offices.jsonl":
                data = data.replace("公园邮政所".encode(), "篡改邮政所".encode())
            dst.writestr(info, data)
    with pytest.raises(sync.SyncError, match="校验失败"):
        sync.merge_zip(empty_db, tampered)
    conn = db.connect(empty_db)
    assert repo.database_counts(conn)["offices"] == 0
    conn.close()

    # 高版本包
    future = tmp_path / "future.zip"
    with zipfile.ZipFile(future, "w") as zf:
        zf.writestr("manifest.json", json.dumps({"format": "stamp-album-sync", "version": 99}))
    with pytest.raises(sync.SyncError, match="版本"):
        sync.read_manifest(future)


def test_merge_dry_run_rolls_back(seeded_db, empty_db, tmp_path):
    zip_path = tmp_path / "ok.zip"
    sync.export_zip(seeded_db, zip_path)
    report = sync.merge_zip(empty_db, zip_path, apply=False)
    assert report["offices"]["added"] == 3
    conn = db.connect(empty_db)
    assert repo.database_counts(conn)["offices"] == 0
    conn.close()


def test_image_is_verified_on_import(seeded_db, empty_db, tmp_path):
    zip_path = tmp_path / "ok.zip"
    sync.export_zip(seeded_db, zip_path)
    # 篡改图片内容（manifest 中记录的 sha 与文件不符）
    broken = tmp_path / "brokenimg.zip"
    with zipfile.ZipFile(zip_path) as src, zipfile.ZipFile(broken, "w") as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename.startswith("images/"):
                data = make_png((1, 2, 3))
            dst.writestr(info, data)
    report = sync.merge_zip(empty_db, broken)
    assert report["images"]["added"] == 0
    assert report["conflicts"] >= 1