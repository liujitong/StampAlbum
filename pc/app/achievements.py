"""成就引擎（PC 端，与安卓 AchievementEngine 保持同一套 key / 阈值 / 积分）。

设计依据（详见 docs/achievements-research.md）：
- 分级递进：同一行为设置多档阈值（铜→银→金→铂金→传说），持续给出下一目标；
- 分类覆盖：收集里程、地理足迹、集戳造诣、坚持打卡、收藏整理、隐藏彩蛋、终极荣耀；
- 进度可见：每项都有 current/target/progress，未达成也能看到“差多少”；
- 难度校准：入门成就 1 步可得，高阶成就面向长期玩家；隐藏成就少量点缀；
- 积分与等级：积分来自成就档位，等级给整体成长一个总览。
"""
from __future__ import annotations

from . import scenes

from datetime import date, datetime, timedelta, timezone

TIER_LABELS = {1: "铜", 2: "银", 3: "金", 4: "铂金", 5: "传说"}
TIER_POINTS = {1: 10, 2: 30, 3: 80, 4: 200, 5: 500}

CATEGORIES = [
    ("collection", "收集里程", "📮"),
    ("exploration", "地理足迹", "🗺️"),
    ("mastery", "集戳造诣", "🏅"),
    ("dedication", "坚持打卡", "🔥"),
    ("curation", "收藏整理", "📚"),
    ("secret", "隐藏彩蛋", "✨"),
    ("meta", "终极荣耀", "👑"),
]
CATEGORY_LABELS = {k: label for k, label, _ in CATEGORIES}
CATEGORY_ICONS = {k: icon for k, _, icon in CATEGORIES}

LEVELS = [
    (0, "初来乍到"),
    (100, "铜戳学徒"),
    (300, "银戳行者"),
    (700, "金戳藏家"),
    (1500, "铂金大师"),
    (3000, "传说宗师"),
]


def level_info(points: int) -> dict:
    idx = 0
    for i, (threshold, _) in enumerate(LEVELS):
        if points >= threshold:
            idx = i
    threshold, title = LEVELS[idx]
    if idx + 1 < len(LEVELS):
        next_points, next_title = LEVELS[idx + 1]
        span = next_points - threshold
        progress = (points - threshold) / span if span else 1.0
    else:
        next_points, next_title, progress = threshold, title, 1.0
    return {
        "level": idx + 1,
        "title": title,
        "points": int(points),
        "threshold": threshold,
        "next_points": next_points,
        "next_title": next_title,
        "progress": max(0.0, min(1.0, progress)),
    }


def _parse_day(text: str | None) -> date | None:
    if not text:
        return None
    raw = str(text).strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except Exception:
        pass
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return moment.date()
    except Exception:
        return None


