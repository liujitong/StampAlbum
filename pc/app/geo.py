"""地图与地理编码：高德免 Key 瓦片、离线省市区县中心点、可选高德精确校准。

- 底图瓦片：高德公开 XYZ 瓦片（GCJ-02），无需申请 Key，仅用于个人集邮点位展示。
- 离线定位：使用随程序分发的全国省/市/区县中心点（china_regions.json），
  按省→市→区县逐级匹配，再叠加由网点名决定的稳定微小偏移，精度标注为 county/city/province。
- 精确校准：用户在设置中填写高德 Web 服务 Key 后，可调用官方地理编码接口得到 exact 坐标；
  也可以在地图上拖动标记手动校正（manual）。
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote

import requests

from .config import bundled_data_path
from .db import connect, utc_now

TILE_SIZE = 256
MIN_ZOOM = 3
MAX_ZOOM = 18
AMAP_GEOCODE_URL = "https://restapi.amap.com/v3/geocode/geo"

_LOCK = threading.Lock()
_CACHE: dict[str, object] = {}


# ---------------------------------------------------------------- 数据集
def _norm(name: str | None) -> str:
    return (name or "").strip().replace(" ", "").replace("\u3000", "")


_PROVINCE_SUFFIXES = ("维吾尔自治区", "壮族自治区", "回族自治区", "特别行政区", "自治区", "省", "市")
_CITY_SUFFIXES = ("自治州", "地区", "盟", "市")
_COUNTY_SUFFIXES = ("自治县", "自治旗", "新区", "林区", "特区", "区", "县", "市", "旗")


def _base(name: str | None, suffixes: tuple[str, ...]) -> str:
    text = _norm(name)
    for suffix in suffixes:
        if text.endswith(suffix) and len(text) > len(suffix):
            return text[: -len(suffix)]
    return text


@lru_cache(maxsize=4)
def _load_file(path_str: str) -> dict:
    path = Path(path_str)
    if not path.exists():
        return {"provinces": []}
    return json.loads(path.read_text(encoding="utf-8"))


def regions_data() -> dict:
    return _load_file(str(bundled_data_path("china_regions.json")))


def province_names() -> list[str]:
    return [item["name"] for item in regions_data().get("provinces", [])]


def _indexes() -> dict:
    with _LOCK:
        cached = _CACHE.get("indexes")
        if cached:
            return cached  # type: ignore[return-value]
        provinces = regions_data().get("provinces", [])
        by_name = {}
        by_base: dict[str, list] = {}
        for province in provinces:
            by_name[province["name"]] = province
            by_base.setdefault(_base(province["name"], _PROVINCE_SUFFIXES), []).append(province)
        result = {"provinces": provinces, "by_name": by_name, "by_base": by_base}
        _CACHE["indexes"] = result
        return result


def find_province(name: str | None) -> Optional[dict]:
    index = _indexes()
    raw = _norm(name)
    if not raw:
        return None
    if raw in index["by_name"]:
        return index["by_name"][raw]
    base = _base(raw, _PROVINCE_SUFFIXES)
    matches = index["by_base"].get(base, [])
    return matches[0] if matches else None


def _find_city(province: dict, city_name: str | None) -> Optional[dict]:
    cities = province.get("cities") or []
    if not cities:
        return None
    raw = _norm(city_name)
    if not raw or raw in (province["name"], "市辖区", "县"):
        if len(cities) == 1:
            return cities[0]
        return None
    for city in cities:
        if city["name"] == raw:
            return city
    base = _base(raw, _CITY_SUFFIXES)
    for city in cities:
        if _base(city["name"], _CITY_SUFFIXES) == base:
            return city
    return None


def _find_county(city: dict, county_name: str | None) -> Optional[dict]:
    counties = city.get("counties") or []
    raw = _norm(county_name)
    if not raw or not counties:
        return None
    for county in counties:
        if county["name"] == raw:
            return county
    base = _base(raw, _COUNTY_SUFFIXES)
    if not base:
        return None
    for county in counties:
        if _base(county["name"], _COUNTY_SUFFIXES) == base:
            return county
    # 兼容“东湖新技术开发区”等园区名称：包含匹配
    for county in counties:
        other = _base(county["name"], _COUNTY_SUFFIXES)
        if base and other and (base in other or other in base) and min(len(base), len(other)) >= 2:
            return county
    return None


def offline_lookup(province: str, city: str, county: str, sitename: str = "") -> Optional[tuple[float, float, str]]:
    """返回 (经度, 纬度, 精度)。坐标系统为 GCJ-02。"""
    province_entry = find_province(province)
    if not province_entry:
        return None
    point = None
    precision = ""
    city_entry = _find_city(province_entry, city)
    county_entry = _find_county(city_entry, county) if city_entry else None
    if county_entry and county_entry.get("center"):
        point = county_entry["center"]
        precision = "county"
    elif city_entry and city_entry.get("center"):
        point = city_entry["center"]
        precision = "city"
    else:
        # 城市名匹配失败时，在该省所有区县里再找一次
        for candidate_city in province_entry.get("cities") or []:
            county_entry = _find_county(candidate_city, county)
            if county_entry and county_entry.get("center"):
                point = county_entry["center"]
                precision = "county"
                break
        if point is None:
            point = province_entry.get("center")
            precision = "province"
    if not point:
        return None

    seed = f"{_norm(province)}|{_norm(city)}|{_norm(county)}|{_norm(sitename)}".encode("utf-8")
    digest = hashlib.sha256(seed).digest()
    span = {"county": 0.0045, "city": 0.05, "province": 0.25}.get(precision, 0.05)
    fx = (int.from_bytes(digest[0:4], "big") / 0xFFFFFFFF) * 2 - 1
    fy = (int.from_bytes(digest[4:8], "big") / 0xFFFFFFFF) * 2 - 1
    lng = float(point[0]) + fx * span
    lat = float(point[1]) + fy * span * 0.75
    return round(lng, 6), round(lat, 6), precision


def amap_geocode(address: str, key: str, city: str = "", timeout: float = 8.0) -> Optional[tuple[float, float, str]]:
    if not key or not address.strip():
        return None
    params = {"key": key.strip(), "address": address.strip(), "output": "JSON"}
    if city:
        params["city"] = city
    try:
        resp = requests.get(AMAP_GEOCODE_URL, params=params, timeout=timeout,
                            headers={"User-Agent": "StampAlbum/3.0"})
        payload = resp.json()
        if str(payload.get("status")) != "1":
            return None
        geocodes = payload.get("geocodes") or []
        if not geocodes:
            return None
        location = str(geocodes[0].get("location") or "")
        if "," not in location:
            return None
        lng_text, lat_text = location.split(",", 1)
        return round(float(lng_text), 6), round(float(lat_text), 6), "exact"
    except Exception:
        return None


def geocode_one(conn: sqlite3.Connection, office_id: int, amap_key: str = "",
                allow_online: bool = True) -> Optional[tuple[float, float, str]]:
    """计算并写回单个网点的坐标。"""
    row = conn.execute(
        'SELECT "ID", "Province", "City", "County", "Sitename", "Address" FROM "PostOfficeInformation" '
        'WHERE "ID" = ? AND "DeletedAt" IS NULL', (office_id,),
    ).fetchone()
    if not row:
        return None
    result = None
    if allow_online and amap_key:
        address = "".join(part for part in [
            row["Province"] or "", row["City"] or "", row["County"] or "", row["Address"] or "",
        ] if part)
        if not address:
            address = row["Sitename"] or ""
        result = amap_geocode(address, amap_key)
    if result is None:
        result = offline_lookup(row["Province"] or "", row["City"] or "", row["County"] or "",
                                row["Sitename"] or "")
    if result is None:
        return None
    lng, lat, precision = result
    conn.execute(
        'UPDATE "PostOfficeInformation" SET "Latitude" = ?, "Longitude" = ?, "GeoPrecision" = ?, '
        '"GeocodedAt" = ? WHERE "ID" = ?',
        (lat, lng, precision, utc_now(), office_id),
    )
    return result


def batch_geocode(db_path: str, only_missing: bool = True, province: str = "",
                  amap_key: str = "", progress: Optional[Callable[[int, int, str], None]] = None,
                  should_stop: Optional[Callable[[], bool]] = None, concurrency: int = 2) -> dict:
    """批量定位：无 Key 时纯本地瞬时完成；有 Key 时按并发限速在线校准。"""
    conn = connect(db_path)
    try:
        sql = ('SELECT "ID", "Province", "City", "County", "Sitename", "Address" FROM "PostOfficeInformation" '
               'WHERE "DeletedAt" IS NULL')
        params: list = []
        if only_missing:
            sql += ' AND ("Latitude" IS NULL OR "Longitude" IS NULL)'
        if province:
            sql += ' AND "Province" = ?'
            params.append(province)
        sql += ' ORDER BY "ID"'
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    stats = {"total": len(rows), "updated": 0, "failed": 0, "mode": "amap" if amap_key else "offline"}
    if not rows:
        return stats

    if not amap_key:
        conn = connect(db_path)
        try:
            for index, row in enumerate(rows, 1):
                if should_stop and should_stop():
                    break
                result = offline_lookup(row["Province"] or "", row["City"] or "", row["County"] or "",
                                        row["Sitename"] or "")
                if result:
                    lng, lat, precision = result
                    conn.execute(
                        'UPDATE "PostOfficeInformation" SET "Latitude" = ?, "Longitude" = ?, '
                        '"GeoPrecision" = ?, "GeocodedAt" = ? WHERE "ID" = ?',
                        (lat, lng, precision, utc_now(), row["ID"]),
                    )
                    stats["updated"] += 1
                else:
                    stats["failed"] += 1
                if progress and (index % 50 == 0 or index == len(rows)):
                    progress(index, len(rows), "离线定位")
            conn.commit()
        finally:
            conn.close()
        return stats

    # 在线模式：并发请求，主线程写库
    done = 0
    lock = threading.Lock()

    def worker(row: sqlite3.Row):
        nonlocal done
        if should_stop and should_stop():
            return None
        address = "".join(part for part in [
            row["Province"] or "", row["City"] or "", row["County"] or "", row["Address"] or "",
        ] if part) or (row["Sitename"] or "")
        result = amap_geocode(address, amap_key)
        with lock:
            done += 1
            if progress and (done % 5 == 0 or done == len(rows)):
                progress(done, len(rows), "高德精确校准")
        return row["ID"], result

    conn = connect(db_path)
    try:
        with ThreadPoolExecutor(max_workers=max(1, min(concurrency, 4))) as pool:
            for outcome in pool.map(worker, rows):
                if outcome is None:
                    continue
                office_id, result = outcome
                if result:
                    lng, lat, precision = result
                    conn.execute(
                        'UPDATE "PostOfficeInformation" SET "Latitude" = ?, "Longitude" = ?, '
                        '"GeoPrecision" = ?, "GeocodedAt" = ? WHERE "ID" = ?',
                        (lat, lng, precision, utc_now(), office_id),
                    )
                    stats["updated"] += 1
                else:
                    stats["failed"] += 1
                time.sleep(0.02)
        conn.commit()
    finally:
        conn.close()
    return stats


# ---------------------------------------------------------------- 瓦片与坐标
TILE_HOSTS = {
    "vector": "https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}",
    "satellite": "https://webst0{s}.is.autonavi.com/appmaptile?style=6&x={x}&y={y}&z={z}",
}

MAP_STYLES = {"vector": "矢量地图", "satellite": "卫星影像"}


def tile_url(x: int, y: int, z: int, style: str = "vector") -> str:
    template = TILE_HOSTS.get(style, TILE_HOSTS["vector"])
    server = (x + y) % 4 + 1
    return template.format(s=server, x=x, y=y, z=z)


def lnglat_to_world(lng: float, lat: float, zoom: int) -> tuple[float, float]:
    """经纬度 → 全局像素坐标（Web Mercator）。"""
    lat = max(min(lat, 85.05112878), -85.05112878)
    scale = TILE_SIZE * (2 ** zoom)
    x = (lng + 180.0) / 360.0 * scale
    sin_lat = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + sin_lat) / (1 - sin_lat)) / (4 * math.pi)) * scale
    return x, y


def world_to_lnglat(x: float, y: float, zoom: int) -> tuple[float, float]:
    scale = TILE_SIZE * (2 ** zoom)
    lng = x / scale * 360.0 - 180.0
    n = math.pi - 2.0 * math.pi * y / scale
    lat = math.degrees(math.atan(math.sinh(n)))
    return lng, lat


def tiles_for_view(center_lng: float, center_lat: float, zoom: int, width: int, height: int,
                   padding: int = 64) -> list[tuple[int, int]]:
    cx, cy = lnglat_to_world(center_lng, center_lat, zoom)
    left, top = cx - width / 2 - padding, cy - height / 2 - padding
    right, bottom = cx + width / 2 + padding, cy + height / 2 + padding
    max_index = 2 ** zoom - 1
    tiles = []
    for tx in range(int(left // TILE_SIZE), int(right // TILE_SIZE) + 1):
        for ty in range(max(0, int(top // TILE_SIZE)), min(max_index, int(bottom // TILE_SIZE)) + 1):
            if 0 <= tx <= max_index and 0 <= ty <= max_index:
                tiles.append((tx, ty))
    return tiles


def tile_cache_path(z: int, x: int, y: int, style: str = "vector") -> Path:
    from .config import cache_root
    return cache_root() / "tiles" / style / str(z) / str(x) / f"{y}.png"


def fetch_tile(z: int, x: int, y: int, style: str = "vector", timeout: float = 10.0) -> Optional[bytes]:
    path = tile_cache_path(z, x, y, style)
    if path.exists() and path.stat().st_size > 0:
        try:
            return path.read_bytes()
        except OSError:
            pass
    try:
        resp = requests.get(tile_url(x, y, z, style), timeout=timeout,
                            headers={"User-Agent": "Mozilla/5.0 StampAlbum/3.0",
                                     "Referer": "https://www.amap.com/"})
        if resp.status_code == 200 and resp.content:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(resp.content)
            except OSError:
                pass
            return resp.content
    except Exception:
        return None
    return None


def amap_marker_url(lng: float, lat: float, name: str) -> str:
    return (f"https://uri.amap.com/marker?position={lng:.6f},{lat:.6f}"
            f"&name={quote(name or '网点')}&coordinate=gaode&callnative=0&src=StampAlbum")


def haversine_km(lng1: float, lat1: float, lng2: float, lat2: float) -> float:
    radius = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lng = math.radians(lng2 - lng1)
    a = (math.sin(d_lat / 2) ** 2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lng / 2) ** 2)
    return radius * 2 * math.asin(min(1.0, math.sqrt(a)))


# WGS-84 <-> GCJ-02（引入其他来源坐标时使用）
_A = 6378245.0
_EE = 0.00669342162296594323


def _out_of_china(lng: float, lat: float) -> bool:
    return not (73.66 < lng < 135.05 and 3.86 < lat < 53.55)


def _transform_lat(x: float, y: float) -> float:
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * math.pi) + 40.0 * math.sin(y / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * math.pi) + 320 * math.sin(y * math.pi / 30.0)) * 2.0 / 3.0
    return ret


def _transform_lng(x: float, y: float) -> float:
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * math.pi) + 40.0 * math.sin(x / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * math.pi) + 300.0 * math.sin(x / 30.0 * math.pi)) * 2.0 / 3.0
    return ret


def wgs84_to_gcj02(lng: float, lat: float) -> tuple[float, float]:
    if _out_of_china(lng, lat):
        return lng, lat
    d_lat = _transform_lat(lng - 105.0, lat - 35.0)
    d_lng = _transform_lng(lng - 105.0, lat - 35.0)
    rad_lat = lat / 180.0 * math.pi
    magic = math.sin(rad_lat)
    magic = 1 - _EE * magic * magic
    sqrt_magic = math.sqrt(magic)
    d_lat = (d_lat * 180.0) / ((_A * (1 - _EE)) / (magic * sqrt_magic) * math.pi)
    d_lng = (d_lng * 180.0) / (_A / sqrt_magic * math.cos(rad_lat) * math.pi)
    return lng + d_lng, lat + d_lat


def gcj02_to_wgs84(lng: float, lat: float) -> tuple[float, float]:
    if _out_of_china(lng, lat):
        return lng, lat
    w_lng, w_lat = lng, lat
    for _ in range(3):
        g_lng, g_lat = wgs84_to_gcj02(w_lng, w_lat)
        w_lng += lng - g_lng
        w_lat += lat - g_lat
    return w_lng, w_lat