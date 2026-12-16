"""
카드뉴스가 등록되면 실행돼요. 게시물 글이나 DM이 비어 있으면
GitHub의 무료 AI(GitHub Models)가 카드뉴스 사진을 보고 글을 써서 등록 내용에 채워 넣어요.
"""
import base64
import json
import os
import re
import sys
import urllib.request
from io import BytesIO

from cardlib import image_urls, load_pages, sections, set_section, write_result

MODEL = os.environ.get("AI_MODEL", "openai/gpt-4o-mini")
cfg = json.load(open("config.json", encoding="utf-8")) if os.path.exists("config.json") else {}
LINK = "https://딸깍.net"

event = json.load(open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8"))
issue = event["issue"]
body = issue.get("body") or ""
sec = sections(body)
force = os.environ.get("FORCE") == "1"

need_cap = force or not sec.get("게시물 글")
need_dm = force or not sec.get("DM으로 보낼 내용")
if not (need_cap or need_dm):
    write_result("")
    print("글이 이미 다 있어서 AI가 쓸 필요가 없어요.")
    sys.exit(0)

pages = load_pages(image_urls(sec.get("사진", "")), limit=6)
if not pages:
    write_result("❌ 사진을 못 찾아서 AI가 글을 못 썼어요. '사진' 칸에 사진이나 PDF를 넣어주세요.")
    sys.exit(0)

topic = re.sub(r"^\[카드뉴스\]\s*", "", issue["title"]).strip()
keyword = sec.get("DM 키워드") or "정보"

content = [{"type": "text", "text": f"""카드뉴스 주제: {topic or '(사진을 보고 판단)'}
첨부한 사진은 인스타 카드뉴스 {len(pages)}장이에요 (첫 장이 표지).

이 카드뉴스로 인스타그램 게시물 글과 DM 문구를 한국어로 써주세요.
계정: 딸깍넷(@ddalk.kaknet). AI 캐릭터 '딸깍이'가 돈 되는 정보(지원금·꿀팁·이슈)를 쉽게 알려주는 계정.

[게시물 글 규칙]
- 첫 줄: 스크롤을 멈추게 하는 한 줄 (이모지 1개)
- 카드뉴스 핵심 3~5개를 짧은 줄로 (✔️ 나 숫자 사용)
- "저장해두고 필요할 때 꺼내보세요" 같은 저장 유도 한 줄
- "댓글에 '{keyword}' 남기면 자세한 내용 DM으로 보내드려요 💌" 한 줄 (꼭 넣기)
- "검색창에 '딸깍.net'" 한 줄
- 마지막 줄: 해시태그 10~15개 (주제 관련 + #딸깍넷 #딸깍이 #꿀팁 #정보공유)
- 전체 2200자 이내, 과장·거짓 금지, 사진에 없는 숫자 지어내지 않기

[DM 문구 규칙]
- '{keyword}' 댓글 단 사람에게 자동으로 가는 메시지
- 인사 + 카드뉴스 핵심 정리 3~5줄 + "더 자세한 정보와 AI 문서작성은 {LINK} 에서 확인하세요" + 짧은 마무리
- 900자 이내

반드시 아래 JSON 형식으로만 답하세요:
{{"caption": "게시물 글", "dm": "DM 문구"}}"""}]
for img in pages:
    im = img.copy()
    im.thumbnail((768, 768))
    buf = BytesIO()
    im.save(buf, "JPEG", quality=80)
    content.append({"type": "image_url", "image_url": {
        "url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}})

req = urllib.request.Request(
    "https://models.github.ai/inference/chat/completions",
    data=json.dumps({"model": MODEL, "messages": [{"role": "user", "content": content}],
                     "response_format": {"type": "json_object"}, "temperature": 0.7}).encode(),
    headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
             "Content-Type": "application/json"})
try:
    with urllib.request.urlopen(req, timeout=180) as r:
        res = json.loads(r.read().decode())
    out = json.loads(res["choices"][0]["message"]["content"])
except Exception as e:
    write_result(f"❌ AI가 글을 못 썼어요 ({e}). 잠시 뒤 '다시 쓰기' 라벨을 붙여보세요.")
    sys.exit(0)

if need_cap and out.get("caption"):
    body = set_section(body, "게시물 글", out["caption"])
if need_dm and out.get("dm"):
    body = set_section(body, "DM으로 보낼 내용", out["dm"])
with open("new_body.md", "w", encoding="utf-8") as f:
    f.write(body)
write_result("🤖 AI가 게시물 글과 DM 문구를 써서 위 본문에 넣어뒀어요.\n"
             "고칠 곳이 있으면 본문 오른쪽 위 ··· → **Edit** 로 고치고, 괜찮으면 **승인** 라벨을 붙여주세요.\n"
             "다시 쓰게 하려면 **다시 쓰기** 라벨을 붙이면 돼요.")
print("AI 글쓰기 완료")
