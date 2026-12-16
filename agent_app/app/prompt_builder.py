# -*- coding: utf-8 -*-
"""BYO AI(각자 쓰는 유료 ChatGPT·Claude·Gemini)용 원클릭 프롬프트 생성 및 응답 파서.

100명의 중개사가 같은 뉴스팩을 받아도 서로 다른 고유 콘텐츠를 만들도록
담당 지역·상호·말투·관점을 프롬프트에 자동 주입한다.
"""
import json
import re


def build_prompt(profile: dict, cycle: str, selected_items: list[dict], custom_note: str = "") -> str:
    cycle_label = {"daily": "일간 브리핑", "weekly": "주간 요약", "monthly": "월간 리포트"}.get(cycle, "부동산 브리핑")
    facts = "\n".join(
        f"- [{it.get('category', '부동산')}] {it['title']} ({it.get('source', '')}): {it.get('summary', '')}"
        for it in selected_items[:5]
    )
    return f"""당신은 대한민국 부동산 실무 전문가이자 '{profile['office_name']}'의 {profile['agent_name']}입니다.
아래 [오늘의 팩트 자료]를 바탕으로, 네이버 블로그·구글 블로거·인스타 피드·인스타 릴스·유튜브 쇼츠에 바로 올릴 수 있는 콘텐츠 세트를 JSON 형식으로만 작성해 주세요.

[중개사 프로필 — 반드시 자연스럽게 반영]
- 사무소: {profile['office_name']}
- 이름: {profile['agent_name']}
- 담당 지역: {profile['region']}
- 말투/톤: {profile['tone']}
- 발행 주기: {cycle_label}
- 추가 요청: {custom_note or '담당 지역 실수요자·투자자 관점에서 실전 체크포인트를 짚어 주세요.'}

[저품질·중복 방지 규칙]
- 기사 문장을 그대로 복사하지 말고, {profile['region']} 현장에서 손님에게 직접 설명하듯 완전히 새로운 문장으로 써 주세요.
- 확인되지 않은 수익 보장 표현은 쓰지 말고, 기준 시점과 법령·고시 확인 안내를 포함하세요.

[오늘의 팩트 자료]
{facts}

[출력 형식 — 반드시 아래 JSON 코드블록 하나만 출력]
```json
{{
  "blog_title": "클릭을 부르는 자연스러운 블로그 제목 (35자 이내)",
  "blog_body": "소제목(■ 소제목) 3개 이상을 포함한 1,200~1,800자 블로그 본문 (줄바꿈 포함)",
  "insta_caption": "인스타 피드·릴스·쇼츠 공용 캡션 (핵심 요약 5~8줄 + 해시태그 5개)",
  "cards": [
    {{"kicker": "핵심 1", "title": "카드1 제목 (18자 이내)", "bullets": ["핵심 포인트 1", "핵심 포인트 2", "핵심 포인트 3"]}},
    {{"kicker": "핵심 2", "title": "카드2 제목 (18자 이내)", "bullets": ["체크포인트 1", "체크포인트 2", "체크포인트 3"]}},
    {{"kicker": "한 줄 결론", "title": "오늘 꼭 기억할 한 가지", "bullets": ["실전 행동 요약 한 문장"]}}
  ],
  "reels_scenes": [
    {{"badge": "오늘의 이슈", "narration": "첫 5초 시선을 잡는 질문형 도입 대사 (2문장)", "subtitle": "화면에 띄울 짧은 도입 자막"}},
    {{"badge": "핵심 정리", "narration": "가장 중요한 변화와 이유 설명 (3문장)", "subtitle": "핵심 요약 자막 2~3줄"}},
    {{"badge": "현장 체크", "narration": "{profile['region']} 매수·임대 시 꼭 확인할 2가지 (3문장)", "subtitle": "체크포인트 자막 2~3줄"}},
    {{"badge": "한 줄 결론", "narration": "마무리 한 줄 조언 (1~2문장)", "subtitle": "한 줄 결론 자막"}}
  ],
  "tags": ["{profile['region'].split()[0]}부동산", "재개발", "재건축", "부동산브리핑", "공인중개사"]
}}
```"""


def parse_ai_output(raw_text: str) -> dict:
    """사용자가 ChatGPT/Claude/Gemini에서 복사해 붙여넣은 JSON(또는 코드블록)을 안전하게 파싱한다."""
    txt = (raw_text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", txt, re.S | re.I)
    if m:
        txt = m.group(1)
    else:
        s, e = txt.find("{"), txt.rfind("}")
        if s != -1 and e > s:
            txt = txt[s:e + 1]
    data = json.loads(txt)

    blog_title = str(data.get("blog_title") or "부동산 브리핑").strip()
    blog_body = str(data.get("blog_body") or "").strip()
    insta_caption = str(data.get("insta_caption") or blog_title).strip()
    cards = data.get("cards") or []
    reels_scenes = data.get("reels_scenes") or []
    tags = [re.sub(r"[^\w가-힣]", "", str(t)) for t in (data.get("tags") or [])]
    tags = [t for t in tags if t][:6] or ["부동산", "재개발", "브리핑"]

    if not blog_body:
        raise ValueError("blog_body가 비어 있습니다. AI 응답 JSON 전체를 붙여넣어 주세요.")
    if len(cards) < 1:
        cards = [{"kicker": "핵심 정리", "title": blog_title[:18], "bullets": [blog_body[:60]]}]
    if len(reels_scenes) < 1:
        reels_scenes = [{"badge": "핵심 브리핑", "narration": blog_title, "subtitle": blog_title}]

    return {
        "blog_title": blog_title,
        "blog_body": blog_body,
        "insta_caption": insta_caption,
        "cards": cards[:4],
        "reels_scenes": reels_scenes[:4],
        "tags": tags,
    }
