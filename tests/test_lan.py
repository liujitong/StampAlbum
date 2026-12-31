"""局域网直传 v2 测试：认证、限流、gzip/ETag、签名、增量应用与戳图传输。"""
from __future__ import annotations

import gzip
import hashlib
import json

import pytest
import requests
from urllib.parse import quote

from app import db, lan, repo, sync
from conftest import make_png


@pytest.fixture()
def server(seeded_db):
    srv = lan.LanServer(seeded_db, host="127.0.0.1", port=0, discovery=False)
    port = srv.start()
    srv.test_port = port
    srv.base_url = f"http://127.0.0.1:{port}"
    yield srv
    srv.stop()


def _handshake(srv, pin=None, host="127.0.0.1"):
    return requests.post(f"http://{host}:{srv.test_port}/api/handshake", json={
        "pin": pin or srv.pin, "device_id": "phone-device", "device_name": "测试手机"
    }, timeout=5)


def test_public_endpoints_and_auth_required(server):
    ping = requests.get(server.base_url + "/api/ping", timeout=5)
    assert ping.status_code == 200 and ping.json()["protocol"] == 2
    info = requests.get(server.base_url + "/api/info", timeout=5).json()
    assert info["app"] == "StampAlbum" and "snapshot-gzip" in info["features"]
    assert requests.get(server.base_url + "/api/snapshot", timeout=5).status_code == 401
    assert requests.get(server.base_url + "/api/image/abc", timeout=5).status_code == 401
    assert requests.get(server.base_url + "/api/unknown", timeout=5).status_code == 404


def test_handshake_rate_limit_and_rotation(server):
    for _ in range(lan.PIN_MAX_FAILURES):
        assert _handshake(server, pin="000000").status_code == 401
    locked = _handshake(server, pin=server.pin)
    assert locked.status_code == 429 and int(locked.headers["Retry-After"]) > 0
    # 其它 IP 不受影响（同一限流器，换来源地址）
    status, reply = server.handshake(server.pin, "dev-other", "另一台设备", "10.0.0.10")
    assert status == 200
    token = reply["token"]
    assert server.check_token(token)
    server.rotate_pin()
    assert not server.check_token(token)
    # 轮换同时清空失败记录；旧 PIN 失效
    assert server.handshake("000000", "dev", "x", "127.0.0.1")[0] == 401


def test_snapshot_gzip_etag_and_image_download(server):
    token = _handshake(server).json()["token"]
    resp = requests.get(server.base_url + "/api/snapshot", headers={
        "X-Auth": token, "Accept-Encoding": "gzip"}, timeout=10)
    assert resp.status_code == 200
    assert resp.headers.get("Content-Encoding") == "gzip"
    payload = resp.json()
    assert payload["protocol"] == 2 and len(payload["offices"]) == 3
    assert len(payload["postmarks"]) == 3
    assert "open_days" in payload["offices"][0] and "open_hours" in payload["offices"][0]
    assert "jing_cards" in payload["postmarks"][0]
    assert "name" in payload["images"][0]
    image_meta = [i for i in payload["images"] if i["has_blob"]]
    assert len(image_meta) == 1 and image_meta[0]["size"] > 0

    etag = resp.headers["ETag"]
    cached = requests.get(server.base_url + "/api/snapshot",
                          headers={"X-Auth": token, "If-None-Match": etag}, timeout=10)
    assert cached.status_code == 304

    image_resp = requests.get(server.base_url + f"/api/image/{image_meta[0]['uid']}",
                              headers={"X-Auth": token}, timeout=10)
    assert image_resp.status_code == 200
    assert hashlib.sha256(image_resp.content).hexdigest() == image_meta[0]["sha256"]
    assert image_resp.headers["X-Sha256"] == image_meta[0]["sha256"]
    assert requests.get(server.base_url + "/api/image/notexist123", headers={"X-Auth": token},
                        timeout=5).status_code == 404


