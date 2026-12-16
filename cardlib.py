"""카드뉴스 등록 요청(GitHub 이슈)을 읽고 사진·PDF를 내려받는 공통 기능."""
import os
import re
import urllib.request
from io import BytesIO

from PIL import Image

URL_RE = re.compile(r'(?:src="|\]\()(https://(?:github\.com/user-attachments/(?:assets|files)/'
                    r'|user-images\.githubusercontent\.com/|private-user-images\.githubusercontent\.com/)[^")\s]+)')


def sections(body):
    """'### 제목' 으로 나뉜 칸을 {제목: 내용} 으로."""
    out = {}
    for part in re.split(r"^###\s+", body or "", flags=re.M)[1:]:
        head, _, val = part.partition("\n")
        val = val.strip()
        out[head.strip()] = "" if val == "_No response_" else val
    return out


def set_section(body, head, value):
    """이슈 본문에서 한 칸의 내용을 바꿈."""
    pat = re.compile(r"(^###\s+" + re.escape(head) + r"\s*\n)(.*?)(?=^###\s|\Z)", re.M | re.S)
    if pat.search(body):
        return pat.sub(lambda m: m.group(1) + "\n" + value.strip() + "\n\n", body, count=1)
    return body.rstrip() + f"\n\n### {head}\n\n{value.strip()}\n"


def image_urls(text):
    seen, out = set(), []
    for u in URL_RE.findall(text or ""):
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def to_rgb(img):
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        return bg
    return img.convert("RGB")


def load_pages(urls, limit=None):
    """사진·PDF를 내려받아 그림 목록으로 (PDF는 쪽마다 한 장)."""
    pages = []
    for u in urls:
        req = urllib.request.Request(u, headers={"User-Agent": "ddalk-bot"})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read()
        if data[:4] == b"%PDF":
            import fitz  # PyMuPDF
            doc = fitz.open(stream=data, filetype="pdf")
            for pg in doc:
                zoom = 1440 / max(pg.rect.width, pg.rect.height)
                pix = pg.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                pages.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
                if limit and len(pages) >= limit:
                    return pages
        else:
            pages.append(to_rgb(Image.open(BytesIO(data))))
        if limit and len(pages) >= limit:
            return pages
    return pages


def write_result(msg):
    with open(os.environ.get("RESULT_FILE", "result.txt"), "w", encoding="utf-8") as f:
        f.write(msg)