def _collect_metrics(conn) -> dict:
    m: dict = {}
    row = conn.execute(
        '''SELECT COUNT(*) AS total,
                  SUM(CASE WHEN COALESCE(pm."Status_ri",0)=1 THEN 1 ELSE 0 END) AS ri_done,
                  SUM(CASE WHEN COALESCE(pm."Status_jing",0)=1 THEN 1 ELSE 0 END) AS jing_done,
                  SUM(CASE WHEN COALESCE(pm."Status_ri",0)=1 AND COALESCE(pm."Status_jing",0) IN (1,2) THEN 1 ELSE 0 END) AS completed,
                  SUM(CASE WHEN NOT (COALESCE(pm."Status_ri",0)=1 AND COALESCE(pm."Status_jing",0) IN (1,2))
                            AND (COALESCE(pm."Status_ri",0)=1 OR COALESCE(pm."Status_jing",0)=1) THEN 1 ELSE 0 END) AS partial,
                  0 AS located
           FROM "PostOfficeInformation" p
           LEFT JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
           WHERE p."DeletedAt" IS NULL'''
    ).fetchone()
    m["offices"] = row["total"] or 0
    m["ri_done"] = row["ri_done"] or 0
    m["jing_done"] = row["jing_done"] or 0
    m["completed"] = row["completed"] or 0
    m["partial"] = row["partial"] or 0
    m["named_images"] = conn.execute(
        '''SELECT COUNT(*) FROM "ImageMeta" img
           JOIN "PostOfficeInformation" p ON p."UID" = img."PostOfficeUID"
           WHERE p."DeletedAt" IS NULL AND (img."DeletedAt" IS NULL OR img."DeletedAt" = '')
             AND TRIM(COALESCE(img."Name",'')) != '' '''
    ).fetchone()[0] or 0
    scene_names: set[str] = set()
    named_cards = 0
    try:
        for jr in conn.execute(
            '''SELECT pm."JingInformation", pm."JingCards" FROM "Postmark" pm
               JOIN "PostOfficeInformation" p ON p."ID" = pm."PostOfficeID"
               WHERE p."DeletedAt" IS NULL AND pm."DeletedAt" IS NULL
                 AND (TRIM(COALESCE(pm."JingInformation",'')) != ''
                      OR TRIM(COALESCE(pm."JingCards",'')) != '')'''
        ):
            scene_names.update(scenes.scene_names(jr["JingInformation"], jr["JingCards"]))
            named_cards += scenes.named_card_count(jr["JingInformation"], jr["JingCards"])
    except Exception:
        pass
    m["jing_scenes"] = len(scene_names)
    m["jing_cards"] = named_cards
    m["total_collected"] = m["ri_done"] + m["jing_done"]
    m["rate"] = round(m["completed"] / m["offices"] * 100, 1) if m["offices"] else 0.0

    try:
        provinces = conn.execute(
            '''SELECT p."Province" AS prov, COUNT(*) AS total,
                      SUM(CASE WHEN COALESCE(pm."Status_ri",0)=1 AND COALESCE(pm."Status_jing",0) IN (1,2) THEN 1 ELSE 0 END) AS done,
                      SUM(CASE WHEN COALESCE(pm."Status_ri",0)=1 OR COALESCE(pm."Status_jing",0)=1 THEN 1 ELSE 0 END) AS lit
               FROM "PostOfficeInformation" p
               LEFT JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
               WHERE p."DeletedAt" IS NULL AND p."Province" IS NOT NULL AND p."Province" != ''
               GROUP BY p."Province"'''
        ).fetchall()
    except Exception:
        provinces = []
    m["province_lit"] = sum(1 for r in provinces if (r["lit"] or 0) > 0)
    m["province_clear"] = sum(1 for r in provinces if (r["total"] or 0) > 0 and (r["done"] or 0) == r["total"])
    m["province_max_collected"] = max((int(r["lit"] or 0) for r in provinces), default=0)

    def distinct_region(expr: str) -> int:
        try:
            return conn.execute(
                f'''SELECT COUNT(DISTINCT {expr}) FROM "PostOfficeInformation" p
                    JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
                    WHERE p."DeletedAt" IS NULL AND (COALESCE(pm."Status_ri",0)=1 OR COALESCE(pm."Status_jing",0)=1)'''
            ).fetchone()[0] or 0
        except Exception:
            return 0

    m["counties"] = distinct_region('COALESCE(p."Province",\'\') || \'|\' || COALESCE(p."City",\'\') || \'|\' || COALESCE(p."County",\'\')')
    m["cities"] = distinct_region('COALESCE(p."Province",\'\') || \'|\' || COALESCE(p."City",\'\')')
    try:
        city_rows = conn.execute(
            '''SELECT COUNT(*) AS c FROM "PostOfficeInformation" p
               JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
               WHERE p."DeletedAt" IS NULL AND (COALESCE(pm."Status_ri",0)=1 OR COALESCE(pm."Status_jing",0)=1)
               GROUP BY COALESCE(p."Province",''), COALESCE(p."City",'')'''
        ).fetchall()
        m["city_max_collected"] = max((int(r[0]) for r in city_rows), default=0)
    except Exception:
        m["city_max_collected"] = 0

    m["favorites"] = conn.execute(
        'SELECT COUNT(*) FROM "PostOfficeInformation" WHERE "DeletedAt" IS NULL AND COALESCE("Favorite",0) = 1'
    ).fetchone()[0] or 0
    m["images"] = conn.execute(
        '''SELECT COUNT(*) FROM "Image" img JOIN "PostOfficeInformation" p ON p."ID" = img."PostOfficeID"
           WHERE p."DeletedAt" IS NULL AND (img."DeletedAt" IS NULL OR img."DeletedAt" = '')'''
    ).fetchone()[0] or 0
    m["notes"] = conn.execute(
        '''SELECT COUNT(*) FROM "Postmark" pm JOIN "PostOfficeInformation" p ON p."ID" = pm."PostOfficeID"
           WHERE p."DeletedAt" IS NULL AND pm."DeletedAt" IS NULL AND TRIM(COALESCE(pm."Note",'')) != '' '''
    ).fetchone()[0] or 0
    m["jing_notes"] = conn.execute(
        '''SELECT COUNT(*) FROM "Postmark" pm JOIN "PostOfficeInformation" p ON p."ID" = pm."PostOfficeID"
           WHERE p."DeletedAt" IS NULL AND pm."DeletedAt" IS NULL AND pm."Status_jing" = 1
             AND TRIM(COALESCE(pm."JingInformation",'')) != '' '''
    ).fetchone()[0] or 0
    m["triple"] = conn.execute(
        '''SELECT COUNT(DISTINCT p."ID") FROM "PostOfficeInformation" p
           JOIN "Postmark" pm ON p."ID" = pm."PostOfficeID" AND pm."DeletedAt" IS NULL
           WHERE p."DeletedAt" IS NULL AND pm."Status_ri" = 1 AND pm."Status_jing" IN (1,2)
             AND EXISTS (SELECT 1 FROM "Image" img WHERE img."PostOfficeID" = p."ID"
                         AND (img."DeletedAt" IS NULL OR img."DeletedAt" = ''))'''
    ).fetchone()[0] or 0

    # 日志统计（用于打卡、归档、彩蛋）
    log_days: set[date] = set()
    night_events = 0
    kinds: dict[str, int] = {}
    years: set[int] = set()
    try:
        for row in conn.execute('SELECT "Ts", "Kind" FROM "SyncLog"'):
            ts, kind = row["Ts"], (row["Kind"] or "")
            kinds[kind] = kinds.get(kind, 0) + 1
            day = _parse_day(ts)
            if day:
                log_days.add(day)
                years.add(day.year)
            try:
                moment = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
                if moment.tzinfo is not None:
                    moment = moment.astimezone()
                if 0 <= moment.hour < 6:
                    night_events += 1
            except Exception:
                pass
    except Exception:
        pass
    try:
        for row in conn.execute('SELECT DISTINCT "Update_time" FROM "Postmark" WHERE "DeletedAt" IS NULL'):
            day = _parse_day(row[0])
            if day:
                log_days.add(day)
                years.add(day.year)
    except Exception:
        pass

    today = date.today()
    m["active_days"] = len(log_days)
    m["night_events"] = night_events
    m["years_active"] = len(years)
    m["backup_logs"] = kinds.get("backup", 0)
    m["sync_logs"] = kinds.get("sync", 0) + kinds.get("lan", 0)

    # 最长连续打卡 & 当前连续（允许今天未打卡时从昨天回看）
    longest = 0
    if log_days:
        ordered = sorted(log_days)
        run = 1
        longest = 1
        for prev, cur in zip(ordered, ordered[1:]):
            if (cur - prev).days == 1:
                run += 1
                longest = max(longest, run)
            else:
                run = 1
    current = 0
    cursor = today if today in log_days else today - timedelta(days=1)
    while cursor in log_days:
        current += 1
        cursor -= timedelta(days=1)
    m["streak_longest"] = longest
    m["streak_current"] = current
    return m