def test_apply_requires_signature_and_respects_lww(server, seeded_db):
    token = _handshake(server).json()["token"]
    conn = db.connect(seeded_db)
    office = conn.execute('SELECT * FROM PostOfficeInformation WHERE Sitename = ?', ("公园邮政所",)).fetchone()
    client_device = "zzz-client-device"
    payload = {
        "device_id": client_device,
        "offices": [{"uid": office["UID"], "favorite": 1, "updated_at": "2099-01-01T00:00:00.000Z",
                     "open_days": [1, 1, 1, 1, 1, 1, 0], "open_hours": "周一至周六 08:30-17:30"}],
        "postmarks": [{"uid": "pm-new-uid", "office_uid": office["UID"], "status_ri": 1, "note": "手机端",
                       "status_jing": 1, "jing_information": "景戳", "jing_cards": json.dumps({"景戳": "纪念戳卡"}, ensure_ascii=False),
                       "update_time": "2026-12-23", "updated_at": "2099-01-01T00:00:00.000Z"}],
        "images": [],
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    # 无签名 / 错误签名拒绝
    assert requests.post(server.base_url + "/api/apply", data=body,
                         headers={"X-Auth": token}, timeout=5).status_code == 401
    assert requests.post(server.base_url + "/api/apply", data=body,
                         headers={"X-Auth": token, "X-Sign": "deadbeef"}, timeout=5).status_code == 401

    signature = lan.sign_body(token, body)
    resp = requests.post(server.base_url + "/api/apply", data=body, headers={
        "X-Auth": token, "X-Sign": signature, "Content-Type": "application/json"}, timeout=5)
    assert resp.status_code == 200
    stats = resp.json()["stats"]
    assert stats["offices"]["updated"] == 1 and stats["postmarks"]["updated"] == 1

    row = conn.execute('SELECT Favorite, UpdatedAt, OpenMon, OpenSat, OpenSun, OpenHours FROM PostOfficeInformation WHERE ID = ?', (office["ID"],)).fetchone()
    assert row["Favorite"] == 1 and row["OpenMon"] == 1 and row["OpenSat"] == 1 and row["OpenSun"] == 0
    assert row["OpenHours"] == "周一至周六 08:30-17:30"
    pm = conn.execute('SELECT Note, Status_ri, JingCards FROM Postmark WHERE PostOfficeID = ?', (office["ID"],)).fetchone()
    assert pm["Note"] == "手机端" and pm["Status_ri"] == 1
    assert json.loads(pm["JingCards"]) == {"景戳": "纪念戳卡"}

    # 旧时间戳不会覆盖新数据
    stale = {"device_id": "stale-client", "offices": [{"uid": office["UID"], "favorite": 0,
                                                       "updated_at": "2000-01-01T00:00:00.000Z"}],
             "postmarks": [], "images": []}
    stale_body = json.dumps(stale).encode()
    r2 = requests.post(server.base_url + "/api/apply", data=stale_body, headers={
        "X-Auth": token, "X-Sign": lan.sign_body(token, stale_body)}, timeout=5)
    assert r2.status_code == 200 and r2.json()["stats"]["offices"]["skipped"] == 1
    assert conn.execute('SELECT Favorite FROM PostOfficeInformation WHERE ID = ?', (office["ID"],)).fetchone()[0] == 1
    conn.close()


def test_image_upload_with_checksum(server, seeded_db):
    token = _handshake(server).json()["token"]
    conn = db.connect(seeded_db)
    office = conn.execute('SELECT UID FROM PostOfficeInformation LIMIT 1').fetchone()
    conn.close()
    data = make_png((10, 20, 200), size=(120, 120))
    digest = hashlib.sha256(data).hexdigest()
    headers = {
        "X-Auth": token, "X-Sign": lan.sign_body(token, data),
        "X-Image-Uid": "uploaded-image-0001", "X-Office-Uid": office["UID"],
        "X-Sha256": digest, "X-Updated-At": "2026-12-23T10:00:00.000Z",
        "X-Image-Name": quote("日戳特写"),
    }
    resp = requests.post(server.base_url + "/api/image", data=data, headers=headers, timeout=5)
    assert resp.status_code == 200 and resp.json()["result"] == "added"

    # 校验和不匹配拒绝
    bad = dict(headers); bad["X-Image-Uid"] = "uploaded-image-0002"; bad["X-Sha256"] = "0" * 64
    assert requests.post(server.base_url + "/api/image", data=data, headers=bad, timeout=5).status_code == 400

    # 不存在的网点返回 404
    missing = dict(headers); missing["X-Image-Uid"] = "uploaded-image-0003"; missing["X-Office-Uid"] = "nope"
    assert requests.post(server.base_url + "/api/image", data=data, headers=missing, timeout=5).status_code == 404

    # 已落库并能校验读取，且 ImageMeta 同步更新
    conn = db.connect(seeded_db)
    row = conn.execute('SELECT SHA256, img FROM Image WHERE UID = ?', ("uploaded-image-0001",)).fetchone()
    assert row["SHA256"] == digest and bytes(row["img"]) == data
    meta = conn.execute('SELECT Size, HasBlob, Name FROM ImageMeta WHERE UID = ?', ("uploaded-image-0001",)).fetchone()
    assert meta[:2] == (len(data), 1) and meta["Name"] == "日戳特写"
    conn.close()

    # 只改名（同一图片内容）也能同步到对端
    rename = dict(headers)
    rename["X-Image-Name"] = quote("风景戳·断桥")
    rename["X-Updated-At"] = "2026-12-23T10:05:00.000Z"
    resp = requests.post(server.base_url + "/api/image", data=data, headers=rename, timeout=5)
    assert resp.status_code == 200 and resp.json()["result"] == "updated"
    conn = db.connect(seeded_db)
    assert conn.execute('SELECT Name FROM Image WHERE UID = ?', ("uploaded-image-0001",)).fetchone()[0] == "风景戳·断桥"
    assert conn.execute('SELECT Name FROM ImageMeta WHERE UID = ?', ("uploaded-image-0001",)).fetchone()[0] == "风景戳·断桥"
    conn.close()


def test_malformed_requests_and_size_limits(server):
    token = _handshake(server).json()["token"]
    # 超大 Content-Length 被拒绝（用原始 socket，避免客户端库改写请求头）
    import socket
    body = b"{}"
    request = (f"POST /api/apply HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Auth: {token}\r\n"
               f"X-Sign: {lan.sign_body(token, body)}\r\n"
               f"Content-Length: {lan.MAX_APPLY_BODY + 10}\r\nConnection: close\r\n\r\n").encode() + body
    with socket.create_connection(("127.0.0.1", server.test_port), timeout=5) as sock:
        sock.sendall(request)
        raw = b""
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            raw += chunk
    assert raw.startswith(b"HTTP/1.1 413")
    # apply 非法 JSON
    body = b"not json"
    resp = requests.post(server.base_url + "/api/apply", data=body, headers={
        "X-Auth": token, "X-Sign": lan.sign_body(token, body)}, timeout=5)
    assert resp.status_code == 400
    # 非法图片 ID
    assert requests.get(server.base_url + "/api/image/..%2f..", headers={"X-Auth": token},
                        timeout=5).status_code in (400, 404)


def test_paired_devices_listing(server):
    assert server.paired_devices() == []
    _handshake(server)
    devices = server.paired_devices()
    assert len(devices) == 1 and devices[0]["name"] == "测试手机" and devices[0]["expires_in"] > 0


def test_trusted_device_resume_after_restart_and_clear(seeded_db):
    """首次 PIN 配对下发信任密钥；重启/轮换配对码后免 PIN 自动连接，清除信任后失效。"""
    srv = lan.LanServer(seeded_db, host="127.0.0.1", port=0, discovery=False)
    port = srv.start()
    base = f"http://127.0.0.1:{port}"
    try:
        first = requests.post(base + "/api/handshake", json={
            "pin": srv.pin, "device_id": "redmi-k90", "device_name": "Redmi K90",
        }, timeout=5)
        assert first.status_code == 200
        data = first.json()
        secret = data["device_secret"]
        assert data["trusted"] is True and len(secret) >= 32
        # 信任密钥错误返回 trust_failed，且不影响后续正确恢复
        bad = requests.post(base + "/api/handshake", json={
            "pin": "", "device_id": "redmi-k90", "device_name": "Redmi K90", "trust_secret": "bad",
        }, timeout=5)
        assert bad.status_code == 401 and bad.json().get("trust_failed") is True
        # 轮换配对码只作废临时令牌，不撤销信任
        old_token = data["token"]
        srv.rotate_pin()
        assert not srv.check_token(old_token)
        resumed = requests.post(base + "/api/handshake", json={
            "pin": "", "device_id": "redmi-k90", "device_name": "Redmi K90", "trust_secret": secret,
        }, timeout=5)
        assert resumed.status_code == 200
        resumed_data = resumed.json()
        assert resumed_data["trusted"] is True and "device_secret" not in resumed_data
        assert srv.check_token(resumed_data["token"])
        devices = srv.paired_devices()
        assert len(devices) == 1 and devices[0]["trusted"] is True
    finally:
        srv.stop()

    # 模拟电脑端重启：从数据库恢复信任设备
    srv2 = lan.LanServer(seeded_db, host="127.0.0.1", port=0, discovery=False)
    port2 = srv2.start()
    try:
        assert srv2.trusted_count == 1
        devices = srv2.paired_devices()
        assert len(devices) == 1 and devices[0]["trusted"] is True and devices[0]["expires_in"] is None
        again = srv2.handshake("", "redmi-k90", "Redmi K90", "127.0.0.1", trust_secret=secret)
        assert again[0] == 200 and again[1]["trusted"] is True
        srv2.clear_trusted()
        assert srv2.trusted_count == 0
        denied = srv2.handshake("", "redmi-k90", "Redmi K90", "127.0.0.1", trust_secret=secret)
        assert denied[0] == 401 and denied[1].get("trust_failed") is True
        # 清除信任后旧 PIN 仍可重新配对
        repin = srv2.handshake(srv2.pin, "redmi-k90", "Redmi K90", "127.0.0.1")
        assert repin[0] == 200 and repin[1].get("device_secret")
    finally:
        srv2.stop()


def test_apply_natural_key_merges_legacy_random_uids(seeded_db):
    """旧版两端独立补齐全国产生不同随机 UID 时，同步应按自然键归并而非插入重复网点。"""
    conn = db.connect(seeded_db)
    row = conn.execute('SELECT * FROM PostOfficeInformation WHERE Sitename=?', ("公园邮政所",)).fetchone()
    local_uid = row["UID"]
    office_count = conn.execute('SELECT COUNT(*) FROM PostOfficeInformation').fetchone()[0]
    ts = "2099-01-01T00:00:00.000Z"
    payload = {
        "device_id": "legacy-phone",
        "offices": [{
            "uid": "legacy_random_uid_0001", "province": row["Province"], "city": row["City"],
            "county": row["County"], "sitename": row["Sitename"], "zipcode": "330001",
            "jinrong": "是", "address": "合并测试路 1 号", "phone": "0791-1234567",
            "time": "周一营业；周二营业；周三营业；周四营业；周五营业；周六营业；周日不营业",
            "site_suffix": "支局", "update_time": "2099-01-01", "updated_at": ts,
            "deleted_at": None, "open_days": [1, 1, 1, 1, 1, 1, 0], "open_hours": "08:30-17:00",
            "favorite": 1,
        }],
        "postmarks": [{
            "uid": "legacy_pm_uid_0001", "office_uid": "legacy_random_uid_0001",
            "status_ri": 1, "status_jing": 1, "note": "自然键合并", "jing_information": "测试景戳",
            "jing_cards": "", "update_time": "2099-01-01", "updated_at": ts, "deleted_at": None,
        }],
        "images": [],
    }
    stats = lan.apply_payload(seeded_db, payload, server_device="pc-device")
    assert stats["offices"]["added"] == 0 and stats["offices"]["updated"] == 1
    assert conn.execute('SELECT COUNT(*) FROM PostOfficeInformation').fetchone()[0] == office_count
    merged = conn.execute('SELECT * FROM PostOfficeInformation WHERE ID=?', (row["ID"],)).fetchone()
    assert merged["UID"] == local_uid and merged["Address"] == "合并测试路 1 号"
    pm = conn.execute('SELECT * FROM Postmark WHERE PostOfficeID=?', (row["ID"],)).fetchone()
    assert pm["PostOfficeUID"] == local_uid and pm["Status_ri"] == 1 and pm["Note"] == "自然键合并"
    assert conn.execute('SELECT COUNT(*) FROM Postmark').fetchone()[0] == office_count
    conn.close()
