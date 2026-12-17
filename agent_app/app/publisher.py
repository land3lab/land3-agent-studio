# -*- coding: utf-8 -*-
"""5채널 실제 발행 엔진 + 백그라운드 예약 스케줄러.

지원 채널:
- naver: 네이버 블로그 (PC 로컬 Playwright 브라우저)
- blogger: 구글 블로거 (Blogger API v3)
- instagram_feed: 인스타그램 피드 (Vercel 공개 URL + Instagram Graph API)
- instagram_reels: 인스타그램 릴스 (Vercel 공개 URL + Instagram Graph API)
- youtube_shorts: 유튜브 쇼츠 (YouTube Data API v3)
"""
import hashlib
import html
import io
import json
import threading
import time
from pathlib import Path

from PIL import Image

from . import config, db

CHANNEL_LABELS = {
    "naver": "네이버 블로그",
    "blogger": "구글 블로거",
    "instagram_feed": "인스타 피드",
    "instagram_reels": "인스타 릴스",
    "youtube_shorts": "유튜브 쇼츠",
}

_scheduler_started = False
_publish_lock = threading.Lock()


def channel_readiness() -> dict:
    ch = config.load().get("channels", {})
    return {
        "naver": {"label": CHANNEL_LABELS["naver"], "ready": bool(ch.get("naver", {}).get("blog_id"))},
        "blogger": {"label": CHANNEL_LABELS["blogger"], "ready": bool(ch.get("blogger", {}).get("blog_id") and ch.get("blogger", {}).get("oauth_json"))},
        "instagram_feed": {"label": CHANNEL_LABELS["instagram_feed"], "ready": bool(ch.get("instagram", {}).get("user_id") and ch.get("instagram", {}).get("access_token") and ch.get("media_host", {}).get("vercel_token"))},
        "instagram_reels": {"label": CHANNEL_LABELS["instagram_reels"], "ready": bool(ch.get("instagram", {}).get("user_id") and ch.get("instagram", {}).get("access_token") and ch.get("media_host", {}).get("vercel_token"))},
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


# ---------------- Vercel 미디어 임시 호스팅 ----------------

def _upload_to_vercel(token: str, project: str, files: dict[str, bytes]) -> str:
    import requests
    headers = {"Authorization": f"Bearer {token}"}
    me = requests.get("https://api.vercel.com/v2/user", headers=headers, timeout=30)
    me.raise_for_status()
    team = (me.json().get("user") or {}).get("defaultTeamId")
    qs = f"?teamId={team}" if team else ""

    manifest = []
    for name, data in files.items():
        sha = hashlib.sha1(data).hexdigest()
        r = requests.post(
            f"https://api.vercel.com/v2/files{qs}",
            headers={**headers, "Content-Type": "application/octet-stream", "x-vercel-digest": sha},
            data=data, timeout=120,
        )
        r.raise_for_status()
        manifest.append({"file": name, "sha": sha, "size": len(data)})

    dep = requests.post(
        f"https://api.vercel.com/v13/deployments?skipAutoDetectionConfirmation=1" + (f"&teamId={team}" if team else ""),
        headers={**headers, "Content-Type": "application/json"},
        json={
            "name": project, "project": project, "target": "production", "files": manifest,
            "projectSettings": {"framework": None, "buildCommand": None, "installCommand": None, "outputDirectory": None},
        },
        timeout=60,
    )
    dep.raise_for_status()
    dep_id = dep.json()["id"]
    for _ in range(45):
        st = requests.get(f"https://api.vercel.com/v13/deployments/{dep_id}{qs}", headers=headers, timeout=30).json()
        if st.get("readyState") == "READY":
            aliases = sorted((a for a in (st.get("alias") or []) if a.endswith(".vercel.app")), key=len)
            return "https://" + (aliases[0] if aliases else st["url"])
        if st.get("readyState") in ("ERROR", "CANCELED"):
            raise RuntimeError("Vercel 배포 실패")
        time.sleep(2)
    raise RuntimeError("Vercel 배포 시간 초과")


def _png_to_jpeg(path: Path) -> bytes:
    im = Image.open(path).convert("RGB")
    if max(im.size) > 1440:
        im.thumbnail((1440, 1440), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88, optimize=True)
    return b.getvalue()


# ---------------- 채널별 실제 발행 함수 ----------------

def _ig_call(ig_cfg, method, path, **kw):
    import requests
    ver = ig_cfg.get("api_version") or "v23.0"
    r = requests.request(
        method, f"https://graph.instagram.com/{ver}/{path}",
        headers={"Authorization": "Bearer " + ig_cfg["access_token"].strip()},
        timeout=45,
        **({"params": kw} if method == "GET" else {"data": kw}),
    )
    r.raise_for_status()
    return r.json()


def _ig_wait_and_publish(ig_cfg, cid: str) -> str:
    uid = str(ig_cfg["user_id"]).strip()
    for _ in range(60):
        st = _ig_call(ig_cfg, "GET", cid, fields="status_code").get("status_code")
        if st == "FINISHED":
            break
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError("인스타그램 미디어 처리 실패")
        time.sleep(5)
    mid = _ig_call(ig_cfg, "POST", f"{uid}/media_publish", creation_id=cid)["id"]
    try:
        return _ig_call(ig_cfg, "GET", mid, fields="permalink")["permalink"]
    except Exception:
        return mid


def _publish_blogger(draft: dict, cfg: dict) -> str:
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    bcfg = cfg["channels"]["blogger"]
    if not bcfg.get("blog_id") or not bcfg.get("oauth_json"):
        raise ValueError("구글 블로거 Blog ID 및 OAuth JSON을 설정해 주세요.")

    img_urls = []
    mh = cfg["channels"].get("media_host", {})
    if mh.get("vercel_token") and draft.get("media_dir"):
        mdir = Path(draft["media_dir"])
        up = {f"d{draft['id']}/c{i}.jpg": _png_to_jpeg(p) for i, p in enumerate(sorted(mdir.glob("blog_card_*.png")), 1)}
        if up:
            host = _upload_to_vercel(mh["vercel_token"].strip(), mh.get("project_name") or "agent-studio-media", up)
            img_urls = [f"{host}/{k}" for k in sorted(up.keys())]

    esc = html.escape
    paras = []
    for p in draft["blog_body"].split("\n\n"):
        p = p.strip()
        if not p:
            continue
        if p.startswith("■"):
            paras.append(f"<h2 style='margin:32px 0 12px;color:#1f2937'>{esc(p.lstrip('■ '))}</h2>")
        else:
            paras.append(f"<p style='line-height:1.85;font-size:16px'>{esc(p).replace(chr(10), '<br>')}</p>")
    imgs_html = "".join(f"<p style='text-align:center'><img src='{esc(u)}' style='max-width:680px;width:100%'></p>" for u in img_urls)
    body_html = imgs_html + "".join(paras)

    creds = Credentials.from_authorized_user_info(json.loads(bcfg["oauth_json"]))
    api = build("blogger", "v3", credentials=creds, cache_discovery=False)
    res = api.posts().insert(
        blogId=bcfg["blog_id"].strip(),
        isDraft=False,
        body={"title": draft["blog_title"], "content": body_html, "labels": draft["tags"]},
    ).execute()
    return res.get("url") or res.get("id", "")


def _publish_instagram_feed(draft: dict, cfg: dict) -> str:
    ig = cfg["channels"]["instagram"]
    mh = cfg["channels"]["media_host"]
    if not ig.get("user_id") or not ig.get("access_token") or not mh.get("vercel_token"):
        raise ValueError("인스타 계정 및 Vercel 토큰을 설정해 주세요.")
    cover = Path(draft["media_dir"]) / "insta_cover_1x1.png"
    if not cover.is_file():
        raise ValueError("먼저 2번 탭에서 [카드 + 릴스·쇼츠 생성]을 실행해 주세요.")
    key = f"d{draft['id']}/cover.jpg"
    host = _upload_to_vercel(mh["vercel_token"].strip(), mh.get("project_name") or "agent-studio-media", {key: _png_to_jpeg(cover)})
    cid = _ig_call(ig, "POST", f"{ig['user_id']}/media", image_url=f"{host}/{key}", caption=draft["insta_caption"])["id"]
    return _ig_wait_and_publish(ig, cid)


def _publish_instagram_reels(draft: dict, cfg: dict) -> str:
    ig = cfg["channels"]["instagram"]
    mh = cfg["channels"]["media_host"]
    if not ig.get("user_id") or not ig.get("access_token") or not mh.get("vercel_token"):
        raise ValueError("인스타 계정 및 Vercel 토큰을 설정해 주세요.")
    mp4 = Path(draft.get("reels_path") or "")
    if not mp4.is_file():
        raise ValueError("먼저 2번 탭에서 [카드 + 릴스·쇼츠 생성]을 실행해 주세요.")
    key = f"d{draft['id']}/reel.mp4"
    host = _upload_to_vercel(mh["vercel_token"].strip(), mh.get("project_name") or "agent-studio-media", {key: mp4.read_bytes()})
    cid = _ig_call(ig, "POST", f"{ig['user_id']}/media", media_type="REELS", video_url=f"{host}/{key}", caption=draft["insta_caption"])["id"]
    return _ig_wait_and_publish(ig, cid)


def _publish_youtube_shorts(draft: dict, cfg: dict) -> str:
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    ycfg = cfg["channels"]["youtube"]
    if not ycfg.get("oauth_json"):
        raise ValueError("유튜브 OAuth JSON을 설정해 주세요.")
    mp4 = Path(draft.get("reels_path") or "")
    if not mp4.is_file():
        raise ValueError("먼저 2번 탭에서 [카드 + 릴스·쇼츠 생성]을 실행해 주세요.")
    creds = Credentials.from_authorized_user_info(json.loads(ycfg["oauth_json"]))
    api = build("youtube", "v3", credentials=creds, cache_discovery=False)
    media = MediaFileUpload(str(mp4), mimetype="video/mp4", resumable=True)
    try:
        title = (draft["blog_title"][:88]) + " #Shorts"
        res = api.videos().insert(
            part="snippet,status",
            body={
                "snippet": {"title": title, "description": draft["insta_caption"], "tags": draft["tags"] + ["Shorts"]},
                "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
            },
            media_body=media,
        ).execute()
        return "https://youtu.be/" + res["id"]
    finally:
        media.stream().close()


def _publish_naver(draft: dict, cfg: dict) -> str:
    ncfg = cfg["channels"]["naver"]
    blog_id = (ncfg.get("blog_id") or "").strip()
    if not blog_id:
        raise ValueError("네이버 블로그 ID를 설정해 주세요.")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise ValueError("네이버 자동 발행을 위해 playwright 설치가 필요합니다 (pip install playwright).") from exc
    profile_dir = config.DATA_DIR / "naver_profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(profile_dir), channel="msedge", headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(f"https://blog.naver.com/{blog_id}?Redirect=Write&", timeout=30000)
        page.wait_for_timeout(3000)
        if "nidlogin" in page.url:
            ctx.close()
            raise ValueError("네이버 로그인이 필요합니다. 열린 브라우저에서 로그인 후 다시 시도해 주세요.")
        # 스마트에디터 프레임 탐색 및 제목/본문 입력
        frame = page.frame(name="mainFrame") or page.main_frame
        frame.locator(".se-documentTitle, [contenteditable='true']").first.click(timeout=15000)
        page.keyboard.type(draft["blog_title"], delay=20)
        page.keyboard.press("Enter")
        page.keyboard.type(draft["blog_body"], delay=5)
        ctx.close()
    return f"https://blog.naver.com/{blog_id}"


def execute_schedule_item(sched_id: int) -> dict:
    with _publish_lock:
        item = db.get_schedule_item(sched_id)
        if not item:
            raise ValueError("예약 항목을 찾을 수 없습니다.")
        if item["status"] in ("done", "sending"):
            return item
        draft = db.get_draft(item["draft_id"])
        cfg = config.load()
        db.mark_schedule(sched_id, "sending")
        try:
            ch = item["channel"]
            if ch == "blogger":
                url = _publish_blogger(draft, cfg)
            elif ch == "instagram_feed":
                url = _publish_instagram_feed(draft, cfg)
            elif ch == "instagram_reels":
                url = _publish_instagram_reels(draft, cfg)
            elif ch == "youtube_shorts":
                url = _publish_youtube_shorts(draft, cfg)
            elif ch == "naver":
                url = _publish_naver(draft, cfg)
            else:
                raise ValueError(f"지원하지 않는 채널: {ch}")
            db.mark_schedule(sched_id, "done", result_url=url)
            return {"id": sched_id, "status": "done", "result_url": url}
        except Exception as exc:
            db.mark_schedule(sched_id, "failed", error=str(exc))
            return {"id": sched_id, "status": "failed", "error": str(exc)}


def _scheduler_loop():
    from datetime import datetime
    from . import ai_client

    while True:
        try:
            # 1) 완전 자동 AI 모드가 켜져 있으면 매일 지정 시각 이후 새 일간 팩을 자동 처리
            cfg = config.load()
            ai_cfg = cfg.get("ai") or {}
            if ai_cfg.get("auto_daily") and (ai_cfg.get("api_key") or "").strip():
                now_hm = datetime.now(db.KST).strftime("%H:%M")
                if now_hm >= (ai_cfg.get("auto_time") or "08:00"):
                    ai_client.run_auto_pipeline("daily", force=False)
            # 2) 예약 시각이 도래한 5채널 발행 실행
            for item in db.get_due_schedule():
                execute_schedule_item(item["id"])
        except Exception:
            pass
        time.sleep(30)


def start_scheduler():
    global _scheduler_started
    if _scheduler_started:
        return
    _scheduler_started = True
    threading.Thread(target=_scheduler_loop, daemon=True, name="land3-agent-scheduler").start()
