"""地图与地理编码测试。"""
from __future__ import annotations

import math

from app import db, geo, repo


def test_region_dataset_complete():
    data = geo.regions_data()
    provinces = data["provinces"]
    assert len(provinces) == 34
    assert "江西省" in geo.province_names()
    total_counties = sum(len(c["counties"]) for p in provinces for c in p["cities"])
    assert total_counties > 2700
    jiangxi = geo.find_province("江西")
    assert jiangxi is not None and jiangxi["name"] == "江西省"
    assert geo.find_province("北京市")["name"] == "北京市"
    assert geo.find_province("不存在") is None


def test_offline_lookup_precision_and_determinism():
    lng, lat, precision = geo.offline_lookup("江西省", "南昌市", "东湖区", "公园邮政所")
    assert precision == "county"
    assert 115.7 < lng < 116.2 and 28.4 < lat < 29.0
    assert geo.offline_lookup("江西省", "南昌市", "东湖区", "公园邮政所") == (lng, lat, precision)
    other = geo.offline_lookup("江西省", "南昌市", "东湖区", "另一邮政所")
    assert other != (lng, lat, precision)

    lng2, lat2, precision2 = geo.offline_lookup("江西省", "南昌市", "不存在的区", "测试所")
    assert precision2 in ("city", "province") and abs(lat2 - lat) < 1.0
    _, _, precision3 = geo.offline_lookup("江西省", "不存在市", "不存在区", "测试所")
    assert precision3 == "province"
    assert geo.offline_lookup("火星省", "X", "Y") is None


def test_batch_geocode_and_geocode_one(seeded_db):
    conn = db.connect(seeded_db)
    try:
        assert repo.geo_counts(conn)["missing"] == 3
    finally:
        conn.close()
    result = geo.batch_geocode(seeded_db, only_missing=True)
    assert result["updated"] == 3 and result["failed"] == 0
    conn = db.connect(seeded_db)
    try:
        assert repo.geo_counts(conn)["missing"] == 0
        points = repo.list_map_points(conn)
        assert len(points) == 3
        assert all(p["Latitude"] and p["Longitude"] for p in points)
        # 第二次只补缺失应为 0
        assert geo.batch_geocode(seeded_db, only_missing=True)["total"] == 0
    finally:
        conn.close()


def test_amap_geocode_parsing(monkeypatch):
    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload

        def json(self):
            return self._payload

    captured = {}

    def fake_get(url, params=None, timeout=None, headers=None):
        captured.update(params or {})
        return FakeResponse({"status": "1", "geocodes": [{"location": "115.9,28.7", "level": "门牌号"}]})

    monkeypatch.setattr(geo.requests, "get", fake_get)
    assert geo.amap_geocode("江西省南昌市东湖区花园角91号", "demo-key") == (115.9, 28.7, "exact")
    assert captured["key"] == "demo-key"
    monkeypatch.setattr(geo.requests, "get", lambda *a, **k: FakeResponse({"status": "0"}))
    assert geo.amap_geocode("x", "bad") is None
    assert geo.amap_geocode("x", "") is None


def test_tile_math_and_urls():
    url = geo.tile_url(1689, 776, 11)
    assert url.startswith("https://webrd0") and "style=8" in url and "x=1689" in url and "y=776" in url
    satellite = geo.tile_url(1, 2, 3, "satellite")
    assert "webst0" in satellite and "style=6" in satellite

    # 伦敦经纬度在 z=1 位于左上象限 (0,0)
    wx, wy = geo.lnglat_to_world(-0.1276, 51.5072, 1)
    assert 0 < wx < 256 and 0 < wy < 256
    lng, lat = geo.world_to_lnglat(wx, wy, 1)
    assert math.isclose(lng, -0.1276, abs_tol=1e-6) and math.isclose(lat, 51.5072, abs_tol=1e-6)

    tiles = geo.tiles_for_view(115.89, 28.68, 11, 800, 600)
    assert len(tiles) >= 9
    assert all(0 <= x < 2 ** 11 and 0 <= y < 2 ** 11 for x, y in tiles)

    marker = geo.amap_marker_url(115.89, 28.68, "公园邮政所")
    assert "uri.amap.com/marker" in marker and "115.890000,28.680000" in marker


def test_fetch_tile_disk_cache(monkeypatch, tmp_path):
    calls = {"n": 0}
    cached_dir = tmp_path / "cache"
    monkeypatch.setattr(geo, "tile_cache_path", lambda z, x, y, style="vector": cached_dir / f"{style}_{z}_{x}_{y}.png")

    class FakeResponse:
        status_code = 200
        content = b"fakepng"

    def fake_get(*args, **kwargs):
        calls["n"] += 1
        return FakeResponse()

    monkeypatch.setattr(geo.requests, "get", fake_get)
    assert geo.fetch_tile(11, 1, 2) == b"fakepng"
    assert geo.fetch_tile(11, 1, 2) == b"fakepng"
    assert calls["n"] == 1  # 第二次命中磁盘缓存


def test_wgs84_gcj02_roundtrip():
    lng, lat = geo.wgs84_to_gcj02(116.3974, 39.9093)
    assert 0.0005 < abs(lng - 116.3974) < 0.01
    back = geo.gcj02_to_wgs84(lng, lat)
    assert abs(back[0] - 116.3974) < 1e-5 and abs(back[1] - 39.9093) < 1e-5
    assert geo.haversine_km(0, 0, 0, 1) > 110