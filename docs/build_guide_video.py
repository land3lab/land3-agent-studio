# -*- coding: utf-8 -*-
"""LAND3 Agent Studio 16:9 HD(1920x1080) 사용법 안내 영상 자동 생성기."""
import asyncio
import os
import subprocess
import tempfile
from pathlib import Path

import edge_tts
from PIL import Image, ImageDraw, ImageFont

DOCS = Path(__file__).resolve().parent
SHOTS = DOCS / "screenshots"
OUT_MP4 = DOCS / "LAND3_Agent_Studio_사용가이드.mp4"
BGM_PATH = Path(r"C:\Users\win10\Desktop\flow_shorts_auto_package\flow_shorts_auto\assets\bgm.wav")

FONT_BOLD = r"C:\Windows\Fonts\malgunbd.ttf"
FONT_REG = r"C:\Windows\Fonts\malgun.ttf"

W, H = 1920, 1080
BG = (22, 27, 32)
PANEL = (32, 39, 46)
OR = (247, 114, 53)
WHITE = (255, 255, 255)
MUTED = (180, 188, 196)
BAR_DIM = (62, 70, 78)

VOICE = "ko-KR-SunHiNeural"
RATE = "+7%"
PITCH = "+0Hz"

SCENES = [
    {
        "step": "INTRO",
        "title": "동문 공인중개사 100인용 콘텐츠 자동화",
        "shot": None,
        "narration": "안녕하세요. 동문 공인중개사 전용 콘텐츠 자동화 스튜디오, 랜드쓰리 에이전트 스튜디오 사용법을 일 분 만에 안내해 드리겠습니다. 추가 서버 비용 없이, 평소 쓰시는 유료 에이아이 하나로 블로그와 블로거, 인스타 피드, 릴스, 유튜브 쇼츠까지 한 번에 만들 수 있습니다.",
        "subtitle": "추가 서버비 0원 · 내가 쓰는 유료 AI로 5개 채널 콘텐츠를 한 번에!",
    },
    {
        "step": "STEP 1",
        "title": "내 사무소 브랜딩 설정 (최초 1회)",
        "shot": "step1_profile.png",
        "narration": "먼저 공일 설치와 공이 실행 파일을 눌러 대시보드를 연 뒤, 사번 탭에서 내 사무소 상호명과 이름, 담당 지역, 브랜드 색상과 목소리를 저장하세요. 동문 백 명이 함께 써도 각 사무소별로 완전히 다른 콘텐츠가 만들어집니다.",
        "subtitle": "4번 탭 [내 사무소 설정] — 상호 · 담당 구/동 · 브랜드 색상 · 목소리 저장",
    },
    {
        "step": "STEP 2",
        "title": "일 · 주 · 월 부동산 자료팩 선택",
        "shot": "step2_pack.png",
        "narration": "일번 탭에서는 중앙에서 매일, 매주, 매월 자동으로 모아 주는 부동산 자료팩을 확인할 수 있습니다. 내 담당 지역 기사는 맨 위에 자동으로 표시되니, 오늘 다룰 기사 한두 개만 체크해 주세요.",
        "subtitle": "1번 탭 [자료팩] — 일간 · 주간 · 월간 선택 → 내 담당 지역 기사 자동 우선 정렬",
    },
    {
        "step": "STEP 3",
        "title": "내가 쓰는 유료 AI로 1분 원고 개인화",
        "shot": "step3_prompt.png",
        "narration": "이제 프롬프트 생성 및 복사 버튼을 눌러, 평소 쓰시는 챗지피티나 클로드, 제미나이에 그대로 붙여넣어 주세요. 에이아이가 만들어 준 결과를 아래 칸에 붙여넣고 원고 저장을 누르면 끝납니다.",
        "subtitle": "원클릭 프롬프트 복사 → ChatGPT · Claude · Gemini 붙여넣기 → 결과 저장",
    },
    {
        "step": "STEP 4",
        "title": "원클릭 카드뉴스 4장 + 9:16 릴스·쇼츠 생성",
        "shot": "step4_render.png",
        "narration": "이번 탭에서 카드 플러스 릴스 쇼츠 생성 버튼을 누르면, 약 십 초 만에 내 사무소 색상이 들어간 인스타 커버와 블로그 카드 세 장, 그리고 음성과 자막이 입혀진 세로형 릴스 쇼츠 영상까지 내 피씨에 자동으로 완성됩니다.",
        "subtitle": "2번 탭 [카드 · 릴스 제작] — 버튼 한 번으로 카드 4장 + 9:16 영상 자동 완성",
    },
    {
        "step": "STEP 5",
        "title": "5채널 예약 발행 & 시작하기",
        "shot": "step5_schedule.png",
        "narration": "마지막으로 오채널 예약 버튼을 눌러 원하는 날짜와 시각을 정하면, 삼번 탭에서 네이버 블로그와 구글 블로거, 인스타 피드, 릴스, 유튜브 쇼츠 예약 현황을 한눈에 관리할 수 있습니다. 지금 바로 랜드쓰리 에이전트 스튜디오를 시작해 보세요.",
        "subtitle": "3번 탭 [5채널 예약 현황] — 네이버 · 블로거 · 인스타 · 릴스 · 쇼츠 통합 관리",
    },
]


def fnt(size, bold=True):
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


