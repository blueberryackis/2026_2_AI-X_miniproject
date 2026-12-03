"""'종로3가역에서 출발해서 광화문역까지 가고싶어' 같은 문장에서 출발지·도착지를 찾는다."""
from routing import ALIASES

# 긴 이름부터 찾아야 '광화문광장'이 '광화문'으로 잘못 잡히지 않는다
_NAMES = sorted(ALIASES, key=len, reverse=True)
_SUFFIX = ("버스정류장", "버스정류소", "정류장", "정류소", "역")
_ORIGIN = ("에서", "부터")
_DEST = ("까지", "으로", "로", "에", "가고", "가는", "갈")


def find_places(text):
    """문장 속 장소를 나온 순서대로 [(이름, 역할)] 로 돌려준다. 역할: 'origin'/'dest'/None"""
    text = text.replace(" ", "")  # '혜화 역', '종로 3가'처럼 띄어 써도 찾기
    taken = [False] * len(text)
    found = []
    for alias in _NAMES:
        start = 0
        while True:
            i = text.find(alias, start)
            if i < 0:
                break
            span = range(i, i + len(alias))
            if not any(taken[j] for j in span):
                for j in span:
                    taken[j] = True
                tail = text[i + len(alias):]
                for s in _SUFFIX:
                    if tail.startswith(s):
                        tail = tail[len(s):]
                        break
                role = None
                if tail.startswith(_ORIGIN):
                    role = "origin"
                elif tail.startswith(_DEST):
                    role = "dest"
                found.append((i, ALIASES[alias], role))
            start = i + len(alias)
    found.sort()
    return [(n, r) for _, n, r in found]


def parse(text, pending=None):
    """반환: (origin, dest). 못 찾은 쪽은 None. pending은 이전 대화에서 알아낸 값."""
    origin = (pending or {}).get("origin")
    dest = (pending or {}).get("dest")
    found = find_places(text)
    if len(found) >= 2:
        o = next((n for n, r in found if r == "origin"), None)
        d = next((n for n, r in found if r == "dest"), None)
        if o and d:
            return o, d
        if o:
            d = next(n for n, r in found if n != o)
            return o, d
        if d:
            o = next(n for n, r in found if n != d)
            return o, d
        return found[0][0], found[1][0]
    if len(found) == 1:
        n, r = found[0]
        if r == "origin" or (r is None and dest and not origin):
            return n, dest
        return origin, n
    return origin, dest
