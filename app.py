"""
app.py — Streamlit entry point for Personal Life Admin Agent.

Run with:  streamlit run app.py
"""

import os
import streamlit as st

# ── Page config (must be first Streamlit call) ───────────────────────────────
st.set_page_config(
    page_title="Life Admin Agent",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Load custom CSS ──────────────────────────────────────────────────────────
css_path = os.path.join(os.path.dirname(__file__), "assets", "style.css")
if os.path.exists(css_path):
    with open(css_path) as f:
        st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)

# ── Bootstrap the database ───────────────────────────────────────────────────
from db.database import init_db
init_db()

# ── Apply the microphone-recorder bundle patches (cloud-safe, idempotent) ──
# Keeps voice input working with mono/16 kHz/30 s payloads on fresh
# installations such as Streamlit Cloud. Silently no-ops if already patched.
from utils.patch_recorder import patch_recorder
patch_recorder()

# ── Import pages ─────────────────────────────────────────────────────────────
from pages.dashboard      import render as dashboard_page
from pages.ai_planner     import render as planner_page
from pages.my_tasks       import render as tasks_page
from pages.smart_schedule import render as schedule_page
from pages.progress       import render as progress_page

# ── Sidebar navigation ───────────────────────────────────────────────────────
with st.sidebar:
    st.markdown(
        """
        <div style="padding: 1rem 0 1.5rem;">
            <div style="font-size:1.5rem; font-weight:800; color:#e2e8f0; letter-spacing:-0.5px;">
                🤖 Life Admin
            </div>
            <div style="font-size:0.75rem; color:#64748b; margin-top:4px; font-weight:500;">
                Personal AI Agent
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    page = st.radio(
        "Navigation",
        options=[
            "🏠 Dashboard",
            "🤖 AI Planner",
            "📋 My Tasks",
            "📅 Smart Schedule",
            "📈 Progress & Replan",
        ],
        label_visibility="collapsed",
    )

    st.markdown("---")
    st.markdown(
        """
        <div style="font-size:0.72rem; color:#475569; line-height:1.5;">
            <strong style="color:#94a3b8;">How it works</strong><br>
            1. Describe your tasks<br>
            2. The agent extracts, prioritizes, and schedules<br>
            3. Mark tasks complete as you go<br>
            4. Replan when things change
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("")
    st.markdown(
        '<div style="font-size:0.68rem; color:#334155;">Rule-based AI · No paid API required</div>',
        unsafe_allow_html=True,
    )

# ── Render selected page ──────────────────────────────────────────────────────
if   page == "🏠 Dashboard":          dashboard_page()
elif page == "🤖 AI Planner":         planner_page()
elif page == "📋 My Tasks":           tasks_page()
elif page == "📅 Smart Schedule":     schedule_page()
elif page == "📈 Progress & Replan":  progress_page()
