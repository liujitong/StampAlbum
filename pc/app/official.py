"""中国邮政官网数据接口，沿用旧版请求地址与字段映射。"""
from __future__ import annotations

import time
import uuid
from datetime import date
from typing import Callable, Optional

import requests

from .db import connect, utc_now

API_URL = "https://iframe.chinapost.com.cn/api/institutionalsite/findlist.do"
WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Content-Type": "application/x-www-form-urlencoded",
    "Referer": "https://iframe.chinapost.com.cn/jsp/type/institutionalsite/SiteSearchJTApi.jsp?community=ChinaPostJT",
    "Accept": "*/*",
}


def generate_business_hours(day_flags) -> str:
    if not day_flags or len(day_flags) != 7:
        return "未知"
    return "；".join(f"{day}{'营业' if flag else '不营业'}" for day, flag in zip(WEEKDAYS, day_flags))


def fetch_region(province: str, cities: str = "", county: str = "", sitename: str = "",
                 size: int = 100, log: Optional[Callable[[str], None]] = None,
                 should_stop: Optional[Callable[[], bool]] = None) -> list[dict]:
    params_base = {
        "list": "", "community": "ChinaPostJT", "province": province,
        "cities": cities, "county": county, "size": size,
    }
    if sitename:
        params_base["sitename"] = sitename

    all_data: list[dict] = []
    page = 1
    total = None
    while True:
        if should_stop and should_stop():
            break
        params = dict(params_base, page=page)
        try:
            resp = requests.post(API_URL, data=params, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            resp.encoding = "utf-8"
            payload = resp.json()
            if payload.get("code") != 0 or not payload.get("success"):
                if log:
                    log(f"  API错误: {payload.get('msg', payload)}")
                break
            if total is None:
                total = payload.get("total", 0)
                if total == 0:
                    if log:
                        log("  该区县无数据")
                    break
                if log:
                    log(f"  共 {total} 条记录")
            page_data = payload.get("list", [])
            all_data.extend(page_data)
            if log:
                log(f"  第 {page} 页: {len(page_data)} 条，累计 {len(all_data)} 条")
            if len(all_data) >= total or len(page_data) < size:
                break
            page += 1
            time.sleep(0.3)
        except Exception as exc:
            if log:
                log(f"  请求失败: {exc}")
            break
    return all_data


def fetch_single(province: str, cities: str, county: str, sitename: str,
                 log: Optional[Callable[[str], None]] = None) -> Optional[dict]:
    """查询单个网点。旧版只查前两页，这里改为遍历全部结果，提升命中率。"""
    all_data = fetch_region(province, cities, county, sitename=sitename, size=100, log=log)
    for item in all_data:
        item_name = item.get("sitename", "") or ""
        if sitename in item_name or item_name in sitename:
            return item
    return None


def official_fields(item: dict) -> dict:
    return {
        "province": item.get("province", "") or "",
        "city": item.get("cities", "") or "",
        "county": item.get("county", "") or "",
        "sitename": item.get("sitename", "") or "",
        "sitesuffix": item.get("sitenameSuffix", "") or "",
        "zipcode": item.get("zipcode", "") or "",
        "address": item.get("address", "") or "",
        "flagjr": item.get("flagjr", "") or "否",
        "phone": item.get("phone", "") or "",
        "time": generate_business_hours(item.get("dayFlags", [])),
    }


FIELD_NAMES = {
    "province": "省", "city": "市", "county": "县", "sitename": "网点名称",
    "sitesuffix": "名称后缀", "zipcode": "邮编", "address": "地址",
    "flagjr": "金融业务", "phone": "电话", "time": "营业时间",
}


def import_regions(db_path: str, regions: list[tuple[str, str, str]],
                   log: Callable[[str], None],
                   progress: Optional[Callable[[int, int], None]] = None,
                   should_stop: Optional[Callable[[], bool]] = None) -> dict:
    """旧版“从官网导入新网点”的完整逻辑：县已存在则跳过。"""
    conn = connect(db_path)
    stats = {"imported": 0, "skipped": 0, "failed": 0}
    try:
        existing = {row[0] for row in conn.execute(
            'SELECT DISTINCT "County" FROM "PostOfficeInformation" '
            'WHERE "DeletedAt" IS NULL AND "County" IS NOT NULL AND "County" != ""'
        ).fetchall() if row[0]}
        today = date.today().isoformat()
        insert_sql = ('INSERT INTO "PostOfficeInformation" '
                      '("Province", "City", "County", "Sitename", "ZipCode", "Jinrong", "Address", '
                      '"Phone", "Time", "SiteSuffix", "Update_time", "UID", "UpdatedAt") '
                      'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)')
        for index, (province, cities, county) in enumerate(regions, 1):
            if should_stop and should_stop():
                log("\n已停止导入。")
                break
            if progress:
                progress(index, len(regions))
            log(f"\n[{index}/{len(regions)}] 查询: {province} {cities} {county}")
            if county and county in existing:
                log(f"  ⚠ 跳过：县 '{county}' 已存在于系统中")
                stats["skipped"] += 1
                continue
            data = fetch_region(province, cities, county, log=log, should_stop=should_stop)
            if not data:
                log("  未获取到数据")
                continue
            rows = []
            for item in data:
                item_county = item.get("county")
                if item_county and item_county in existing:
                    log(f"  ⚠ 跳过县 '{item_county}'：已存在")
                    stats["skipped"] += 1
                    continue
                rows.append((
                    item.get("province") or None, item.get("cities") or None,
                    item.get("county") or None, item.get("sitename") or None,
                    item.get("zipcode") or None, item.get("flagjr") or None,
                    item.get("address") or None, item.get("phone") or None,
                    generate_business_hours(item.get("dayFlags", [])),
                    item.get("sitenameSuffix") or None, today,
                    uuid.uuid4().hex, utc_now(),
                ))
            if rows:
                conn.executemany(insert_sql, rows)
                conn.commit()
                stats["imported"] += len(rows)
                log(f"  ✓ 成功导入 {len(rows)} 条网点数据")
                for item in data:
                    if item.get("county"):
                        existing.add(item.get("county"))
            else:
                log("  所有数据均已存在，无需导入")
            time.sleep(0.3)
        log("\n========== 导入完成 ==========")
        log(f"共导入 {stats['imported']} 条新网点数据")
        if stats["skipped"]:
            log(f"跳过 {stats['skipped']} 条（县已存在）")
        return stats
    finally:
        conn.close()
