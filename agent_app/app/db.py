# -*- coding: utf-8 -*-
"""로컬 SQLite DB (원고 초안 · 렌더링 결과 · 5채널 예약 대기열)."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config

KST = timezone(timedelta(hours=9))
DB_PATH = config.DATA_DIR / "studio.db"


def now_str() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")


def connect():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS drafts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pack_id TEXT NOT NULL,
            cycle TEXT NOT NULL,
            topic TEXT NOT NULL,
            blog_title TEXT NOT NULL,
            blog_body TEXT NOT NULL,
            insta_caption TEXT NOT NULL,
            cards_json TEXT NOT NULL,
            reels_json TEXT NOT NULL,
            tags_json TEXT NOT NULL,
            media_dir TEXT DEFAULT '',
            reels_path TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS schedule (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            draft_id INTEGER NOT NULL,
            channel TEXT NOT NULL,
            scheduled_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled',
            result_url TEXT DEFAULT '',
            error TEXT DEFAULT '',
            updated_at TEXT NOT NULL,
            FOREIGN KEY (draft_id) REFERENCES drafts(id)
        );
        """)


def create_draft(pack_id, cycle, topic, parsed: dict) -> int:
    init_db()
    with connect() as conn:
        cur = conn.execute(
            """INSERT INTO drafts
               (pack_id, cycle, topic, blog_title, blog_body, insta_caption, cards_json, reels_json, tags_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                pack_id,
                cycle,
                topic,
                parsed["blog_title"],
                parsed["blog_body"],
                parsed["insta_caption"],
                json.dumps(parsed["cards"], ensure_ascii=False),
                json.dumps(parsed["reels_scenes"], ensure_ascii=False),
                json.dumps(parsed["tags"], ensure_ascii=False),
                now_str(),
            ),
        )
        return cur.lastrowid


def update_draft_media(draft_id: int, media_dir: str, reels_path: str = ""):
    with connect() as conn:
        conn.execute(
            "UPDATE drafts SET media_dir=?, reels_path=? WHERE id=?",
            (media_dir, reels_path, draft_id),
        )


def list_drafts(limit: int = 30):
    init_db()
    with connect() as conn:
        rows = conn.execute("SELECT * FROM drafts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["cards"] = json.loads(d["cards_json"])
            d["reels_scenes"] = json.loads(d["reels_json"])
            d["tags"] = json.loads(d["tags_json"])
            out.append(d)
        return out


def get_draft(draft_id: int):
    init_db()
    with connect() as conn:
        r = conn.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["cards"] = json.loads(d["cards_json"])
        d["reels_scenes"] = json.loads(d["reels_json"])
        d["tags"] = json.loads(d["tags_json"])
        return d


def has_draft_for_pack(pack_id: str) -> bool:
    init_db()
    with connect() as conn:
        r = conn.execute("SELECT 1 FROM drafts WHERE pack_id=? LIMIT 1", (pack_id,)).fetchone()
        return r is not None


def add_schedule(draft_id: int, channels: list[str], scheduled_at: str):
    init_db()
    ts = now_str()
    with connect() as conn:
        for ch in channels:
            conn.execute(
                """INSERT INTO schedule (draft_id, channel, scheduled_at, status, updated_at)
                   VALUES (?, ?, ?, 'scheduled', ?)""",
                (draft_id, ch, scheduled_at, ts),
            )


def list_schedule(limit: int = 100):
    init_db()
    with connect() as conn:
        rows = conn.execute(
            """SELECT s.*, d.blog_title, d.cycle, d.reels_path
               FROM schedule s JOIN drafts d ON d.id = s.draft_id
               ORDER BY s.scheduled_at ASC, s.id DESC LIMIT ?""",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_schedule_item(sched_id: int):
    init_db()
    with connect() as conn:
        r = conn.execute("SELECT * FROM schedule WHERE id=?", (sched_id,)).fetchone()
        return dict(r) if r else None


def get_due_schedule():
    init_db()
    ts = now_str()
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM schedule WHERE status='scheduled' AND scheduled_at <= ? ORDER BY scheduled_at ASC, id ASC",
            (ts,),
        ).fetchall()
        return [dict(r) for r in rows]


def mark_schedule(sched_id: int, status: str, result_url: str = "", error: str = ""):
    with connect() as conn:
        conn.execute(
            "UPDATE schedule SET status=?, result_url=?, error=?, updated_at=? WHERE id=?",
            (status, result_url, error[:300], now_str(), sched_id),
        )


def delete_schedule(sched_id: int):
    init_db()
    with connect() as conn:
        conn.execute("DELETE FROM schedule WHERE id=?", (sched_id,))


def clear_all_schedule():
    init_db()
    with connect() as conn:
        conn.execute("DELETE FROM schedule WHERE status != 'done'")


def delete_draft(draft_id: int):
    import shutil
    init_db()
    d = get_draft(draft_id)
    with connect() as conn:
        conn.execute("DELETE FROM schedule WHERE draft_id=?", (draft_id,))
        conn.execute("DELETE FROM drafts WHERE id=?", (draft_id,))
    if d and d.get("media_dir"):
        p = Path(d["media_dir"])
        if p.is_dir() and str(p.resolve()).startswith(str(config.OUTPUT_DIR.resolve())):
            shutil.rmtree(p, ignore_errors=True)
