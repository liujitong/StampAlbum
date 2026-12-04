"""局域网互传：PC 作为 HTTP 服务端，手机在同一 Wi-Fi 下拉取差异并选择覆盖方向。"""
from __future__ import annotations

import json
import secrets
import socket
import sqlite3
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional

from .config import APP_VERSION
from .db import connect, device_name, utc_now

LAN_PORT = 8765
DISCOVERY_PORT = 8766
DISCOVERY_MAGIC = b"STAMPALBUM_DISCOVER"

OFFICE_KEYS = {
    "province": "Province", "city": "City", "county": "County", "sitename": "Sitename",
    "zipcode": "ZipCode", "jinrong": "Jinrong", "address": "Address", "phone": "Phone",
    "time": "Time", "site_suffix": "SiteSuffix",
}
POSTMARK_KEYS = {
    "status_ri": "Status_ri", "status_jing": "Status_jing",
    "note": "Note", "jing_information": "JingInformation",
}


def lan_addresses() -> list[tuple[str, str]]:
    """返回 (网卡名称, IPv4)，优先无线网卡。"""
    result: list[tuple[str, str]] = []
    try:
        import psutil
        for name, addresses in psutil.net_if_addrs().items():
            for address in addresses:
                if address.family == socket.AF_INET:
                    ip = address.address
                    if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                        result.append((name, ip))
    except Exception:
        pass
    if not result:
        try:
            for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
                if ip and not ip.startswith("127."):
                    result.append((socket.gethostname(), ip))
        except Exception:
            pass
    def score(item):
        name = item[0].lower()
        return (0 if ("wi-fi" in name or "wifi" in name or "wlan" in name or "无线" in item[0]) else 1,
                item[1])
    return sorted(set(result), key=score)


def local_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
        finally:
            sock.close()
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