def render_slide(idx: int, sc: dict, out_png: Path):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 12], fill=OR)

    # Header bar
    badge = sc["step"]
    fb = fnt(28, True)
    bw = d.textlength(badge, font=fb)
    d.rounded_rectangle([72, 36, 72 + bw + 36, 84], radius=24, fill=OR)
    d.text((72 + (bw + 36) / 2, 60), badge, font=fb, fill=WHITE, anchor="mm")
    d.text((72 + bw + 56, 60), sc["title"], font=fnt(38, True), fill=WHITE, anchor="lm")
    d.text((W - 72, 60), "LAND3 Agent Studio", font=fnt(24, True), fill=MUTED, anchor="rm")

    if sc["shot"]:
        shot_im = Image.open(SHOTS / sc["shot"]).convert("RGB")
        max_w, max_h = 1520, 760
        scale = min(max_w / shot_im.width, max_h / shot_im.height)
        nw, nh = int(shot_im.width * scale), int(shot_im.height * scale)
        shot_im = shot_im.resize((nw, nh), Image.LANCZOS)
        x = (W - nw) // 2
        y = 115 + (max_h - nh) // 2
        d.rounded_rectangle([x - 4, y - 4, x + nw + 4, y + nh + 4], radius=16, fill=OR)
        im.paste(shot_im, (x, y))
    else:
        # Clean intro hero card
        d.rounded_rectangle([180, 170, W - 180, 810], radius=28, fill=PANEL)
        d.text((W / 2, 340), "LAND3 Agent Studio", font=fnt(82, True), fill=OR, anchor="mm")
        d.text((W / 2, 460), "동문 공인중개사 100인용 콘텐츠 자동화 스튜디오", font=fnt(44, True), fill=WHITE, anchor="mm")
        d.text((W / 2, 560), "일 · 주 · 월 부동산 자료팩 자동 수신  →  내 유료 AI 1분 개인화", font=fnt(30, False), fill=MUTED, anchor="mm")
        d.text((W / 2, 620), "카드뉴스 4장 + 9:16 릴스·쇼츠 영상 생성  →  5채널 예약 발행", font=fnt(30, False), fill=MUTED, anchor="mm")
        d.text((W / 2, 720), "네이버 블로그 · 구글 블로거 · 인스타 피드 · 인스타 릴스 · 유튜브 쇼츠", font=fnt(28, True), fill=OR, anchor="mm")

    # Bottom subtitle bar
    d.rounded_rectangle([72, 910, W - 72, 1004], radius=18, fill=PANEL)
    d.rounded_rectangle([72, 910, 86, 1004], radius=6, fill=OR)
    d.text((118, 957), sc["subtitle"], font=fnt(32, True), fill=WHITE, anchor="lm")

    # Progress bar
    n = len(SCENES)
    gap = 12
    sw = (W - 144 - gap * (n - 1)) // n
    for i in range(n):
        x0 = 72 + i * (sw + gap)
        d.rounded_rectangle([x0, 1036, x0 + sw, 1046], radius=5, fill=OR if i <= idx else BAR_DIM)

    im.save(out_png, "PNG")


def ffprobe_dur(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


async def make_tts(text: str, out_mp3: Path):
    await edge_tts.Communicate(text, VOICE, rate=RATE, pitch=PITCH).save(str(out_mp3))


def main():
    with tempfile.TemporaryDirectory(prefix="guide_vid_") as td:
        tmp = Path(td)

        async def _all_tts():
            await asyncio.gather(*[make_tts(sc["narration"], tmp / f"tts_{i}.mp3") for i, sc in enumerate(SCENES)])
        asyncio.run(_all_tts())

        segs = []
        total_dur = 0.0
        for i, sc in enumerate(SCENES):
            png = tmp / f"slide_{i}.png"
            render_slide(i, sc, png)
            mp3 = tmp / f"tts_{i}.mp3"
            dur = round(0.25 + ffprobe_dur(mp3) + 0.45, 3)
            total_dur += dur
            seg = tmp / f"seg_{i}.mp4"
            subprocess.run([
                "ffmpeg", "-y", "-v", "error",
                "-loop", "1", "-framerate", "30", "-t", f"{dur:.3f}", "-i", str(png),
                "-i", str(mp3),
                "-filter_complex", f"[1:a]aresample=44100,aformat=channel_layouts=stereo,adelay=250|250,apad=pad_dur=0.45,atrim=0:{dur:.3f}[a]",
                "-map", "0:v", "-map", "[a]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                "-shortest", str(seg),
            ], check=True)
            segs.append(seg)

        concat_txt = tmp / "concat.txt"
        concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in segs), encoding="utf-8")
        merged = tmp / "merged.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(merged)], check=True)

        final_tmp = OUT_MP4.with_name(OUT_MP4.stem + ".tmp.mp4")
        if BGM_PATH.exists():
            fade_st = max(0.0, total_dur - 1.5)
            subprocess.run([
                "ffmpeg", "-y", "-v", "error",
                "-i", str(merged),
                "-stream_loop", "-1", "-i", str(BGM_PATH),
                "-filter_complex",
                f"[1:a]volume=0.08,atrim=0:{total_dur:.3f},afade=t=out:st={fade_st:.3f}:d=1.5[bgm];"
                f"[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]",
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                str(final_tmp),
            ], check=True)
        else:
            final_tmp.write_bytes(merged.read_bytes())
        os.replace(final_tmp, OUT_MP4)
        print(f"GUIDE_VIDEO_OK: {OUT_MP4} ({total_dur:.1f}s, {OUT_MP4.stat().st_size/1024/1024:.2f} MB)")


if __name__ == "__main__":
    main()
