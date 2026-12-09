"""하루 작업 내용을 노션 페이지에 날짜별로 정리한다.

그날의 git 커밋(시간·메시지·바뀐 파일), 아직 커밋하지 않은 변경, '내일할것' 메모를 모아
노션 페이지에 '📅 2026-12-03 (목) 작업 기록' 토글 제목 아래에 적는다.
같은 날짜로 다시 실행하면 그 날짜 기록을 지우고 새로 써서, 하루에 여러 번 돌려도 하나만 남는다.

사용법:
    python worklog.py              # 오늘
    python worklog.py 2026-12-03   # 특정 날짜
    python worklog.py --note "기획서 PDF 작성"            # 코드 밖에서 한 일을 오늘 기록에 더한다
    python worklog.py 2026-12-03 --note "시연영상 제작"   # 그 날짜 기록에 더한다
    (메모는 worklog_notes.json에 날짜별로 남아서, 다시 실행해도 지워지지 않는다)

필요한 설정 (.env):
    NOTION_TOKEN = "ntn_..."                              # 노션 통합(Integration) 시크릿
    NOTION_PAGE_ID = "470fdf85528f82bebc4f8193b365a767"   # 기록할 페이지
"""
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).parent
API = "https://api.notion.com/v1"
TODO_FILE = ROOT / "내일할것"
NOTES_FILE = ROOT / "worklog_notes.json"   # 코드 밖에서 한 일 {날짜: [내용, …]}
REPO_URL = "https://github.com/blueberryackis/2026_2_AI-X_miniproject"
WEEKDAY = "월화수목금토일"


def env(name):
    """.env 파일에서 값을 읽는다 (realtime.py와 같은 형식: KEY = "값")."""
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                if k.strip() == name:
                    return v.strip().strip('"').strip("'")
    return ""


def git(*args):
    out = subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=ROOT,
                         capture_output=True, text=True, encoding="utf-8")
    return out.stdout.strip()


# ---------------------------------------------------------------- 그날 한 일 모으기
def commits_on(day):
    """[(시각, 해시, 메시지, [바뀐 파일], 추가줄, 삭제줄)] — 그날 커밋, 시간순."""
    nxt = day + dt.timedelta(days=1)
    # 구분자는 눈에 보이는 글자로 (제어문자는 strip()이 공백으로 보고 지워 버린다)
    log = git("log", "--reverse", f"--since={day} 00:00", f"--until={nxt} 00:00",
              "--format=@@COMMIT@@%h|~|%ad|~|%s", "--date=format:%H:%M", "--numstat")
    out = []
    for chunk in log.split("@@COMMIT@@")[1:]:
        head, *rest = chunk.strip().split("\n")
        h, time, msg = head.split("|~|", 2)
        files, add, dele = [], 0, 0
        for line in rest:
            parts = line.split("\t")
            if len(parts) == 3:
                a, d, f = parts
                files.append(f)
                add += int(a) if a.isdigit() else 0
                dele += int(d) if d.isdigit() else 0
        out.append((time, h, msg, files, add, dele))
    return out


def uncommitted():
    return [line[3:] for line in git("status", "--porcelain").splitlines() if line.strip()]


def notes_on(day):
    if not NOTES_FILE.exists():
        return []
    return json.loads(NOTES_FILE.read_text(encoding="utf-8")).get(str(day), [])


def add_notes(day, items):
    data = json.loads(NOTES_FILE.read_text(encoding="utf-8")) if NOTES_FILE.exists() else {}
    have = data.setdefault(str(day), [])
    have += [i for i in items if i not in have]
    NOTES_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def todo_lines():
    if not TODO_FILE.exists():
        return []
    lines = [l.strip().lstrip("#-* ").strip() for l in TODO_FILE.read_text(encoding="utf-8").splitlines()]
    lines = [l.removeprefix("내일할것").strip().lstrip("->:").strip() for l in lines]  # '내일할것 -> …' 머리말 제거
    return [l for l in lines if l]


# ---------------------------------------------------------------- 노션 블록 만들기
def text(s, link=None, bold=False, code=False):
    t = {"type": "text", "text": {"content": s[:1900]}}
    if link:
        t["text"]["link"] = {"url": link}
    if bold or code:
        t["annotations"] = {"bold": bold, "code": code}
    return t


def block(kind, *rich, children=None, **extra):
    body = {"rich_text": list(rich), **extra}
    if children:
        body["children"] = children
    return {"object": "block", "type": kind, kind: body}


def title_of(day):
    return f"📅 {day} ({WEEKDAY[day.weekday()]}) 작업 기록"


