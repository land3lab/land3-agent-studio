# -*- coding: utf-8 -*-
"""중개사 브랜딩(색상·상호·이름·목소리)이 자동 반영되는 카드뉴스 및 9:16 릴스·쇼츠 생성기."""
import asyncio
import os
import re
import subprocess
import tempfile
from pathlib import Path

import edge_tts
from PIL import Image, ImageDraw, ImageFont

from . import config

BG_DARK = (28, 33, 37)
CARD_DARK = (20, 24, 28)
CREAM = (250, 246, 239)
INK = (33, 39, 43)
WHITE = (255, 255, 255)
MUTED = (165, 173, 180)
BAR_DIM = (60, 67, 72)

VOICE_PRESETS = {
    "male_expert": ("ko-KR-InJoonNeural", "+7%", "-4Hz"),
    "female_host": ("ko-KR-SunHiNeural", "+8%", "+1Hz"),
    "male_young": ("ko-KR-HyunsuMultilingualNeural", "+9%", "+2Hz"),
}


def _find_font(bold: bool = True) -> str:
    candidates = [
        config.APP_ROOT / "assets" / ("NotoSansKR-Bold.otf" if bold else "NotoSansKR-Regular.otf"),
        Path(r"C:\Windows\Fonts\malgunbd.ttf" if bold else r"C:\Windows\Fonts\malgun.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"),
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return str(candidates[1])


def _font(size: int, bold: bool = True):
    return ImageFont.truetype(_find_font(bold), size)


def hex_to_rgb(hex_str: str, fallback=(247, 114, 53)):
    s = (hex_str or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            pass
    return fallback


def wrap_lines(draw, text: str, fnt, max_w: int):
    lines = []
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        cur = ""
        for w in raw.split(" "):
            cand = (cur + " " + w).strip()
            if draw.textlength(cand, font=fnt) <= max_w:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                if draw.textlength(w, font=fnt) > max_w:
                    buf = ""
                    for ch in w:
                        if draw.textlength(buf + ch, font=fnt) <= max_w:
                            buf += ch
                        else:
                            if buf:
                                lines.append(buf)
                            buf = ch
                    cur = buf
                else:
                    cur = w
        if cur:
            lines.append(cur)
    return lines


def clean_for_tts(text: str) -> str:
    out_lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        for old, new in [
            ("📌", ""), ("■", ""), ("※", ""), ("⚠️", "주의할 점, "),
            ("①", "첫째, "), ("②", "둘째, "), ("③", "셋째, "),
            ("④", "넷째, "), ("⑤", "다섯째, "),
            ("→", ", "), (" = ", ", "), ("·", " "), ("㎡", "제곱미터"),
            ("랜드3", "랜드쓰리"), ("\"", ""), ("'", ""), ("(", ", "), (")", ""), (": ", ", "),
        ]:
            line = line.replace(old, new)
        line = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", line)
        line = re.sub(r"(\d+)\s*~\s*(\d+)", r"\1에서 \2", line)
        line = re.sub(r"\s*,\s*", ", ", line)
        line = re.sub(r"\s+", " ", line).strip(" ,")
        if not line:
            continue
        if line[-1] not in ".?!,":
            line += "."
        out_lines.append(line)
    return re.sub(r"\s+", " ", " ".join(out_lines)).strip()


def render_blog_cards(draft: dict, profile: dict, out_dir: Path) -> list[Path]:
    """16:9 블로그용 카드뉴스 + 1:1 인스타 커버 생성."""
    out_dir.mkdir(parents=True, exist_ok=True)
    accent = hex_to_rgb(profile.get("brand_color"))
    office = profile.get("office_name", "공인중개사사무소")
    agent = profile.get("agent_name", "공인중개사")
    region = profile.get("region", "")
    phone = profile.get("phone", "")
    footer = f"{office} · {agent}" + (f" · {phone}" if phone else "")

    paths = []

    # 1:1 인스타 커버
    sq = Image.new("RGB", (1080, 1080), BG_DARK)
    d = ImageDraw.Draw(sq)
    d.rectangle([0, 0, 1080, 18], fill=accent)
    badge = f"{region} 부동산 브리핑" if region else "부동산 브리핑"
    fb = _font(36, True)
    bw = d.textlength(badge, font=fb)
    d.rounded_rectangle([(1080 - bw) / 2 - 28, 120, (1080 + bw) / 2 + 28, 182], radius=31, fill=accent)
    d.text((540, 151), badge, font=fb, fill=WHITE, anchor="mm")

    ft_sz = 64
    while ft_sz >= 40:
        ft = _font(ft_sz, True)
        tlines = wrap_lines(d, draft["blog_title"], ft, 900)
        if len(tlines) <= 3:
            break
        ft_sz -= 4
    lh = int(ft_sz * 1.4)
    y = 490 - (len(tlines) * lh) // 2
    for ln in tlines:
        d.text((540, y), ln, font=ft, fill=WHITE, anchor="mt")
        y += lh

    d.line([140, 860, 940, 860], fill=(70, 78, 84), width=2)
    d.text((540, 920), f"{office} · {agent}", font=_font(32, True), fill=accent, anchor="mm")
    if phone:
        d.text((540, 972), f"문의 {phone}", font=_font(26, False), fill=MUTED, anchor="mm")
    sq_path = out_dir / "insta_cover_1x1.png"
    sq.save(sq_path, "PNG")
    paths.append(sq_path)

    # 16:9 블로그 카드 3장
    W, H = 1600, 900
    for idx, card in enumerate(draft.get("cards", [])[:3], 1):
        dark = idx == len(draft.get("cards", [])[:3])
        im = Image.new("RGB", (W, H), BG_DARK if dark else CREAM)
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, W, 16], fill=accent)
        kicker = card.get("kicker") or f"핵심 {idx}"
        d.text((90, 74), f"{region} · {kicker}".strip(" ·"), font=_font(34, True), fill=accent)

        title = card.get("title") or draft["blog_title"]
        sz = 56
        while sz >= 36 and d.textlength(title, font=_font(sz, True)) > W - 180:
            sz -= 2
        d.text((90, 134), title, font=_font(sz, True), fill=WHITE if dark else INK)

        y = 265
        bf = _font(36, False)
        for b in card.get("bullets", [])[:4]:
            for j, ln in enumerate(wrap_lines(d, str(b), bf, W - 240)):
                prefix = "■  " if j == 0 else "     "
                d.text((100, y), prefix + ln, font=bf, fill=WHITE if dark else INK)
                y += 56
            y += 22

        d.text((90, H - 64), footer, font=_font(26, False), fill=MUTED)
        p = out_dir / f"blog_card_{idx}.png"
        im.save(p, "PNG")
        paths.append(p)

    return paths


