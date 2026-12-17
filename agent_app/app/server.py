# -*- coding: utf-8 -*-
"""LAND3 Agent Studio 로컬 웹 대시보드 서버 (http://127.0.0.1:8787)."""
import json
import mimetypes
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import ai_client, config, db, media_renderer, pack_sync, prompt_builder, publisher

WEB_DIR = config.APP_ROOT / "web"
PORT = 8789


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}

    def _send_file(self, path: Path):
        if not path.is_file():
            self.send_error(404)
            return
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        p = parsed.path

        if p == "/" or p == "/index.html":
            return self._send_file(WEB_DIR / "index.html")
        if p.startswith("/output/"):
            rel = urllib.parse.unquote(p[len("/output/"):]).lstrip("/")
            target = (config.OUTPUT_DIR / rel).resolve()
            if str(target).startswith(str(config.OUTPUT_DIR.resolve())):
                return self._send_file(target)
            return self.send_error(403)
        if p == "/api/health":
            return self._send_json({"ok": True, "app": "LAND3 Agent Studio"})
        if p == "/api/config":
            return self._send_json(config.load())
        if p == "/api/packs":
            cycle = (qs.get("cycle") or ["daily"])[0]
            region = config.load()["profile"].get("region", "")
            return self._send_json(pack_sync.get_pack(cycle, region_hint=region))
        if p == "/api/drafts":
            return self._send_json({"drafts": db.list_drafts()})
        if p == "/api/schedule":
            return self._send_json({
                "channels": publisher.channel_readiness(),
                "items": db.list_schedule(),
            })
        self.send_error(404)

    def do_POST(self):
        p = urllib.parse.urlparse(self.path).path
        try:
            body = self._read_json()
            if p == "/api/config":
                return self._send_json(config.save(body))
            if p == "/api/prompt":
                cfg = config.load()
                prompt = prompt_builder.build_prompt(
                    cfg["profile"],
                    body.get("cycle", "daily"),
                    body.get("items") or [],
                    body.get("custom_note", ""),
                )
                return self._send_json({"prompt": prompt})
            if p == "/api/drafts":
                parsed_ai = prompt_builder.parse_ai_output(body.get("raw_ai_output", ""))
                draft_id = db.create_draft(
                    body.get("pack_id", "manual"),
                    body.get("cycle", "daily"),
                    body.get("topic", parsed_ai["blog_title"]),
                    parsed_ai,
                )
                return self._send_json({"ok": True, "draft_id": draft_id, "draft": db.get_draft(draft_id)})
            if p == "/api/render":
                draft_id = int(body["draft_id"])
                draft = db.get_draft(draft_id)
                if not draft:
                    return self._send_json({"error": "원고를 찾을 수 없습니다."}, 404)
                profile = config.load()["profile"]
                out_dir = config.OUTPUT_DIR / f"draft_{draft_id:03d}"
                cards = media_renderer.render_blog_cards(draft, profile, out_dir)
                reels_mp4 = ""
                if body.get("with_reels", True):
                    reels_mp4 = str(media_renderer.render_reels_video(draft, profile, out_dir))
                db.update_draft_media(draft_id, str(out_dir), reels_mp4)
                return self._send_json({
                    "ok": True,
                    "media_dir": str(out_dir),
                    "cards": [f"/output/draft_{draft_id:03d}/{c.name}" for c in cards],
                    "reels_url": f"/output/draft_{draft_id:03d}/{Path(reels_mp4).name}" if reels_mp4 else "",
                })
            if p == "/api/schedule":
                res = publisher.schedule_draft(
                    int(body["draft_id"]),
                    body.get("channels") or [],
                    body.get("scheduled_at", ""),
                )
                return self._send_json({"ok": True, **res})
            if p == "/api/publish-now":
                res = publisher.execute_schedule_item(int(body["schedule_id"]))
                return self._send_json({"ok": res.get("status") == "done", **res})
            if p == "/api/ai-generate":
                cfg = config.load()
                prompt = prompt_builder.build_prompt(
                    cfg["profile"],
                    body.get("cycle", "daily"),
                    body.get("items") or [],
                    body.get("custom_note", ""),
                )
                raw = ai_client.generate_with_api(prompt, cfg.get("ai") or {})
                parsed_ai = prompt_builder.parse_ai_output(raw)
                draft_id = db.create_draft(
                    body.get("pack_id", "auto"),
                    body.get("cycle", "daily"),
                    parsed_ai["blog_title"],
                    parsed_ai,
                )
                return self._send_json({"ok": True, "draft_id": draft_id, "draft": db.get_draft(draft_id)})
            if p == "/api/auto-run-now":
                res = ai_client.run_auto_pipeline(body.get("cycle", "daily"), force=bool(body.get("force", True)))
                return self._send_json(res)
            if p == "/api/drafts/delete":
                db.delete_draft(int(body["draft_id"]))
                return self._send_json({"ok": True})
            if p == "/api/schedule/delete":
                db.delete_schedule(int(body["schedule_id"]))
                return self._send_json({"ok": True})
            if p == "/api/schedule/clear":
                db.clear_all_schedule()
                return self._send_json({"ok": True})
            self.send_error(404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, 400)


def run(open_browser: bool = True):
    db.init_db()
    config.load()
    url = f"http://127.0.0.1:{PORT}"
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        # 이미 서버가 실행 중이면 브라우저만 바로 연다
        print(f"이미 실행 중입니다: {url}", flush=True)
        if open_browser:
            webbrowser.open(url)
        return
    publisher.start_scheduler()
    print(f"LAND3 Agent Studio 실행 중: {url}", flush=True)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    import sys
    run(open_browser="--no-browser" not in sys.argv)
