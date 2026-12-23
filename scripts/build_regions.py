"""构建离线行政区划中心点数据（省/市/区县）。

数据来源：阿里云 DataV 公开行政区划 GeoJSON（GCJ-02 坐标，与高德瓦片一致）。
用途：在未配置高德 Web 服务 Key 时，也能按“省→市→区县”把网点近似落到地图上，
     再由用户选择是否用高德地理编码精确校准或手动拖动。

用法：
    python scripts/build_regions.py
输出：
    pc/app/data/china_regions.json
    android/app/src/main/assets/china_regions.json
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

BASE = "https://geo.datav.aliyun.com/areas_v3/bound/{code}_full.json"
ROOT = Path(__file__).resolve().parents[1]
TARGETS = [
    ROOT / "pc" / "app" / "data" / "china_regions.json",
    ROOT / "android" / "app" / "src" / "main" / "assets" / "china_regions.json",
]
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "StampAlbum/3.0 region-builder"})


def fetch(code: int, retries: int = 3) -> dict:
    last = None
    for attempt in range(retries):
        try:
            resp = SESSION.get(BASE.format(code=code), timeout=25)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(f"fetch {code} failed: {last}")


def to_int(value) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


def center_of(props: dict) -> list[float] | None:
    for key in ("center", "centroid"):
        value = props.get(key)
        if isinstance(value, list) and len(value) == 2:
            try:
                return [round(float(value[0]), 4), round(float(value[1]), 4)]
            except (TypeError, ValueError):
                pass
    return None


def main() -> None:
    top = fetch(100000)
    provinces = []
    city_tasks = []
    for feature in top.get("features", []):
        props = feature.get("properties") or {}
        code = to_int(props.get("adcode"))
        name = props.get("name") or ""
        level = props.get("level")
        center = center_of(props)
        if not code or not name or level != "province":
            continue
        province = {"name": name, "adcode": code, "center": center, "cities": []}
        provinces.append(province)
        if code == 710000:  # 台湾暂无下级 GeoJSON
            continue
        city_tasks.append((province, code))

    def load_children(province: dict, code: int) -> tuple[dict, list]:
        data = fetch(code)
        return province, data.get("features", [])

    province_children: dict[int, list] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(load_children, province, code) for province, code in city_tasks]
        for future in as_completed(futures):
            province, features = future.result()
            province_children[province["adcode"]] = features

    # 市级 -> 区县级
    district_tasks = []
    for province in provinces:
        features = province_children.get(province["adcode"], [])
        if not features:
            continue
        if all((f.get("properties") or {}).get("level") == "district" for f in features):
            # 直辖市 / 港澳：直接把区县挂在省下（市名与省名一致）
            counties = [
                {"name": f["properties"]["name"], "adcode": to_int(f["properties"].get("adcode")),
                 "center": center_of(f["properties"])}
                for f in features if f.get("properties", {}).get("name")
            ]
            province["cities"].append({
                "name": province["name"], "adcode": province["adcode"],
                "center": province["center"], "counties": counties,
            })
            continue
        for feature in features:
            props = feature.get("properties") or {}
            level = props.get("level")
            name = props.get("name") or ""
            if not name:
                continue
            city = {
                "name": name, "adcode": to_int(props.get("adcode")),
                "center": center_of(props), "counties": [],
            }
            province["cities"].append(city)
            if level == "city" and to_int(props.get("childrenNum")) > 0:
                district_tasks.append((city, city["adcode"]))

    def load_districts(city: dict, code: int) -> tuple[dict, list]:
        data = fetch(code)
        return city, data.get("features", [])

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(load_districts, city, code) for city, code in district_tasks]
        for future in as_completed(futures):
            city, features = future.result()
            for feature in features:
                props = feature.get("properties") or {}
                name = props.get("name") or ""
                if name:
                    city["counties"].append({
                        "name": name, "adcode": to_int(props.get("adcode")),
                        "center": center_of(props),
                    })

    provinces.sort(key=lambda item: item["adcode"])
    for province in provinces:
        province["cities"].sort(key=lambda item: item["adcode"])
        for city in province["cities"]:
            city["counties"].sort(key=lambda item: item["adcode"])

    payload = {
        "source": "https://geo.datav.aliyun.com/areas_v3/bound/",
        "coordinate_system": "GCJ-02",
        "note": "省/市/区县中心点，用于离线近似定位；精确坐标请使用高德地理编码或手动标注。",
        "provinces": provinces,
    }
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    for target in TARGETS:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"wrote {target} ({len(text) / 1024:.0f} KB)")

    provinces_n = len(provinces)
    cities_n = sum(len(p["cities"]) for p in provinces)
    counties_n = sum(len(c["counties"]) for p in provinces for c in p["cities"])
    print(f"provinces={provinces_n} cities={cities_n} counties={counties_n}")


if __name__ == "__main__":
    main()