# (key, category, tier, title, desc, metric, target, unit, icon, secret)
SPECS = [
    # ---------------- 收集里程
    ("first", "collection", 1, "第一枚邮戳", "集到第一枚日戳或景戳", "total_collected", 1, "枚", "📮", False),
    ("ri10", "collection", 1, "十戳入门", "收集 10 枚日戳", "ri_done", 10, "枚", "🔟", False),
    ("ri50", "collection", 2, "跑戳达人", "收集 50 枚日戳", "ri_done", 50, "枚", "🏃", False),
    ("ri100", "collection", 3, "百戳成册", "收集 100 枚日戳", "ri_done", 100, "枚", "💯", False),
    ("ri250", "collection", 3, "日戳行家", "收集 250 枚日戳", "ri_done", 250, "枚", "📖", False),
    ("ri500", "collection", 4, "日戳大师", "收集 500 枚日戳", "ri_done", 500, "枚", "🏆", False),
    ("ri1000", "collection", 5, "千戳不倦", "收集 1000 枚日戳", "ri_done", 1000, "枚", "👑", False),
    ("jing5", "collection", 1, "初遇风景", "收集 5 枚风景戳", "jing_done", 5, "枚", "🌄", False),
    ("jing10", "collection", 2, "寻景十枚", "收集 10 枚风景戳", "jing_done", 10, "枚", "🏞️", False),
    ("jing50", "collection", 3, "景戳猎手", "收集 50 枚风景戳", "jing_done", 50, "枚", "🎯", False),
    ("jing100", "collection", 4, "百景图", "收集 100 枚风景戳", "jing_done", 100, "枚", "🖼️", False),
    ("jing250", "collection", 5, "风景收藏家", "收集 250 枚风景戳", "jing_done", 250, "枚", "🗻", False),
    ("total50", "collection", 1, "半百收藏", "日戳与景戳合计 50 枚", "total_collected", 50, "枚", "📦", False),
    ("total200", "collection", 2, "两百戳藏", "日戳与景戳合计 200 枚", "total_collected", 200, "枚", "🎁", False),
    ("total500", "collection", 3, "五百戳藏", "日戳与景戳合计 500 枚", "total_collected", 500, "枚", "🧰", False),
    ("total1000", "collection", 4, "千戳藏家", "日戳与景戳合计 1000 枚", "total_collected", 1000, "枚", "💎", False),
    ("total2000", "collection", 5, "两千戳藏", "日戳与景戳合计 2000 枚", "total_collected", 2000, "枚", "🌌", False),
    # ---------------- 地理足迹
    ("province3", "exploration", 1, "点亮三省", "在 3 个省级行政区留下邮戳", "province_lit", 3, "省", "📍", False),
    ("province10", "exploration", 2, "十省足迹", "点亮 10 个省级行政区", "province_lit", 10, "省", "🧭", False),
    ("province20", "exploration", 3, "二十省", "点亮 20 个省级行政区", "province_lit", 20, "省", "🗺️", False),
    ("province30", "exploration", 4, "三十省", "点亮 30 个省级行政区", "province_lit", 30, "省", "🌏", False),
    ("province31", "exploration", 5, "走遍神州", "点亮中国大陆全部 31 个省级行政区", "province_lit", 31, "省", "🇨🇳", False),
    ("city5", "exploration", 1, "五城印记", "在 5 个城市盖过戳", "cities", 5, "城", "🏙️", False),
    ("city20", "exploration", 2, "二十城", "在 20 个城市盖过戳", "cities", 20, "城", "🌆", False),
    ("city50", "exploration", 3, "五十城", "在 50 个城市盖过戳", "cities", 50, "城", "🌃", False),
    ("city100", "exploration", 4, "百城巡礼", "在 100 个城市盖过戳", "cities", 100, "城", "🚆", False),
    ("city200", "exploration", 5, "两百城", "在 200 个城市盖过戳", "cities", 200, "城", "✈️", False),
    ("county5", "exploration", 1, "五县足迹", "在 5 个不同区县盖过戳", "counties", 5, "县", "📌", False),
    ("county20", "exploration", 2, "二十县", "在 20 个不同区县盖过戳", "counties", 20, "县", "📎", False),
    ("county50", "exploration", 3, "五十县", "在 50 个不同区县盖过戳", "counties", 50, "县", "🧷", False),
    ("county100", "exploration", 4, "百县", "在 100 个不同区县盖过戳", "counties", 100, "县", "🗂️", False),
    ("county300", "exploration", 5, "三百县", "在 300 个不同区县盖过戳", "counties", 300, "县", "🏛️", False),
    ("county500", "exploration", 5, "五百县", "在 500 个不同区县盖过戳", "counties", 500, "县", "🧱", False),
    ("province_max10", "exploration", 1, "一省十戳", "在同一个省份集到 10 个网点", "province_max_collected", 10, "个", "🏔️", False),
    ("province_max50", "exploration", 2, "一省五十戳", "在同一个省份集到 50 个网点", "province_max_collected", 50, "个", "🌲", False),
    ("province_max200", "exploration", 4, "一省两百戳", "在同一个省份集到 200 个网点", "province_max_collected", 200, "个", "🏞️", False),
    ("city_max10", "exploration", 2, "同城十戳", "在同一个城市集到 10 个网点", "city_max_collected", 10, "个", "🏘️", False),
    ("city_max50", "exploration", 3, "同城五十戳", "在同一个城市集到 50 个网点", "city_max_collected", 50, "个", "🏙️", False),
    ("clear1", "exploration", 2, "省域大满贯", "完整集齐任意一个省的日戳与景戳", "province_clear", 1, "省", "🎖️", False),
    ("clear3", "exploration", 3, "三省通关", "完整集齐 3 个省份", "province_clear", 3, "省", "🥉", False),
    ("clear5", "exploration", 4, "五省通关", "完整集齐 5 个省份", "province_clear", 5, "省", "🥈", False),
    ("clear10", "exploration", 5, "十省通关", "完整集齐 10 个省份", "province_clear", 10, "省", "🥇", False),
    # ---------------- 集戳造诣
    ("double10", "mastery", 1, "双戳十局", "10 个网点日戳+景戳（或本局无景戳）均已完成", "completed", 10, "局", "✌️", False),
    ("double50", "mastery", 2, "双戳五十", "完成 50 个网点", "completed", 50, "局", "🤝", False),
    ("double100", "mastery", 3, "百局双戳", "完成 100 个网点", "completed", 100, "局", "🏅", False),
    ("double300", "mastery", 4, "双戳三百", "完成 300 个网点", "completed", 300, "局", "🎽", False),
    ("double500", "mastery", 5, "双戳五百", "完成 500 个网点", "completed", 500, "局", "🏆", False),
    ("rate10", "mastery", 1, "初成规模", "综合完成率达到 10%", "rate", 10, "%", "🌱", False),
    ("rate25", "mastery", 2, "四分之一版图", "综合完成率达到 25%", "rate", 25, "%", "🌿", False),
    ("rate50", "mastery", 3, "半壁江山", "综合完成率达到 50%", "rate", 50, "%", "🌳", False),
    ("rate75", "mastery", 4, "功成大半", "综合完成率达到 75%", "rate", 75, "%", "🌲", False),
    ("rate90", "mastery", 5, "九成圆满", "综合完成率达到 90%", "rate", 90, "%", "🌟", False),
    ("rate100", "mastery", 5, "完美收官", "综合完成率达到 100%", "rate", 100, "%", "💫", False),
    # ---------------- 坚持打卡
    ("days7", "dedication", 1, "一周不辍", "累计 7 天有跑戳或操作记录", "active_days", 7, "天", "📅", False),
    ("days30", "dedication", 2, "满月坚持", "累计 30 天有记录", "active_days", 30, "天", "🗓️", False),
    ("days100", "dedication", 3, "百日集戳", "累计 100 天有记录", "active_days", 100, "天", "📆", False),
    ("days365", "dedication", 4, "一年之约", "累计 365 天有记录", "active_days", 365, "天", "🎆", False),
    ("streak3", "dedication", 1, "三日连击", "连续 3 天有记录", "streak_longest", 3, "天", "⚡", False),
    ("streak7", "dedication", 2, "七日连击", "连续 7 天有记录", "streak_longest", 7, "天", "🔥", False),
    ("streak30", "dedication", 3, "月度全勤", "连续 30 天有记录", "streak_longest", 30, "天", "🌠", False),
    ("streak100", "dedication", 4, "百日连击", "连续 100 天有记录", "streak_longest", 100, "天", "☄️", False),
    # ---------------- 收藏整理
    ("fav5", "curation", 1, "心头好", "收藏 5 个想去的网点", "favorites", 5, "个", "⭐", False),
    ("fav20", "curation", 2, "心之所向", "收藏 20 个网点", "favorites", 20, "个", "💛", False),
    ("fav50", "curation", 3, "愿望清单", "收藏 50 个网点", "favorites", 50, "个", "📝", False),
    ("gallery10", "curation", 1, "戳卡收藏家", "上传 10 张戳卡图片", "images", 10, "张", "📷", False),
    ("gallery50", "curation", 2, "影像五十", "上传 50 张戳卡图片", "images", 50, "张", "🎞️", False),
    ("gallery100", "curation", 3, "百图藏册", "上传 100 张戳卡图片", "images", 100, "张", "🖼️", False),
    ("gallery300", "curation", 4, "影像博物馆", "上传 300 张戳卡图片", "images", 300, "张", "🏛️", False),
    ("note10", "curation", 1, "注解十枚", "为 10 个邮戳写下备注", "notes", 10, "枚", "✍️", False),
    ("note50", "curation", 2, "笔墨五十", "为 50 个邮戳写下备注", "notes", 50, "枚", "🖋️", False),
    ("note100", "curation", 3, "邮戳手记", "为 100 个邮戳写下备注", "notes", 100, "枚", "📔", False),
    ("jinginfo10", "curation", 1, "景戳有记", "记录 10 枚风景戳的图案信息", "jing_notes", 10, "枚", "🏞️", False),
    ("jinginfo50", "curation", 2, "景戳图鉴", "记录 50 枚风景戳的图案信息", "jing_notes", 50, "枚", "📗", False),
    ("jingscene25", "curation", 2, "景图图鉴", "累计记录 25 种风景戳图案", "jing_scenes", 25, "种", "🏞️", False),
    ("jingscene100", "curation", 3, "百景入册", "累计记录 100 种风景戳图案", "jing_scenes", 100, "种", "🌄", False),
    ("cardname10", "curation", 3, "戳卡有名", "为 10 种景图选择对应戳卡图片", "jing_cards", 10, "种", "🏷️", False),
    ("namedimg20", "curation", 4, "名归其位", "为 20 张上传图片设置自定义名称", "named_images", 20, "张", "📝", False),
    ("backup1", "curation", 1, "未雨绸缪", "完成 1 次数据库备份", "backup_logs", 1, "次", "💾", False),
    ("backup5", "curation", 2, "备份习惯", "完成 5 次数据库备份", "backup_logs", 5, "次", "🧳", False),
    ("sync5", "curation", 1, "同步达人", "完成 5 次多端同步或局域网互传", "sync_logs", 5, "次", "🔄", False),
    ("sync20", "curation", 2, "多端协同", "完成 20 次多端同步或局域网互传", "sync_logs", 20, "次", "📡", False),
    ("triple1", "curation", 2, "三全其美", "同一网点同时集齐日戳、景戳与戳卡图片", "triple", 1, "局", "🎨", False),
    # ---------------- 隐藏彩蛋
    ("secret_night", "secret", 2, "深夜邮差", "在凌晨 0 点到 6 点之间留下过操作记录", "night_events", 1, "次", "🌙", True),
    ("secret_years", "secret", 3, "时光收藏家", "在至少 2 个不同年份留下过记录", "years_active", 2, "年", "⏳", True),
    ("secret_streak7_end", "secret", 2, "收官不辍", "当前连续打卡达到 7 天", "streak_current", 7, "天", "🏁", True),
]