def build(day):
    commits = commits_on(day)
    pending = uncommitted() if day == dt.date.today() else []
    files = sorted({f for c in commits for f in c[3]})
    add, dele = sum(c[4] for c in commits), sum(c[5] for c in commits)

    notes = notes_on(day)
    kids = [block("callout", text(f"커밋 {len(commits)}개 · 바뀐 파일 {len(files)}개 · "
                                  f"+{add} / -{dele}줄"), icon={"type": "emoji", "emoji": "📊"})]
    kids.append(block("heading_3", text("✅ 한 일")))
    kids += [block("bulleted_list_item", text("📎 ", bold=True), text(n)) for n in notes]
    if commits:
        for time, h, msg, fs, a, d in commits:
            sub = [block("bulleted_list_item", text(f, code=True)) for f in fs[:15]]
            if len(fs) > 15:
                sub.append(block("bulleted_list_item", text(f"외 {len(fs) - 15}개 파일")))
            kids.append(block("bulleted_list_item", text(f"{time} ", bold=True), text(msg),
                              text(f"  ({h})", link=f"{REPO_URL}/commit/{h}"), children=sub or None))
    elif not notes:
        kids.append(block("paragraph", text("이날 커밋한 작업이 없어요.")))
    if pending:
        kids.append(block("heading_3", text("🕓 아직 커밋하지 않은 변경")))
        kids += [block("bulleted_list_item", text(f, code=True)) for f in pending[:20]]
    todos = todo_lines()
    if todos:
        kids.append(block("heading_3", text("📝 내일 할 것")))
        kids += [block("to_do", text(t), checked=False) for t in todos]
    return block("heading_2", text(title_of(day)), children=kids, is_toggleable=True)


# ---------------------------------------------------------------- 노션에 쓰기
def notion(method, path, token, **kw):
    res = requests.request(method, f"{API}{path}", timeout=20, **kw, headers={
        "Authorization": f"Bearer {token}", "Notion-Version": "2022-06-28",
        "Content-Type": "application/json"})
    if res.status_code >= 400:
        msg = res.json().get("message", res.text[:200])
        hint = ""
        if res.status_code in (401, 403):
            hint = "\n→ NOTION_TOKEN이 맞는지 확인하세요."
        elif res.status_code == 404:
            hint = "\n→ 노션 페이지 오른쪽 위 ⋯ → '연결' 에서 만든 통합을 추가했는지 확인하세요."
        sys.exit(f"노션 오류 {res.status_code}: {msg}{hint}")
    return res.json()


LOG_PAGE = "📒 미니프로젝트 작업 기록"
INTRO = "PaceGuide 미니프로젝트의 날짜별 작업 기록이에요. 최신 날짜가 위에 와요. (worklog.py가 작성)"


def children(block_id, token):
    """블록의 자식 전부 (100개씩 나눠 받는다)."""
    out, cursor = [], None
    while True:
        q = {"page_size": 100, **({"start_cursor": cursor} if cursor else {})}
        res = notion("GET", f"/blocks/{block_id}/children", token, params=q)
        out += res["results"]
        if not res.get("has_more"):
            return out
        cursor = res["next_cursor"]


def plain(b):
    return "".join(t["plain_text"] for t in b[b["type"]].get("rich_text", []))


def log_page(parent, token):
    """부모 페이지(플래너) 안의 '📒 미니프로젝트 작업 기록' 하위 페이지 id. 없으면 만든다."""
    for b in children(parent, token):
        if b["type"] == "child_page" and b["child_page"]["title"] == LOG_PAGE:
            return b["id"]
    page = notion("POST", "/pages", token, json={
        "parent": {"page_id": parent}, "icon": {"type": "emoji", "emoji": "📒"},
        "properties": {"title": {"title": [text(LOG_PAGE)]}},
        "children": [block("callout", text(INTRO), icon={"type": "emoji", "emoji": "🚇"})]})
    return page["id"]


def main():
    args, notes = sys.argv[1:], []
    while "--note" in args:   # --note "내용" (여러 번 써도 된다)
        i = args.index("--note")
        notes.append(args[i + 1])
        del args[i:i + 2]
    day = dt.date.fromisoformat(args[0]) if args else dt.date.today()
    if notes:
        add_notes(day, notes)
    token, parent = env("NOTION_TOKEN"), env("NOTION_PAGE_ID").replace("-", "")
    if not token or not parent:
        sys.exit(".env에 NOTION_TOKEN 과 NOTION_PAGE_ID 를 넣어 주세요.")
    page = log_page(parent, token)

    # 같은 날짜 기록이 이미 있으면 지우고 다시 쓴다
    title = title_of(day)
    blocks = children(page, token)
    for b in blocks:
        if b["type"] == "heading_2" and plain(b) == title:
            notion("DELETE", f"/blocks/{b['id']}", token)

    # 최신 날짜가 위에 오도록 맨 위 안내 문구 바로 다음에 넣는다
    intro = next((b["id"] for b in blocks if b["type"] == "callout" and plain(b) == INTRO), None)
    body = {"children": [build(day)], **({"after": intro} if intro else {})}
    notion("PATCH", f"/blocks/{page}/children", token, json=body)
    print(f"노션 '{LOG_PAGE}'에 '{title}' 를 기록했어요: https://www.notion.so/{page.replace('-', '')}")


if __name__ == "__main__":
    main()
