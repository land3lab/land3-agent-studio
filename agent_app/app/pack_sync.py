# -*- coding: utf-8 -*-
"""중앙 일·주·월 자료팩 수신 및 중개사 담당 지역 우선 정렬."""
import json
import urllib.request
from pathlib import Path

from . import config

LOCAL_PACKS = config.REPO_ROOT / "packs"


def _fetch_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "LAND3-Agent-Studio/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def get_index() -> dict:
    cfg = config.load()["collector"]
    local_idx = LOCAL_PACKS / "index.json"
    if cfg.get("source_mode") != "remote" and local_idx.exists():
        return json.loads(local_idx.read_text(encoding="utf-8"))
    try:
        return _fetch_json(cfg["remote_base"].rstrip("/") + "/index.json")
    except Exception:
        if local_idx.exists():
            return json.loads(local_idx.read_text(encoding="utf-8"))
        return {"latest": {}, "packs": []}


def get_pack(cycle: str = "daily", region_hint: str = "") -> dict:
    idx = get_index()
    meta = idx.get("latest", {}).get(cycle)
    if not meta:
        return {"pack_id": f"{cycle}_empty", "cycle": cycle, "label": f"{cycle} 자료 없음", "items": []}

    fname = meta["file"]
    local_file = LOCAL_PACKS / fname
    cfg = config.load()["collector"]
    if cfg.get("source_mode") != "remote" and local_file.exists():
        pack = json.loads(local_file.read_text(encoding="utf-8"))
    else:
        try:
            pack = _fetch_json(cfg["remote_base"].rstrip("/") + "/" + fname)
        except Exception:
            pack = json.loads(local_file.read_text(encoding="utf-8")) if local_file.exists() else {"items": []}

    # 중개사 담당 지역(구/동)과 일치하는 기사를 맨 위로 우선 정렬
    region_tokens = [t.strip() for t in region_hint.replace(",", " ").split() if len(t.strip()) >= 2]
    if region_tokens and pack.get("items"):
        def score(it):
            hay = it.get("title", "") + " " + it.get("summary", "") + " " + " ".join(it.get("districts", []))
            return sum(1 for tok in region_tokens if tok in hay or tok.rstrip("구동") in hay)
        pack["items"] = sorted(pack["items"], key=score, reverse=True)
        for it in pack["items"]:
            it["region_match"] = score(it) > 0
    return pack
