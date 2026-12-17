# -*- coding: utf-8 -*-
"""선택형 완전 자동 AI 모듈 (Gemini · OpenAI · Claude API 지원, 추가 패키지 불필요).

- API 키가 없는 동문: 기존대로 1번 탭에서 [프롬프트 복사 → 내 유료 AI 앱 붙여넣기] (추가 과금 0원)
- API 키를 입력한 동문: 원클릭 자동 생성 또는 매일 새 자료팩 도착 시 [원고→카드·릴스→5채널 예약] 100% 완전 자동 실행
"""
import json
import urllib.error
import urllib.request
from datetime import datetime

from . import config, db, media_renderer, pack_sync, prompt_builder, publisher

DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-haiku-latest",
}


def _post_json(url: str, headers: dict, payload: dict, timeout: int = 90) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:260]
        raise RuntimeError(f"AI API 오류 ({e.code}): {detail}") from e


def generate_with_api(prompt: str, ai_cfg: dict) -> str:
    provider = (ai_cfg.get("provider") or "gemini").strip().lower()
    api_key = (ai_cfg.get("api_key") or "").strip()
    if not api_key:
        raise ValueError("4번 탭 [내 사무소 설정]에서 AI API 키를 먼저 입력해 주세요.")
    model = (ai_cfg.get("model") or "").strip() or DEFAULT_MODELS.get(provider, "gemini-2.5-flash")

    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        res = _post_json(url, {}, {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.7},
        })
        cands = res.get("candidates") or []
        parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            raise RuntimeError("Gemini 응답이 비어 있습니다.")
        return text

    if provider == "openai":
        res = _post_json(
            "https://api.openai.com/v1/chat/completions",
            {"Authorization": f"Bearer {api_key}"},
            {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.7},
        )
        return res["choices"][0]["message"]["content"].strip()

    if provider == "anthropic":
        res = _post_json(
            "https://api.anthropic.com/v1/messages",
            {"x-api-key": api_key, "anthropic-version": "2023-06-01"},
            {"model": model, "max_tokens": 3000, "messages": [{"role": "user", "content": prompt}]},
        )
        return "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text").strip()

    raise ValueError(f"지원하지 않는 AI 제공사: {provider}")


def run_auto_pipeline(cycle: str = "daily", force: bool = False) -> dict:
    """최신 자료팩 → AI 원고 생성 → 카드·릴스 렌더링 → 연결된 채널 자동 예약까지 한 번에 실행."""
    cfg = config.load()
    ai_cfg = cfg.get("ai") or {}
    if not (ai_cfg.get("api_key") or "").strip():
        return {"skipped": True, "reason": "API 키 미설정"}

    profile = cfg["profile"]
    pack = pack_sync.get_pack(cycle, region_hint=profile.get("region", ""))
    pack_id = pack.get("pack_id", "")
    items = (pack.get("items") or [])[:2]
    if not pack_id or not items:
        return {"skipped": True, "reason": "수집된 자료팩 없음"}

    if not force and db.has_draft_for_pack(pack_id):
        return {"skipped": True, "reason": f"이미 처리된 자료팩 ({pack_id})"}

    prompt = prompt_builder.build_prompt(profile, cycle, items)
    raw = generate_with_api(prompt, ai_cfg)
    parsed = prompt_builder.parse_ai_output(raw)
    draft_id = db.create_draft(pack_id, cycle, parsed["blog_title"], parsed)
    draft = db.get_draft(draft_id)

    out_dir = config.OUTPUT_DIR / f"draft_{draft_id:03d}"
    media_renderer.render_blog_cards(draft, profile, out_dir)
    mp4 = media_renderer.render_reels_video(draft, profile, out_dir)
    db.update_draft_media(draft_id, str(out_dir), str(mp4))

    ready_chs = [k for k, v in publisher.channel_readiness().items() if v["ready"]]
    pub_time = (ai_cfg.get("publish_time") or "09:30").strip()
    today_str = datetime.now(db.KST).strftime("%Y-%m-%d")
    scheduled_at = f"{today_str} {pub_time}:00"
    if ready_chs:
        publisher.schedule_draft(draft_id, ready_chs, scheduled_at)

    return {
        "ok": True,
        "draft_id": draft_id,
        "pack_id": pack_id,
        "title": parsed["blog_title"],
        "scheduled_channels": ready_chs,
        "scheduled_at": scheduled_at if ready_chs else "",
    }
