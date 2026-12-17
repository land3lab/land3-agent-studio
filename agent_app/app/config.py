# -*- coding: utf-8 -*-
"""중개사별 로컬 설정 관리 (agent_app/data/config.json)."""
import json
import re
from copy import deepcopy
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = APP_ROOT.parent
DATA_DIR = APP_ROOT / "data"
OUTPUT_DIR = APP_ROOT / "output"
CONFIG_PATH = DATA_DIR / "config.json"

DEFAULT_CONFIG = {
    "profile": {
        "office_name": "미스터홈즈부동산중개 관악센터",
        "agent_name": "길문수 공인중개사",
        "region": "관악구",
        "phone": "02-0000-0000",
        "tone": "친근한 동네 상담",
        "brand_color": "#F77235",
        "voice": "male_expert",
        "closing_line": "궁금한 점은 언제든 편하게 문의해 주세요.",
    },
    "collector": {
        "source_mode": "auto",
        "remote_base": "https://raw.githubusercontent.com/land3lab/land3-agent-studio/main/packs",
    },
    "ai": {
        "provider": "gemini",
        "api_key": "",
        "model": "",
        "auto_daily": False,
        "auto_time": "08:00",
        "publish_time": "09:30",
    },
    "channels": {
        "naver": {"enabled": True, "blog_id": "", "category": "부동산 브리핑"},
        "blogger": {"enabled": False, "blog_id": "", "oauth_json": ""},
        "instagram": {"enabled": False, "user_id": "", "access_token": ""},
        "youtube": {"enabled": False, "oauth_json": ""},
        "media_host": {"vercel_token": "", "project_name": ""},
    },
    "schedule": {
        "daily_time": "09:30",
        "reels_time": "18:00",
    },
}


def _deep_merge(base, override):
    out = deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        save(DEFAULT_CONFIG)
        return deepcopy(DEFAULT_CONFIG)
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return _deep_merge(DEFAULT_CONFIG, raw)
    except Exception:
        return deepcopy(DEFAULT_CONFIG)


def _normalize(cfg: dict) -> dict:
    ch = cfg.get("channels") or {}
    # 블로거 주소를 통째로 붙여넣어도 19자리 숫자 Blog ID만 자동 추출
    bid = str((ch.get("blogger") or {}).get("blog_id") or "").strip()
    if bid and not bid.isdigit():
        m = re.search(r"/(\d{10,25})\b", bid) or re.search(r"\b(\d{15,25})\b", bid)
        if m:
            ch["blogger"]["blog_id"] = m.group(1)
    # 네이버 블로그 주소를 통째로 붙여넣어도 아이디만 자동 추출
    nid = str((ch.get("naver") or {}).get("blog_id") or "").strip()
    if "blog.naver.com/" in nid:
        m = re.search(r"blog\.naver\.com/([A-Za-z0-9_-]+)", nid)
        if m:
            ch["naver"]["blog_id"] = m.group(1)
    return cfg


def save(cfg: dict) -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    merged = _normalize(_deep_merge(DEFAULT_CONFIG, cfg))
    tmp = CONFIG_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CONFIG_PATH)
    return merged