META_CATEGORIES = ["collection", "exploration", "mastery", "dedication", "curation"]


def compute_achievements(conn) -> dict:
    m = _collect_metrics(conn)
    items: list[dict] = []

    def make(key, category, tier, title, desc, current, target, unit, icon, secret=False):
        current = float(current or 0)
        if unit == "%":
            current = round(current, 1)
        else:
            current = int(current)
        target = float(target)
        unlocked = current >= target
        return {
            "key": key, "category": category, "category_label": CATEGORY_LABELS[category],
            "tier": tier, "tier_label": TIER_LABELS[tier], "points": TIER_POINTS[tier],
            "title": title, "desc": desc, "current": current, "target": int(target), "unit": unit,
            "progress": min(1.0, current / target if target else 0.0),
            "unlocked": unlocked, "icon": icon, "secret": secret,
        }

    for key, category, tier, title, desc, metric, target, unit, icon, secret in SPECS:
        items.append(make(key, category, tier, title, desc, m.get(metric, 0), target, unit, icon, secret))

    # ---------------- 终极荣耀（依赖前面的成就结果）
    base = list(items)
    unlocked_base = [a for a in base if a["unlocked"]]
    cat_totals: dict[str, list[dict]] = {}
    for a in base:
        cat_totals.setdefault(a["category"], []).append(a)

    def cat_unlocked(key: str) -> int:
        return sum(1 for a in cat_totals.get(key, []) if a["unlocked"])

    items.append(make("meta10", "meta", 2, "小有成就", "累计解锁 10 项成就", len(unlocked_base), 10, "项", "🎖️"))
    items.append(make("meta25", "meta", 3, "成就猎人", "累计解锁 25 项成就", len(unlocked_base), 25, "项", "🏹"))
    items.append(make("meta40", "meta", 4, "荣誉满墙", "累计解锁 40 项成就", len(unlocked_base), 40, "项", "🏛️"))
    items.append(make("meta55", "meta", 5, "成就大师", "累计解锁 55 项成就", len(unlocked_base), 55, "项", "💠"))
    well_rounded = sum(1 for c in META_CATEGORIES if cat_unlocked(c) > 0)
    items.append(make("meta_allround", "meta", 3, "全能藏家", "五个核心分类各至少解锁 1 项成就", well_rounded, len(META_CATEGORIES), "类", "🧩"))
    balanced = sum(1 for c in META_CATEGORIES if cat_totals.get(c) and
                   cat_unlocked(c) / len(cat_totals[c]) >= 0.5)
    items.append(make("meta_balanced", "meta", 5, "六边形藏家", "五个核心分类的成就完成率均达到 50%", balanced, len(META_CATEGORIES), "类", "🛡️"))
    items.append(make("meta_all", "meta", 5, "全成就达成", "解锁全部基础成就", len(unlocked_base), len(base), "项", "👑"))

    total = len(items)
    unlocked = sum(1 for a in items if a["unlocked"])
    points = sum(a["points"] for a in items if a["unlocked"])
    max_points = sum(a["points"] for a in items)

    categories = []
    for ckey, label, icon in CATEGORIES:
        group = [a for a in items if a["category"] == ckey]
        if not group:
            continue
        categories.append({
            "key": ckey, "label": label, "icon": icon,
            "total": len(group), "unlocked": sum(1 for a in group if a["unlocked"]),
            "points": sum(a["points"] for a in group if a["unlocked"]),
            "max_points": sum(a["points"] for a in group),
        })

    # 统计每档位数量（成就墙筛选/概览用）
    tiers = []
    for tier in (1, 2, 3, 4, 5):
        group = [a for a in items if a["tier"] == tier]
        tiers.append({
            "tier": tier, "label": TIER_LABELS[tier],
            "total": len(group), "unlocked": sum(1 for a in group if a["unlocked"]),
        })

    # 最近接近完成的成就（差一点就能解锁）
    upcoming = sorted(
        [a for a in items if not a["unlocked"]],
        key=lambda a: (-a["progress"], a["tier"]),
    )[:6]
    upcoming = [{k: a[k] for k in ("key", "title", "desc", "icon", "tier", "tier_label", "current", "target", "unit", "progress")}
                for a in upcoming]

    return {
        "items": items,
        "total": total,
        "unlocked": unlocked,
        "points": points,
        "max_points": max_points,
        "completion": round(unlocked / total * 100, 1) if total else 0.0,
        "level": level_info(points),
        "categories": categories,
        "tiers": tiers,
        "upcoming": upcoming,
    }