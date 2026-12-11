"""
딸깍넷 인스타 자동화 봇 (무료, 공식 Instagram API 사용)

기능
  publish : queue.json 에서 오늘 올릴 카드뉴스 1개를 인스타에 올림
  dm      : 최근 게시물 댓글을 확인해서, 키워드(예: '정보')를 단 사람에게 정보 DM 1회 발송
  refresh : 액세스 토큰 유효기간 연장 (60일짜리 토큰을 다시 60일로)
  report  : 팔로워·좋아요·댓글 숫자를 모아 report.json 에 저장 (현황 사이트에서 보여줌)

필요한 환경변수 (GitHub Secrets 에 넣음)
  IG_TOKEN   : 인스타 액세스 토큰
  IG_USER_ID : 인스타 계정 ID (숫자)

외부 라이브러리 없이 파이썬 기본 기능만 사용.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

def api_base():
    """토큰 종류에 맞는 주소를 고름.
    IG로 시작하는 토큰(인스타 로그인) → graph.instagram.com
    그 밖의 토큰(비즈니스·시스템 사용자 토큰, 통합 로그인) → graph.facebook.com"""
    tok = os.environ.get("IG_TOKEN", "").strip()
    host = "graph.instagram.com" if tok.startswith("IG") else "graph.facebook.com"
    return f"https://{host}/v24.0"
HERE = os.path.dirname(os.path.abspath(__file__))
QUEUE_FILE = os.path.join(HERE, "queue.json")
STATE_FILE = os.path.join(HERE, "state.json")
CONFIG_FILE = os.path.join(HERE, "config.json")
REPORT_FILE = os.path.join(HERE, "report.json")
KST = timezone(timedelta(hours=9))


# ---------- 공통 ----------
def load(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def env(name):
    v = os.environ.get(name, "").strip()
    if not v:
        sys.exit(f"[오류] 환경변수 {name} 가 비어 있어요. GitHub Secrets 를 확인하세요.")
    return v


def call(method, path, params=None, body=None):
    """Instagram API 호출. 실패하면 메시지를 보여주고 예외를 던짐."""
    params = dict(params or {})
    url = f"{api_base()}/{path}"
    headers = {"Authorization": f"Bearer {env('IG_TOKEN')}"}
    data = None
    if method == "GET":
        if params:
            url += "?" + urllib.parse.urlencode(params)
    else:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body if body is not None else params).encode()
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")
        raise RuntimeError(f"API 오류 {e.code} ({path}): {msg}") from None


# ---------- 1) 업로드 ----------
def folder_urls(folder):
    """저장소 안 폴더의 사진들을 인터넷 주소로 바꿈 (공개 저장소라서 누구나 볼 수 있는 주소).
    인스타 API는 JPG 사진만 받아요."""
    path = os.path.join(HERE, folder)
    files = sorted(f for f in os.listdir(path) if f.lower().endswith((".jpg", ".jpeg")))
    skipped = [f for f in os.listdir(path) if f.lower().endswith(".png")]
    if skipped:
        print(f"[주의] PNG는 인스타 API가 안 받아서 빠졌어요: {skipped} → JPG로 바꿔서 넣어주세요.")
    repo = env("GITHUB_REPOSITORY")  # 예: fourbro/ddalk-insta-bot (Actions가 자동으로 넣어줌)
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    base = f"https://raw.githubusercontent.com/{repo}/{branch}/{folder.strip('/')}"
    return [f"{base}/{urllib.parse.quote(f)}" for f in files]


def wait_ready(container_id, tries=30):
    for _ in range(tries):
        st = call("GET", container_id, {"fields": "status_code"}).get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"사진 처리 실패: {container_id} ({st})")
        time.sleep(5)
    raise RuntimeError("사진 처리 시간이 너무 오래 걸려요.")


def publish():
    uid = env("IG_USER_ID")
    queue = load(QUEUE_FILE, [])
    state = load(STATE_FILE, {"published": [], "posts": {}, "replied": []})
    done = set(state["published"])

    today = datetime.now(KST).date().isoformat()
    # 날짜가 오늘이거나 지난 것 중, 아직 안 올린 첫 번째
    item = next((q for q in queue
                 if q["id"] not in done and q.get("caption")
                 and q.get("date", today) <= today), None)
    if not item:
        print("오늘 올릴 카드뉴스가 없어요.")
        return

    urls = item.get("images") or folder_urls(item["folder"])
    if not 2 <= len(urls) <= 20:
        raise RuntimeError(f"[{item['id']}] 사진은 2~20장이어야 해요 (지금 {len(urls)}장).")

    print(f"업로드 시작: {item['id']} ({len(urls)}장)")
    children = []
    for u in urls:
        c = call("POST", f"{uid}/media", body={"image_url": u, "is_carousel_item": True})
        children.append(c["id"])
    for c in children:
        wait_ready(c)

    album = call("POST", f"{uid}/media", body={
        "media_type": "CAROUSEL",
        "children": ",".join(children),
        "caption": item["caption"],
    })
    wait_ready(album["id"])
    media = call("POST", f"{uid}/media_publish", body={"creation_id": album["id"]})

    state["published"].append(item["id"])
    # 이 게시물에 '정보' 댓글이 달리면 보낼 DM 내용 저장
    state["posts"][media["id"]] = {
        "id": item["id"],
        "keyword": item.get("keyword"),
        "dm": item.get("dm"),
        "published_at": datetime.now(KST).isoformat(),
    }
    save(STATE_FILE, state)
    print(f"업로드 완료: {item['id']} → 게시물 ID {media['id']}")


# ---------- 2) 정보 댓글 → DM ----------
def dm():
    uid = env("IG_USER_ID")
    cfg = load(CONFIG_FILE, {})
    state = load(STATE_FILE, {"published": [], "posts": {}, "replied": []})
    replied = set(state["replied"])
    default_kw = cfg.get("keyword", "정보")
    default_dm = cfg.get("default_dm", "")
    my_name = cfg.get("my_username", "").lower()

    # 최근 게시물 10개 확인 (DM은 댓글 단 지 7일 안에만 보낼 수 있음)
    media = call("GET", f"{uid}/media", {"fields": "id,caption,timestamp", "limit": 10})["data"]
    limit_time = datetime.now(timezone.utc) - timedelta(days=7)
    sent = 0

    for m in media:
        info = state["posts"].get(m["id"], {})
        kw = (info.get("keyword") or default_kw).strip()
        text = info.get("dm") or default_dm
        if not text:
            continue  # 보낼 내용이 없는 게시물은 건너뜀

        comments = call("GET", f"{m['id']}/comments",
                        {"fields": "id,text,username,timestamp", "limit": 50}).get("data", [])
        for c in comments:
            if c["id"] in replied:
                continue
            if (c.get("username") or "").lower() == my_name:
                continue  # 내가 단 댓글은 무시
            if kw not in (c.get("text") or ""):
                continue
            ts = datetime.strptime(c["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
            if ts < limit_time:
                replied.add(c["id"])
                continue
            try:
                call("POST", f"{uid}/messages", body={
                    "recipient": {"comment_id": c["id"]},
                    "message": {"text": text},
                })
                sent += 1
                state.setdefault("dm_log", []).append(
                    {"t": datetime.now(KST).isoformat(timespec="minutes"),
                     "post": info.get("id", m["id"])})
                state["dm_log"] = state["dm_log"][-1000:]
                print(f"DM 보냄: @{c.get('username')} (게시물 {info.get('id', m['id'])})")
            except RuntimeError as e:
                print(f"DM 실패: @{c.get('username')} → {e}")
            replied.add(c["id"])
            time.sleep(2)  # 천천히 보내기

    state["replied"] = sorted(replied)[-3000:]  # 너무 커지지 않게 최근 것만 기록
    save(STATE_FILE, state)
    print(f"이번에 보낸 DM: {sent}개")


# ---------- 3) 현황 보고서 ----------
def report():
    """사이트에서 볼 숫자를 모음. 댓글 단 사람 아이디 같은 개인정보는 저장하지 않음."""
    uid = env("IG_USER_ID")
    old = load(REPORT_FILE, {})
    state = load(STATE_FILE, {"published": [], "posts": {}, "replied": [], "dm_log": []})
    acc = call("GET", uid, {"fields": "username,followers_count,follows_count,media_count,profile_picture_url"})
    media = call("GET", f"{uid}/media", {
        "fields": "id,caption,timestamp,like_count,comments_count,permalink,media_type,media_url,thumbnail_url",
        "limit": 50}).get("data", [])
    posts = []
    for m in media:
        cap = (m.get("caption") or "").strip().split("\n")[0][:80]
        posts.append({
            "id": m["id"], "time": m.get("timestamp"), "title": cap,
            "likes": m.get("like_count", 0), "comments": m.get("comments_count", 0),
            "link": m.get("permalink"), "thumb": m.get("thumbnail_url") or m.get("media_url"),
            "auto": m["id"] in state.get("posts", {}),
        })
    today = datetime.now(KST).date().isoformat()
    history = old.get("history", {})
    history[today] = {"followers": acc.get("followers_count", 0),
                      "likes": sum(p["likes"] for p in posts)}
    history = dict(sorted(history.items())[-180:])
    save(REPORT_FILE, {
        "updated": datetime.now(KST).isoformat(timespec="minutes"),
        "account": {k: acc.get(k) for k in
                    ("username", "followers_count", "follows_count", "media_count", "profile_picture_url")},
        "posts": posts,
        "history": history,
        "dm_log": state.get("dm_log", [])[-300:],
        "dm_total": len(state.get("dm_log", [])),
    })
    print(f"보고서 저장: 팔로워 {acc.get('followers_count')}명, 게시물 {len(posts)}개")


# ---------- 4) 토큰 연장 ----------
def refresh():
    if not env("IG_TOKEN").startswith("IG"):
        print("시스템 사용자 토큰은 만료되지 않아서 연장할 필요가 없어요.")
        return
    url = ("https://graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token"
           f"&access_token={urllib.parse.quote(env('IG_TOKEN'))}")
    with urllib.request.urlopen(url, timeout=60) as r:
        data = json.loads(r.read().decode())
    days = int(data.get("expires_in", 0)) // 86400
    token = data["access_token"]
    print(f"::add-mask::{token}")  # 실행 기록(로그)에 토큰이 보이지 않게 가림
    # 새 토큰은 파일에 잠깐 저장 → 다음 단계에서 GitHub Secret 에 다시 넣고 바로 지움
    with open(os.path.join(HERE, ".new_token"), "w") as f:
        f.write(token)
    print(f"토큰 연장 완료: 앞으로 약 {days}일 사용 가능")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    {"publish": publish, "dm": dm, "refresh": refresh, "report": report}.get(
        cmd, lambda: sys.exit("사용법: python bot.py [publish|dm|refresh|report]"))()
