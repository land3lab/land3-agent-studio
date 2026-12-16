# -*- coding: utf-8 -*-
"""중앙 일·주·월 부동산 자료수집기.

100명의 동문 공인중개사 앱이 무료로 내려받아 쓸 수 있도록
일간(daily) · 주간(weekly) · 월간(monthly) 팩트 데이터팩(JSON)을 생성한다.

실행:
  python collector/collect.py --cycle daily
  python collector/collect.py --cycle weekly
  python collector/collect.py --cycle monthly
  python collector/collect.py --cycle all
"""
import argparse
import hashlib
import html
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
PACKS_DIR = ROOT / "packs"

SEOUL_GU = [
    "강남구", "강동구", "강북구", "강서구", "관악구", "광진구", "구로구", "금천구",
    "노원구", "도봉구", "동대문구", "동작구", "마포구", "서대문구", "서초구", "성동구",
    "성북구", "송파구", "양천구", "영등포구", "용산구", "은평구", "종로구", "중구", "중랑구",
]

FEEDS = [
    ("정비사업", "서울 재개발 OR 재건축 OR 신통기획 OR 모아타운"),
    ("정책·세금", "국토교통부 부동산 정책 OR 양도세 OR 취득세 OR 대출규제"),
    ("시장·임대차", "서울 아파트 실거래가 OR 전세 OR 청약"),
]


def google_news_rss(query: str, days: int = 3, limit: int = 12):
    q = f"{query} when:{days}d"
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(q)}&hl=ko&gl=KR&ceid=KR:ko"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "LAND3-Collector/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            content = resp.read()
        root = ET.fromstring(content)
    except Exception as exc:
        print(f"[WARN] RSS fetch failed ({query[:20]}): {exc}")
        return []

    items = []
    for it in root.findall(".//item")[:limit]:
        title = html.unescape((it.findtext("title") or "").strip())
        # Remove trailing ' - 언론사명' for clean topic title, keep source separately
        source = ""
        if " - " in title:
            title, source = title.rsplit(" - ", 1)
        link = (it.findtext("link") or "").strip()
        pub = (it.findtext("pubDate") or "").strip()
        desc = html.unescape(re.sub(r"<[^>]+>", " ", (it.findtext("description") or "")))
        desc = re.sub(r"\s+", " ", desc).strip()[:240]
        districts = [g for g in SEOUL_GU if g in title or g in desc or g[:-1] in title]
        items.append({
            "id": hashlib.sha1((title + link).encode("utf-8")).hexdigest()[:10],
            "title": title.strip(),
            "source": source.strip(),
            "published_at": pub,
            "summary": desc,
            "url": link,
            "districts": districts,
        })
    return items


def collect_items(days: int, per_feed: int):
    seen, out = set(), []
    for category, query in FEEDS:
        for it in google_news_rss(query, days=days, limit=per_feed):
            key = re.sub(r"\s+", "", it["title"])[:32]
            if key in seen or not it["title"]:
                continue
            seen.add(key)
            it["category"] = category
            out.append(it)
    return out


def build_pack(cycle: str, now: datetime):
    if cycle == "daily":
        days, per_feed, max_items = 2, 8, 12
        pack_id = f"daily_{now:%Y-%m-%d}"
        label = f"일간 부동산 브리핑 ({now:%Y.%m.%d})"
    elif cycle == "weekly":
        days, per_feed, max_items = 7, 12, 20
        iso_year, iso_week, _ = now.isocalendar()
        pack_id = f"weekly_{iso_year}-W{iso_week:02d}"
        label = f"주간 부동산 요약 ({iso_year}년 {iso_week}주차)"
    elif cycle == "monthly":
        days, per_feed, max_items = 30, 15, 25
        pack_id = f"monthly_{now:%Y-%m}"
        label = f"월간 시장 리포트 ({now:%Y년 %m월})"
    else:
        raise ValueError(f"Unknown cycle: {cycle}")

    items = collect_items(days=days, per_feed=per_feed)[:max_items]
    # Fallback evergreen seed if offline/empty so app always works
    if not items:
        items = [{
            "id": "seed0001",
            "category": "정비사업",
            "title": "재개발·재건축 구역 매수 전 권리산정기준일과 조합원 자격 확인 필수",
            "source": "LAND3 기본 자료",
            "published_at": now.isoformat(),
            "summary": "정비구역 지정 전후 거래 시 권리산정기준일, 토지 면적, 세대 요건을 반드시 확인해야 현금청산 위험을 피할 수 있습니다.",
            "url": "",
            "districts": [],
        }]

    district_counts = {}
    for it in items:
        for g in it["districts"]:
            district_counts[g] = district_counts.get(g, 0) + 1

    pack = {
        "pack_id": pack_id,
        "cycle": cycle,
        "label": label,
        "collected_at": now.isoformat(timespec="seconds"),
        "item_count": len(items),
        "hot_districts": sorted(district_counts.items(), key=lambda x: -x[1])[:8],
        "items": items,
    }
    PACKS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = PACKS_DIR / f"{pack_id}.json"
    out_file.write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
    return pack, out_file.name


def update_index(built):
    idx_path = PACKS_DIR / "index.json"
    idx = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.exists() else {"latest": {}, "packs": []}
    by_id = {p["pack_id"]: p for p in idx.get("packs", [])}
    for pack, fname in built:
        meta = {
            "pack_id": pack["pack_id"],
            "cycle": pack["cycle"],
            "label": pack["label"],
            "file": fname,
            "collected_at": pack["collected_at"],
            "item_count": pack["item_count"],
        }
        idx["latest"][pack["cycle"]] = meta
        by_id[pack["pack_id"]] = meta
    idx["packs"] = sorted(by_id.values(), key=lambda x: x["collected_at"], reverse=True)[:60]
    idx["updated_at"] = datetime.now(KST).isoformat(timespec="seconds")
    idx_path.write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycle", choices=["daily", "weekly", "monthly", "all"], default="daily")
    args = ap.parse_args()

    now = datetime.now(KST)
    cycles = ["daily", "weekly", "monthly"] if args.cycle == "all" else [args.cycle]
    built = []
    for c in cycles:
        pack, fname = build_pack(c, now)
        built.append((pack, fname))
        print(f"[OK] {c}: {fname} ({pack['item_count']} items)")
    update_index(built)
    print(f"[OK] Updated {PACKS_DIR / 'index.json'}")


if __name__ == "__main__":
    main()
