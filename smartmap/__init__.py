"""지도 컴포넌트 (Streamlit 양방향 컴포넌트).

- mode "pick": 출발지·도착지 고르기 (지도를 누르면 그 좌표를 파이썬으로 보낸다)
- mode "guide": 고른 경로대로 이동 현황을 실시간으로 보여 준다 (시연용 가상 이동)
"""
from pathlib import Path

import streamlit.components.v1 as components

smartmap = components.declare_component("smartmap", path=str(Path(__file__).parent))
