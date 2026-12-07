"""로봇·전동휠체어 호출 지도 (양방향 Streamlit 컴포넌트). 화면은 같은 폴더의 index.html."""
from pathlib import Path

import streamlit.components.v1 as components

callmap = components.declare_component("callmap", path=str(Path(__file__).parent))
