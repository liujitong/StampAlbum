"""v3.2.8：清理旧版安卓 org.json optString(null) 误写入的字面量 "null"。"""
from __future__ import annotations

import shutil

from app import db, lan
from conftest import make_png


def test_migrate_cleans_null_literals_without_touching_real_data(seeded_db, tmp_path):
    path = tmp_path / "legacy_null.db"
    shutil.copy2(seeded_db, path)
    conn = db.connect(path)
    office = conn.execute('SELECT ID, UID, UpdatedAt FROM PostOfficeInformation ORDER BY ID LIMIT 1').fetchone()
    old_updated = office["UpdatedAt"]
    conn.execute(
        'UPDATE PostOfficeInformation SET ZipCode=?, Jinrong=?, Address=?, Phone=?, Time=?, SiteSuffix=?, '
        'OpenHours=?, DeletedAt=? WHERE ID=?',
        ("null", "NULL", " null ", "null", "null", "null", "null", "null", office["ID"]),
    )
    conn.execute(
        'UPDATE Postmark SET Note=?, JingInformation=?, JingCards=?, DeletedAt=? WHERE PostOfficeID=?',
        ("null", "null", "null", "null", office["ID"]),
    )
    image = conn.execute('SELECT ID, UID FROM Image LIMIT 1').fetchone()
    conn.execute('UPDATE Image SET Name=?, DeletedAt=? WHERE ID=?', ("null", "null", image["ID"]))
    # 一个正常值不能被误伤
    conn.execute('UPDATE PostOfficeInformation SET Sitename=? WHERE ID=?', ("null邮政所", office["ID"]))
    conn.commit()
    conn.close()

    report = db.migrate(path)
    assert report["null_literals_cleaned"] >= 14

    conn = db.connect(path)
    row = conn.execute(
        'SELECT ZipCode, Jinrong, Address, Phone, Time, SiteSuffix, OpenHours, DeletedAt, Sitename, UpdatedAt '
        'FROM PostOfficeInformation WHERE ID=?', (office["ID"],)
    ).fetchone()
    assert row["ZipCode"] is None and row["Jinrong"] is None and row["Address"] is None
    assert row["Phone"] is None and row["Time"] is None and row["SiteSuffix"] is None
    assert row["OpenHours"] is None and row["DeletedAt"] is None
    assert row["Sitename"] == "null邮政所"
    assert row["UpdatedAt"] == old_updated
    pm = conn.execute(
        'SELECT Note, JingInformation, JingCards, DeletedAt FROM Postmark WHERE PostOfficeID=?', (office["ID"],)
    ).fetchone()
    assert tuple(pm) == (None, None, None, None)
    img = conn.execute('SELECT Name, DeletedAt FROM Image WHERE ID=?', (image["ID"],)).fetchone()
    assert img["Name"] is None and img["DeletedAt"] is None
    meta = conn.execute('SELECT Name, DeletedAt FROM ImageMeta WHERE UID=?', (image["UID"],)).fetchone()
    assert meta["Name"] is None and meta["DeletedAt"] is None
    conn.close()


def test_apply_payload_sanitizes_legacy_null_literals(seeded_db):
    conn = db.connect(seeded_db)
    office = conn.execute('SELECT * FROM PostOfficeInformation ORDER BY ID LIMIT 1').fetchone()
    pm = conn.execute('SELECT * FROM Postmark WHERE PostOfficeID=?', (office["ID"],)).fetchone()
    image = conn.execute('SELECT * FROM Image WHERE PostOfficeID=? LIMIT 1', (office["ID"],)).fetchone()
    conn.close()

    payload = {
        "device_id": "legacy-android",
        "offices": [{
            "uid": office["UID"], "province": office["Province"], "city": office["City"],
            "county": office["County"], "sitename": office["Sitename"],
            "zipcode": "null", "jinrong": "null", "address": " null ", "phone": "NULL",
            "time": "null", "site_suffix": "null", "open_hours": "null",
            "update_time": "2026-12-31", "updated_at": "2099-01-01T00:00:00.000Z",
            "deleted_at": "null", "favorite": 0, "open_days": [1, 1, 1, 1, 1, 1, 0],
        }],
        "postmarks": [{
            "uid": pm["UID"], "office_uid": office["UID"], "status_ri": 0, "status_jing": 0,
            "note": "null", "jing_information": "null", "jing_cards": "null",
            "update_time": "2026-12-31", "updated_at": "2099-01-01T00:00:00.000Z", "deleted_at": "null",
        }],
        "images": [{
            "uid": image["UID"], "office_uid": office["UID"], "name": "null",
            "updated_at": "2099-01-01T00:00:00.000Z", "deleted_at": "null",
        }],
    }
    stats = lan.apply_payload(seeded_db, payload, server_device="pc-device")
    assert stats["offices"]["updated"] == 1 and stats["postmarks"]["updated"] == 1

    conn = db.connect(seeded_db)
    row = conn.execute(
        'SELECT ZipCode, Jinrong, Address, Phone, Time, SiteSuffix, OpenHours, DeletedAt '
        'FROM PostOfficeInformation WHERE ID=?', (office["ID"],)
    ).fetchone()
    assert all(row[k] is None for k in ("ZipCode", "Jinrong", "Address", "Phone", "Time", "SiteSuffix", "DeletedAt"))
    assert row["OpenHours"] == ""
    pm2 = conn.execute(
        'SELECT Note, JingInformation, JingCards, DeletedAt FROM Postmark WHERE PostOfficeID=?', (office["ID"],)
    ).fetchone()
    assert pm2["Note"] is None and pm2["JingInformation"] is None
    assert pm2["JingCards"] == "" and pm2["DeletedAt"] is None
    assert conn.execute('SELECT Name FROM Image WHERE UID=?', (image["UID"],)).fetchone()[0] == image["Name"]
    conn.close()


def test_store_image_rejects_null_filename(seeded_db):
    conn = db.connect(seeded_db)
    office = conn.execute('SELECT UID FROM PostOfficeInformation ORDER BY ID LIMIT 1').fetchone()
    image = conn.execute('SELECT UID FROM Image WHERE PostOfficeID IS NOT NULL ORDER BY ID LIMIT 1').fetchone()
    conn.close()
    result = lan.store_image(
        seeded_db, image["UID"], office["UID"], make_png((1, 2, 3), size=(32, 32)),
        updated_at="2099-01-01T00:00:00.000Z", name="null",
    )
    assert result in ("updated", "skipped")
    conn = db.connect(seeded_db)
    name = conn.execute('SELECT Name FROM Image WHERE UID=?', (image["UID"],)).fetchone()[0]
    meta_name = conn.execute('SELECT Name FROM ImageMeta WHERE UID=?', (image["UID"],)).fetchone()[0]
    conn.close()
    assert name != "null" and meta_name != "null"