def _render_reel_frame(draft, profile, scene_idx, total_scenes, sc, out_png: Path):
    W, H = 1080, 1920
    accent = hex_to_rgb(profile.get("brand_color"))
    office = profile.get("office_name", "공인중개사사무소")
    agent = profile.get("agent_name", "공인중개사")
    region = profile.get("region", "")

    im = Image.new("RGB", (W, H), BG_DARK)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 16], fill=accent)

    kicker = f"{region} 부동산 브리핑" if region else "부동산 브리핑"
    fk = _font(36, True)
    kw = d.textlength(kicker, font=fk)
    d.rounded_rectangle([(W - kw) / 2 - 28, 60, (W + kw) / 2 + 28, 122], radius=31, fill=accent)
    d.text((W / 2, 91), kicker, font=fk, fill=WHITE, anchor="mm")

    # Episode title
    ft_sz = 48
    while ft_sz >= 34:
        ft = _font(ft_sz, True)
        tlines = wrap_lines(d, draft["blog_title"], ft, W - 110)
        if len(tlines) <= 2:
            break
        ft_sz -= 2
    ty = 160
    for ln in tlines[:2]:
        d.text((W / 2, ty), ln, font=ft, fill=WHITE, anchor="mt")
        ty += int(ft_sz * 1.35)

    # Center visual card (matching card or clean summary card)
    sx0, sx1 = 64, W - 64
    cy0, cy1 = 360, 1680
    d.rounded_rectangle([sx0, cy0, sx1, cy1], radius=28, fill=CARD_DARK)
    d.rounded_rectangle([sx0, cy0, sx0 + 14, cy1], radius=7, fill=accent)

    badge = sc.get("badge") or f"포인트 {scene_idx}"
    fb = _font(34, True)
    bw = d.textlength(badge, font=fb)
    d.rounded_rectangle([sx0 + 48, cy0 + 52, sx0 + 48 + bw + 44, cy0 + 108], radius=28, fill=accent)
    d.text((sx0 + 48 + (bw + 44) / 2, cy0 + 80), badge, font=fb, fill=WHITE, anchor="mm")

    sub_text = sc.get("subtitle") or sc.get("narration") or ""
    box_w = (sx1 - sx0) - 110
    box_h = (cy1 - cy0) - 240
    chosen_f, chosen_lines, lh = _font(44, True), [], 66
    for sz in range(56, 30, -2):
        fsub = _font(sz, True)
        lines = wrap_lines(d, sub_text, fsub, box_w)
        h_line = int(sz * 1.52)
        if len(lines) * h_line <= box_h:
            chosen_f, chosen_lines, lh = fsub, lines, h_line
            break
    total_h = len(chosen_lines) * lh
    cur_y = cy0 + 150 + max(0, (box_h - total_h) // 2)
    for ln in chosen_lines:
        d.text((sx0 + 54, cur_y), ln, font=chosen_f, fill=WHITE)
        cur_y += lh

    d.text((W / 2, 1768), f"{office}  ·  {agent}", font=_font(30, True), fill=accent, anchor="mm")
    d.text((W / 2, 1816), profile.get("closing_line", ""), font=_font(24, False), fill=MUTED, anchor="mm")

    gap = 14
    seg_w = (W - 140 - gap * (total_scenes - 1)) // total_scenes
    for i in range(total_scenes):
        x0 = 70 + i * (seg_w + gap)
        d.rounded_rectangle([x0, 1870, x0 + seg_w, 1880], radius=5, fill=accent if i < scene_idx else BAR_DIM)

    im.save(out_png, "PNG")


def _ffprobe_dur(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


async def _tts(vcfg, text: str, out_mp3: Path):
    voice, rate, pitch = vcfg
    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(str(out_mp3))


def render_reels_video(draft: dict, profile: dict, out_dir: Path) -> Path:
    """9:16 릴스·쇼츠(.mp4) 생성 (중개사 목소리 + 자막 + 브랜딩)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = out_dir / f"draft_{draft['id']:03d}_reels.mp4"
    vcfg = VOICE_PRESETS.get(profile.get("voice"), VOICE_PRESETS["male_expert"])
    scenes = draft.get("reels_scenes") or [{"badge": "브리핑", "narration": draft["blog_title"], "subtitle": draft["blog_title"]}]
    office_tts = clean_for_tts(profile.get("office_name", ""))
    agent_tts = clean_for_tts(profile.get("agent_name", ""))

    with tempfile.TemporaryDirectory(prefix="agent_reels_") as td:
        tmp = Path(td)
        tts_texts = []
        for i, sc in enumerate(scenes):
            t = clean_for_tts(sc.get("narration") or sc.get("subtitle") or "")
            if i == len(scenes) - 1 and office_tts:
                t = f"{t} {office_tts}, {agent_tts}였습니다."
            tts_texts.append(t or "안녕하세요.")

        async def _gen_all():
            await asyncio.gather(*[_tts(vcfg, txt, tmp / f"tts_{i}.mp3") for i, txt in enumerate(tts_texts)])
        asyncio.run(_gen_all())

        segs = []
        for i, sc in enumerate(scenes):
            png = tmp / f"f_{i}.png"
            _render_reel_frame(draft, profile, i + 1, len(scenes), sc, png)
            mp3 = tmp / f"tts_{i}.mp3"
            dur = round(0.15 + _ffprobe_dur(mp3) + 0.30, 3)
            seg = tmp / f"s_{i}.mp4"
            subprocess.run([
                "ffmpeg", "-y", "-v", "error",
                "-loop", "1", "-framerate", "30", "-t", f"{dur:.3f}", "-i", str(png),
                "-i", str(mp3),
                "-filter_complex", f"[1:a]aresample=44100,aformat=channel_layouts=stereo,adelay=150|150,apad=pad_dur=0.30,atrim=0:{dur:.3f}[a]",
                "-map", "0:v", "-map", "[a]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                "-shortest", str(seg),
            ], check=True)
            segs.append(seg)

        concat_txt = tmp / "concat.txt"
        concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in segs), encoding="utf-8")
        tmp_mp4 = out_mp4.with_name(out_mp4.stem + ".tmp.mp4")
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-c", "copy", "-movflags", "+faststart", str(tmp_mp4),
        ], check=True)
        os.replace(tmp_mp4, out_mp4)
    return out_mp4
