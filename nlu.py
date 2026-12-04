"""'OO아파트에서 신림역 OO식당까지 가고 싶어' 같은 문장에서 출발지·도착지 이름을 뽑는다.

장소 목록에 없는 이름(아파트·식당 등)도 찾을 수 있게 조사(에서/부터/까지/로…)를 기준으로 나누고,
조사가 없는 짧은 문장('혜화 광화문')은 앱이 아는 역·정류장 이름으로 찾는다.
뽑은 이름을 실제 좌표로 바꾸는 건 places.resolve 가 한다.
"""
import re

from routing import ALIASES

# 문장 끝의 '가고 싶어', '어떻게 가?' 같은 말은 장소 이름이 아니라서 지운다
_TAIL = re.compile(
    r"\s*(가고\s*싶[어다은].*|가려면.*|가는\s*(길|법|방법).*|어떻게.*|갈\s*(래|수|거).*|"
    r"\s가자.*|가줘.*|\s가요.*|\s가야.*|알려\s*줘.*|길\s*안내.*|안내.*|데려다.*|도와\s*줘.*|길\s*찾.*)$")  # '종로3가'의 '가'는 남긴다
_ORIGIN = re.compile(r"^(.+?)\s*(?:에서|부터)\s*(?:출발(?:해서|해|하여|할게)?)?\s*(.*)$")
HERE = "현재 위치"  # GPS 위치를 뜻하는 이름 (app.py가 실제 좌표로 바꾼다)
_HERE = re.compile(r"(여기|이곳|현재\s*위치|현\s*위치|내\s*위치|지금\s*위치|내가\s*있는\s*곳)\s*(에서|부터)")
_START_ONLY = re.compile(r"^(출발.*)?$")


def _has_final(ch):
    """한글 글자에 받침이 있는지."""
    return "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0


def _strip_dest(name):
    """도착지 뒤의 조사를 뗀다. '대학로'·'종로'처럼 이름이 '로'로 끝나는 경우는 남긴다."""
    name = name.strip()
    for p in ("까지", "으로", "에"):
        if name.endswith(p) and len(name) > len(p):
            return name[: -len(p)].strip()
    # '로'는 받침 없는 말 뒤에서만 조사다 (혜화로 → 혜화, 대학로 → 그대로)
    if name.endswith("로") and len(name) > 1 and not _has_final(name[-2]):
        if name[:-1].replace(" ", "") in ALIASES or len(name) > 3:
            return name[:-1].strip()
    return name


def _known_names(text):
    """조사가 없을 때: 앱이 아는 역·정류장 이름을 문장에서 나온 순서대로 찾는다."""
    text = text.replace(" ", "")
    taken = [False] * len(text)
    found = []
    for alias in sorted(ALIASES, key=len, reverse=True):
        i = text.find(alias)
        while i >= 0:
            span = range(i, i + len(alias))
            if not any(taken[j] for j in span):
                for j in span:
                    taken[j] = True
                found.append((i, alias))
            i = text.find(alias, i + len(alias))
    return [a for _, a in sorted(found)]


def extract(text):
    """문장에서 (출발지 이름, 도착지 이름)을 뽑는다. 없는 쪽은 None."""
    t = _TAIL.sub("", text.strip().rstrip(".?!~ ")).strip()
    t = _HERE.sub(HERE + "에서", t)  # '여기서'의 '서'는 '에서'의 줄임
    t = re.sub(r"^(여기|이곳)서\s*", HERE + "에서 ", t)
    m = _ORIGIN.match(t)
    if m:
        origin, rest = m[1].strip(), m[2].strip()
        dest = None if _START_ONLY.match(rest) else _strip_dest(rest)
        return origin or None, dest or None
    # '에서'가 없으면: 아는 이름이 2개 이상이면 앞이 출발, 뒤가 도착
    known = _known_names(t)
    if len(known) >= 2:
        return known[0], known[1]
    return None, (_strip_dest(t) or None)


def parse(text, pending=None):
    """반환: (origin, dest) 이름. 못 찾은 쪽은 이전 대화(pending)에서 채운다."""
    origin = (pending or {}).get("origin")
    dest = (pending or {}).get("dest")
    o, d = extract(text)
    if o and d:
        return o, d
    if o:
        return o, dest
    if d:
        # 도착지만 물어본 상태에서 장소 하나만 말하면 그건 출발지에 대한 대답이다
        if dest and not origin:
            return d, dest
        return origin, d
    return origin, dest