class LanServer:
    def __init__(self, db_path: str, port: int = LAN_PORT, bind_ip: str | None = None):
        self.db_path = db_path
        self.port = port
        self.bind_ip = bind_ip or "0.0.0.0"
        self.pin = self._new_pin()
        self.token = secrets.token_hex(16)
        self.httpd: Optional[ThreadingHTTPServer] = None
        self.thread: Optional[threading.Thread] = None
        self.discovery_socket: Optional[socket.socket] = None
        self.discovery_thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._events: list[str] = []
        self._lock = threading.Lock()
        self.connections = 0
        self.applied = 0
        self.ip = self.bind_ip if self.bind_ip not in ("", "0.0.0.0") else local_ip()

    @staticmethod
    def _new_pin() -> str:
        return f"{secrets.randbelow(1_000_000):06d}"

    @property
    def running(self) -> bool:
        return self.httpd is not None

    def log(self, message: str) -> None:
        line = f"{time.strftime('%H:%M:%S')} {message}"
        with self._lock:
            self._events.append(line)
            self._events = self._events[-200:]

    def pop_events(self) -> list[str]:
        with self._lock:
            events = self._events
            self._events = []
            return events

    def start(self) -> None:
        if self.httpd:
            return
        self._stop.clear()
        server = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "StampAlbumLAN/2.0"

            def log_message(self, fmt, *args):
                return

            def _send(self, status: int, payload: dict):
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _body(self) -> dict:
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                    if length <= 0 or length > 8 * 1024 * 1024:
                        return {}
                    return json.loads(self.rfile.read(length).decode("utf-8"))
                except Exception:
                    return {}

            def _authed(self) -> bool:
                return self.headers.get("X-Auth") == server.token

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/api/info":
                    self._send(200, {
                        "app": "StampAlbum", "version": APP_VERSION,
                        "device": device_name(), "pin_required": True,
                        "port": server.port,
                    })
                elif path == "/api/snapshot":
                    if not self._authed():
                        self._send(401, {"error": "认证失败，请重新输入电脑上的 6 位配对码"})
                        return
                    server.connections += 1
                    server.log("手机已读取电脑数据")
                    self._send(200, server.snapshot())
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                path = self.path.split("?")[0]
                if path == "/api/handshake":
                    data = self._body()
                    if str(data.get("pin", "")) != server.pin:
                        server.log("配对码错误，已拒绝连接")
                        self._send(403, {"error": "配对码错误"})
                        return
                    server.log(f"手机已连接（{self.client_address[0]}）")
                    self._send(200, {
                        "token": server.token, "device": device_name(),
                        "app": "StampAlbum", "version": APP_VERSION,
                    })
                elif path == "/api/apply":
                    if not self._authed():
                        self._send(401, {"error": "认证失败，请重新连接"})
                        return
                    data = self._body()
                    try:
                        result = server.apply(data)
                        server.applied += result.get("offices", 0) + result.get("postmarks", 0)
                        server.log(
                            f"手机提交覆盖：网点 {result.get('offices', 0)} 项，"
                            f"跑戳 {result.get('postmarks', 0)} 项"
                        )
                        self._send(200, result)
                    except Exception as exc:
                        server.log(f"应用覆盖失败：{exc}")
                        self._send(500, {"error": str(exc)})
                else:
                    self._send(404, {"error": "not found"})

        try:
            self.httpd = ThreadingHTTPServer((self.bind_ip, self.port), Handler)
            self.httpd.daemon_threads = True
        except OSError as exc:
            raise RuntimeError(f"无法监听端口 {self.port}：{exc}") from exc
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self._start_discovery()
        self.log(f"服务已启动：{self.ip}:{self.port}")

    def stop(self) -> None:
        self._stop.set()
        if self.discovery_socket:
            try:
                self.discovery_socket.close()
            except Exception:
                pass
            self.discovery_socket = None
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None
        if self.thread:
            self.thread.join(timeout=2)
            self.thread = None
        self.log("服务已停止")

    def rotate_pin(self) -> str:
        self.pin = self._new_pin()
        self.token = secrets.token_hex(16)
        self.log("配对码已重置，旧连接失效")
        return self.pin

    def _start_discovery(self) -> None:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.bind_ip if self.bind_ip not in ("", "0.0.0.0") else "", DISCOVERY_PORT))
            sock.settimeout(1.0)
            self.discovery_socket = sock
        except OSError as exc:
            self.log(f"自动发现不可用（{exc}），请在手机端手动输入 IP")
            return

        def loop():
            while not self._stop.is_set():
                try:
                    data, addr = sock.recvfrom(512)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if data.strip() == DISCOVERY_MAGIC:
                    reply = json.dumps({
                        "app": "StampAlbum", "device": device_name(),
                        "ip": self.ip, "port": self.port,
                    }, ensure_ascii=False).encode("utf-8")
                    try:
                        sock.sendto(reply, addr)
                    except OSError:
                        pass

        self.discovery_thread = threading.Thread(target=loop, daemon=True)
        self.discovery_thread.start()

    def snapshot(self) -> dict:
        conn = connect(self.db_path)
        try:
            offices = []
            for row in conn.execute(
                'SELECT * FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL AND "UID" IS NOT NULL ORDER BY "ID"'
            ):
                offices.append({
                    "uid": row["UID"], "province": row["Province"], "city": row["City"],
                    "county": row["County"], "sitename": row["Sitename"], "zipcode": row["ZipCode"],
                    "jinrong": row["Jinrong"], "address": row["Address"], "phone": row["Phone"],
                    "time": row["Time"], "site_suffix": row["SiteSuffix"],
                    "updated_at": row["UpdatedAt"],
                })
            postmarks = []
            for row in conn.execute(
                '''SELECT pm.*, p."UID" AS office_uid FROM "Postmark" pm
                   JOIN "PostOfficeInformation" p ON p."ID" = pm."PostOfficeID"
                   WHERE p."DeletedAt" IS NULL AND pm."DeletedAt" IS NULL'''
            ):
                postmarks.append({
                    "uid": row["UID"], "office_uid": row["office_uid"],
                    "status_ri": row["Status_ri"], "status_jing": row["Status_jing"],
                    "note": row["Note"], "jing_information": row["JingInformation"],
                    "updated_at": row["UpdatedAt"],
                })
            return {
                "app": "StampAlbum", "device": device_name(), "server_time": utc_now(),
                "offices": offices, "postmarks": postmarks,
                "counts": {"offices": len(offices), "postmarks": len(postmarks)},
            }
        finally:
            conn.close()

    def apply(self, data: dict) -> dict:
        now = utc_now()
        today = date.today().isoformat()
        office_count = postmark_count = 0
        conn = connect(self.db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            for item in data.get("offices", []):
                uid = str(item.get("uid") or "")
                if not uid:
                    continue
                mode = item.get("mode", "patch")
                fields = item.get("fields") or {}
                row = conn.execute(
                    'SELECT "ID" FROM "PostOfficeInformation" WHERE "UID" = ?', (uid,)
                ).fetchone()
                if row:
                    assignments = []
                    params = []
                    for key, column in OFFICE_KEYS.items():
                        if key in fields:
                            assignments.append(f'"{column}" = ?')
                            params.append(fields[key])
                    if assignments:
                        assignments.extend(['"Update_time" = ?', '"UpdatedAt" = ?'])
                        params.extend([today, now, row["ID"]])
                        conn.execute(
                            f'UPDATE "PostOfficeInformation" SET {", ".join(assignments)} WHERE "ID" = ?', params
                        )
                        office_count += 1
                elif mode == "full":
                    values = {column: fields.get(key) for key, column in OFFICE_KEYS.items()}
                    values["Update_time"] = today
                    values["UID"] = uid
                    values["UpdatedAt"] = now
                    columns = ", ".join(f'"{key}"' for key in values)
                    marks = ", ".join("?" for _ in values)
                    conn.execute(
                        f'INSERT INTO "PostOfficeInformation" ({columns}) VALUES ({marks})',
                        list(values.values()),
                    )
                    office_count += 1

            for item in data.get("postmarks", []):
                office_uid = str(item.get("office_uid") or "")
                office = conn.execute(
                    'SELECT "ID" FROM "PostOfficeInformation" WHERE "UID" = ?', (office_uid,)
                ).fetchone()
                if not office:
                    continue
                mode = item.get("mode", "patch")
                fields = item.get("fields") or {}
                existing = None
                if item.get("uid"):
                    existing = conn.execute(
                        'SELECT "PostOfficeID" FROM "Postmark" WHERE "UID" = ?', (item["uid"],)
                    ).fetchone()
                if not existing:
                    existing = conn.execute(
                        'SELECT "PostOfficeID" FROM "Postmark" WHERE "PostOfficeID" = ?', (office["ID"],)
                    ).fetchone()
                if existing:
                    assignments = []
                    params = []
                    for key, column in POSTMARK_KEYS.items():
                        if key in fields:
                            assignments.append(f'"{column}" = ?')
                            params.append(fields[key])
                    if assignments:
                        assignments.extend(['"Update_time" = ?', '"UpdatedAt" = ?'])
                        params.extend([today, now, existing["PostOfficeID"]])
                        conn.execute(
                            f'UPDATE "Postmark" SET {", ".join(assignments)} WHERE "PostOfficeID" = ?', params
                        )
                        postmark_count += 1
                elif mode == "full":
                    values = {column: fields.get(key) for key, column in POSTMARK_KEYS.items()}
                    values.update({
                        "PostOfficeID": office["ID"], "Update_time": today,
                        "UID": item.get("uid"), "PostOfficeUID": office_uid, "UpdatedAt": now,
                    })
                    columns = ", ".join(f'"{key}"' for key in values)
                    marks = ", ".join("?" for _ in values)
                    conn.execute(f'INSERT INTO "Postmark" ({columns}) VALUES ({marks})', list(values.values()))
                    postmark_count += 1
            conn.execute("COMMIT")
            return {"offices": office_count, "postmarks": postmark_count, "server_time": now}
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()