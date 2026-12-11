"""테스트 전용 가짜 streamlit: session_state·button 콜백만 흉내 낸다(실제 Streamlit 없이 로직·키 충돌 검증).
버튼은 렌더 때마다 기록되고, click(key)는 Streamlit과 같이 'on_click 콜백 실행 → 다시 렌더' 순서를 재현한다."""
import sys
import types
from unittest.mock import MagicMock


class State(dict):
    __getattr__ = lambda self, k: self[k] if k in self else (_ for _ in ()).throw(AttributeError(k))
    __setattr__ = dict.__setitem__
    __delattr__ = dict.__delitem__


def _cache_data(*a, **k):
    def deco(fn):
        fn.clear = lambda: None
        return fn
    return deco(a[0]) if a and callable(a[0]) else deco


class Rec:
    """한 번의 렌더에서 만들어진 버튼/마크다운을 모은다."""
    def __init__(self):
        self.buttons, self.markdown, self.keys_seen = {}, [], []

    def button(self, label, key=None, on_click=None, args=(), **kw):
        assert key is not None, f"key 없는 버튼: {label}"
        assert key not in self.buttons, f"DuplicateWidgetID: {key}"
        self.buttons[key] = {"label": label, "on_click": on_click, "args": args, "type": kw.get("type")}
        return False


def install():
    # 여러 테스트 모듈이 import될 때 같은 가짜 streamlit을 공유한다(utils가 한 번만 묶이므로 객체가 어긋나지 않게)
    prev = sys.modules.get("streamlit")
    if prev is not None and getattr(prev, "_fake", False):
        return prev
    st = types.ModuleType("streamlit")
    st._fake = True
    st.session_state = State()
    st.cache_data = _cache_data
    st.rec = Rec()
    st.secrets = {}
    st.toast = lambda *a, **k: st.toasts.append(a[0]) if hasattr(st, "toasts") else None
    st.toasts = []
    st.button = lambda label, **kw: st.rec.button(label, **kw)
    st.markdown = lambda body, **kw: st.rec.markdown.append(body)
    class Col:
        button = lambda self, label, **kw: st.rec.button(label, **kw)
        markdown = lambda self, body, **kw: st.rec.markdown.append(body)
        __getattr__ = lambda self, name: MagicMock()
    st.columns = lambda spec, **kw: [Col() for _ in range(spec if isinstance(spec, int) else len(spec))]
    for name in ("caption", "error", "info", "warning", "success", "rerun", "flash"):
        setattr(st, name, MagicMock())
    comp = types.ModuleType("streamlit.components"); comp_v1 = types.ModuleType("streamlit.components.v1")
    comp_v1.html = MagicMock(); comp.v1 = comp_v1
    sys.modules.update({"streamlit": st, "streamlit.components": comp, "streamlit.components.v1": comp_v1})
    return st
