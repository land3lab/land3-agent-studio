# -*- coding: utf-8 -*-
"""5채널 예약 관리 및 발행 인터페이스.

지원 채널:
- naver: 네이버 블로그 (PC 로컬 브라우저)
- blogger: 구글 블로거 (Blogger API v3)
- instagram_feed: 인스타그램 피드 (Instagram Graph API)
- instagram_reels: 인스타그램 릴스 (Instagram Graph API)
- youtube_shorts: 유튜브 쇼츠 (YouTube Data API v3)
"""
from . import config, db

CHANNEL_LABELS = {
    "naver": "네이버 블로그",
    "blogger": "구글 블로거",
    "instagram_feed": "인스타 피드",
    "instagram_reels": "인스타 릴스",
    "youtube_shorts": "유튜브 쇼츠",
}


def channel_readiness() -> dict:
    ch = config.load().get("channels", {})
    return {
        "naver": {"label": CHANNEL_LABELS["naver"], "ready": bool(ch.get("naver", {}).get("blog_id"))},
        "blogger": {"label": CHANNEL_LABELS["blogger"], "ready": bool(ch.get("blogger", {}).get("blog_id") and ch.get("blogger", {}).get("oauth_json"))},
        "instagram_feed": {"label": CHANNEL_LABELS["instagram_feed"], "ready": bool(ch.get("instagram", {}).get("access_token"))},
        "instagram_reels": {"label": CHANNEL_LABELS["instagram_reels"], "ready": bool(ch.get("instagram", {}).get("access_token") and ch.get("media_host", {}).get("vercel_token"))},
        "youtube_shorts": {"label": CHANNEL_LABELS["youtube_shorts"], "ready": bool(ch.get("youtube", {}).get("oauth_json"))},
    }


def schedule_draft(draft_id: int, channels: list[str], scheduled_at: str) -> dict:
    valid = [c for c in channels if c in CHANNEL_LABELS]
    if not valid:
        raise ValueError("발행할 채널을 하나 이상 선택해 주세요.")
    draft = db.get_draft(draft_id)
    if not draft:
        raise ValueError("해당 원고를 찾을 수 없습니다.")
    db.add_schedule(draft_id, valid, scheduled_at)
    return {"draft_id": draft_id, "channels": valid, "scheduled_at": scheduled_at}
