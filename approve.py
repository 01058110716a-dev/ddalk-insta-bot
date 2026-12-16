"""
카드뉴스 등록 요청(GitHub 이슈)에 '승인' 라벨이 붙으면 실행돼요.
사진·PDF를 내려받아 JPG로 바꾸고 images/ 폴더에 넣은 뒤 queue.json 에 예약을 추가해요.
"""
import json
import os
import re
import sys

from cardlib import image_urls, load_pages, sections, write_result

HERE = os.path.dirname(os.path.abspath(__file__))
QUEUE_FILE = os.path.join(HERE, "queue.json")

event = json.load(open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8"))
issue = event["issue"]
num = issue["number"]
title = re.sub(r"^\[카드뉴스\]\s*", "", issue["title"]).strip() or f"요청 {num}"
sec = sections(issue.get("body"))

raw_date = sec.get("올릴 날짜", "")
date = None
m = re.search(r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})", raw_date)
if m:
    date = f"{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}"

pages = load_pages(image_urls(sec.get("사진", "")))
if not 2 <= len(pages) <= 20:
    write_result(f"❌ 사진이 {len(pages)}장이에요. 2~20장(PDF는 2~20쪽)을 '사진' 칸에 넣어주세요.")
    sys.exit(1)

folder = f"images/req-{num}"
os.makedirs(os.path.join(HERE, folder), exist_ok=True)
for i, img in enumerate(pages, 1):
    if max(img.size) > 1440:
        img.thumbnail((1440, 1440))
    img.save(os.path.join(HERE, folder, f"{i:02d}.jpg"), "JPEG", quality=90)

queue = json.load(open(QUEUE_FILE, encoding="utf-8")) if os.path.exists(QUEUE_FILE) else []
queue = [q for q in queue if q.get("id") != f"req-{num}"]
item = {
    "id": f"req-{num}",
    "title": title,
    "folder": folder,
    "caption": sec.get("게시물 글", ""),
    "keyword": sec.get("DM 키워드", "") or "정보",
    "dm": sec.get("DM으로 보낼 내용", ""),
    "issue": num,
}
if date:
    item["date"] = date
queue.append(item)
with open(QUEUE_FILE, "w", encoding="utf-8") as f:
    json.dump(queue, f, ensure_ascii=False, indent=2)

msg = f"✅ 예약됐어요: 사진 {len(pages)}장, 올라갈 날 {date or '가장 빠른 날'} 저녁 7시."
if not item["caption"]:
    msg += "\n⚠️ 게시물 글이 비어 있어요. 글이 채워질 때까지 올라가지 않아요."
if raw_date and not date:
    msg += f"\n⚠️ 날짜('{raw_date}')를 못 읽어서 가장 빠른 날로 잡았어요."
write_result(msg)
print(msg)
