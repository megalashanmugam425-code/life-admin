"""
AI Planner page — Natural-language input + Voice Message, generates a
plan via the agent.

Both input paths (typed text and voice transcript) feed the SAME
planning pipeline: run_agent() -> task_extractor -> deadline_analyzer
-> priority_analyzer -> scheduler. There is no separate voice engine.
"""

import streamlit as st
from datetime import datetime
from agent.core import run_agent
from utils.helpers import (
    format_deadline, duration_label, priority_badge,
    PRIORITY_COLORS, PRIORITY_BG
)
from utils.voice import transcribe_wav_bytes

try:
    from audio_recorder_streamlit import audio_recorder
    RECORDER_AVAILABLE = True
except ImportError:
    RECORDER_AVAILABLE = False


EXAMPLE_INPUTS = [
    "I have a Python assignment due tomorrow, an internship application due Friday, and an interview next Monday.",
    "I need to pay my rent by today, finish reading chapter 5 by next Wednesday, and send an email to my professor.",
    "I have a midterm exam on Thursday, a project report due next Monday, and a dentist appointment tomorrow.",
]


# ── Flush-left HTML builders (Markdown-safe, no 4+ leading spaces) ────────────

def _priority_card(task: dict, rank: int) -> str:
    priority = task.get("priority", "medium")
    bg = PRIORITY_BG.get(priority, "#f8fafc")
    title = task.get("title", "Task")
    reason = task.get("priority_reason", "")
    deadline = task.get("deadline_str", "No deadline")
    dur_val = task.get("duration") or 1.0
    duration = duration_label(dur_val)
    urgency = task.get("urgency_level", "low").capitalize()
    assumed = task.get("duration_assumed", False)
    dur_note = " &#8505; duration assumed 1h — not stated" if assumed else ""

    html = ""
    html += f'<div class="task-card priority-{priority}" style="background:{bg}">'
    html += '<div style="display:flex; justify-content:space-between; align-items:flex-start;">'
    html += f'<div class="task-title">#{rank} {title}</div>'
    html += f'<span class="badge badge-{priority}">{priority.upper()}</span>'
    html += '</div>'
    html += '<div class="task-meta" style="margin-top:0.4rem;">'
    html += f'<span>&#128197; {deadline}</span>'
    html += f'<span>&#9201; {duration}{dur_note}</span>'
    html += f'<span>&#9889; Urgency: {urgency}</span>'
    html += '</div>'
    html += f'<div style="margin-top:0.5rem; font-size:0.82rem; color:#475569; font-style:italic;">{reason}</div>'
    html += '</div>'
    return html


def _schedule_card(block: dict, idx: int) -> str:
    task = block.get("task", {})
    priority = block.get("priority", "medium")
    start = block["start"].strftime("%I:%M %p")
    end = block["end"].strftime("%I:%M %p")
    title = task.get("title", "Task")
    duration = duration_label(block.get("duration", 1.0))
    partial = ' <span class="badge badge-medium">PARTIAL</span>' if block.get("status") == "partial" else ""

    html = ""
    html += f'<div class="schedule-block priority-{priority}">'
    html += f'<div class="schedule-time">{start} &#8594; {end}</div>'
    html += f'<div class="schedule-title">{title}{partial}</div>'
    html += '<div class="task-meta">'
    html += f'<span>{priority_badge(priority)}</span>'
    html += f'<span>&#9201; {duration}</span>'
    html += '</div>'
    html += '</div>'
    return html


def _explanation_html(explanation: str) -> str:
    html = ""
    html += '<div class="explanation-box">'
    html += '<div class="label">&#129504; Agent Reasoning</div>'
    html += explanation
    html += '</div>'
    return html


# ── Shared plan-result renderer (used by BOTH typed and voice paths) ────────

def _render_plan_result(result):
    """Display the PlanResult. Identical for voice and typed input."""
    if result.errors:
        for err in result.errors:
            st.error(err)

    if not result.success and not result.tasks:
        st.warning(result.explanation)
        return

    st.success(f"Found {len(result.tasks)} task(s). Scheduled {result.total_hours:.1f}h of work.")

    tab1, tab2, tab3 = st.tabs(["📊 Task Analysis", "📅 Today's Schedule", "💬 Agent Explanation"])

    with tab1:
        st.markdown("#### Prioritized Tasks")
        st.caption("Tasks are ranked by urgency × importance. The agent works through them in this order.")

        # Ask the user for missing durations / deadlines (no silent assumptions)
        missing_duration = [t for t in result.tasks if t.get("duration_assumed")]
        missing_deadline = [t for t in result.tasks if not t.get("deadline_dt")]
        asks = []
        if missing_duration:
            asks.append(
                "**Duration not stated** for: "
                + ", ".join(f'"{t["title"]}"' for t in missing_duration)
                + " — I assumed 1h each for planning. "
                  "Please set the real durations in **My Tasks** (or mention them in your input)."
            )
        if missing_deadline:
            asks.append(
                "**Deadline not stated** for: "
                + ", ".join(f'"{t["title"]}"' for t in missing_deadline)
                + " — add deadlines in **My Tasks** so I can rank urgency correctly."
            )
        for a in asks:
            st.info(a)

        for i, task in enumerate(result.tasks, 1):
            st.markdown(_priority_card(task, i), unsafe_allow_html=True)

    with tab2:
        if result.schedule_blocks:
            st.markdown(f"#### Your Schedule — {result.total_hours:.1f}h planned")
            for idx, block in enumerate(result.schedule_blocks):
                st.markdown(_schedule_card(block, idx), unsafe_allow_html=True)
        else:
            st.info("No blocks were scheduled. Try increasing available hours.")

        if result.deferred:
            st.markdown("#### ⏭ Partially Scheduled — Remainder Deferred")
            for t in result.deferred:
                remaining = duration_label(t.get("duration", 0))
                reason = t.get("postpone_reason", "Not enough time to finish this task today.")
                st.markdown(
                    f'<div class="task-card priority-{t.get("priority","medium")}">'
                    f'<div class="task-title">⏭ {t["title"]}</div>'
                    f'<div class="task-meta"><span>⏱ {remaining} still needed</span></div>'
                    f'<div style="margin-top:0.4rem; font-size:0.8rem; color:#64748b; font-style:italic;">{reason}</div>'
                    f"</div>",
                    unsafe_allow_html=True,
                )

        if result.unscheduled:
            st.markdown("#### 📌 Postponed — Not Scheduled Today")
            for t in result.unscheduled:
                reason = t.get("postpone_reason", "Did not fit in the available time window.")
                st.markdown(
                    f'<div class="task-card">'
                    f'<div class="task-title">📌 {t["title"]}</div>'
                    f'<div class="task-meta"><span>⏱ {duration_label(t.get("duration",1))}</span>'
                    f'<span>{priority_badge(t.get("priority","low"))}</span></div>'
                    f'<div style="margin-top:0.4rem; font-size:0.8rem; color:#64748b; font-style:italic;">{reason}</div>'
                    f"</div>",
                    unsafe_allow_html=True,
                )

    with tab3:
        st.markdown(_explanation_html(result.explanation), unsafe_allow_html=True)
        st.markdown("")
        st.caption(
            "This plan was generated using rule-based priority analysis "
            "(urgency × importance). No paid AI service is required."
        )


# ── Voice Message section ────────────────────────────────────────────────────

def _render_voice_section(available_hours: float) -> None:
    """Record, transcribe, edit, and plan from a voice message."""
    st.markdown("### 🎤 Voice Message")
    st.caption(
        "Click the microphone and speak your tasks naturally. Your voice is "
        "transcribed in memory only — nothing is recorded permanently. "
        "You can edit the transcript before planning."
    )

    if not RECORDER_AVAILABLE:
        st.info(
            "Voice input isn't available in this installation "
            "(`audio-recorder-streamlit` missing). Use the text input below — "
            "everything else works normally."
        )
        return

    # ── Debug panel (always visible so the user can confirm capture works) ──
    debug_placeholder = st.empty()

    # ── Recording controls ────────────────────────────────────────────────────
    rec_col, hint_col = st.columns([1, 3])
    with rec_col:
        audio_bytes = audio_recorder(
            text="",
            sample_rate=16000,      # 16 kHz — speech-quality, small payload
            energy_threshold=0.01,
            pause_threshold=2.5,
            neutral_color="#6366f1",
            recording_color="#de1212",
            icon_name="microphone",
            icon_size="2x",
            key="voice_recorder",
        )
    with hint_col:
        st.markdown(
            "**How to record:**  \n"
            "1. Click the microphone icon — it turns 🔴 red.  \n"
            "2. Speak your tasks clearly (max **30 seconds** — it auto-stops).  \n"
            "3. Pause ~2.5 s or click again to stop.  \n"
            "4. Edit the transcript if needed, then click **Plan My Tasks**."
        )

    # ── Debug output ──────────────────────────────────────────────────────────
    MIC_MARKERS = {b"MIC_PERMISSION_DENIED", b"MIC_SILENT"}

    if audio_bytes in MIC_MARKERS:
        if audio_bytes == b"MIC_PERMISSION_DENIED":
            debug_placeholder.error(
                "🎙️ **Microphone access was denied by the browser.**  \n"
                "The recording cannot start without microphone permission.  \n"
                "**Fix:** click the 🔒 / 🎙️ icon in your browser's address bar → "
                "set Microphone to **Allow** → reload the page.  \n"
                "Then click the microphone icon again. You can also use the "
                "**⌨️ Type Instead** section below — it uses the same planner."
            )
        else:
            debug_placeholder.warning(
                "🎙️ **Microphone reachable but no sound detected.**  \n"
                "The mic stream opened but the first audio buffer was silent. "
                "Check that the correct input device is selected in Windows Sound Settings, "
                "and that the microphone is not muted."
            )
    elif audio_bytes is None:
        debug_placeholder.info(
            "🎙️ **Audio capture debug:**  \n"
            "• Status: waiting for recording  \n"
            "• Audio data: `None` — no recording yet  \n"
            "• If the icon turned red and back but nothing changed here, "
            "see the troubleshooting note below."
        )
    else:
        from utils.voice import wav_info
        size = len(audio_bytes)
        size_kb = size / 1024
        size_str = f"{size_kb:.1f} KB" if size_kb < 1024 else f"{size_kb/1024:.2f} MB"
        is_valid = size > 1000
        status = "✅ captured successfully" if is_valid else "⚠️ suspiciously small — may be empty"
        info = wav_info(audio_bytes)
        dur_str = f"{info.get('duration_s','?')} s" if info else "unknown"
        ch_str  = f"{info.get('channels','?')}-channel" if info else "unknown"
        sr_str  = f"{info.get('sample_rate','?')} Hz" if info else "unknown"
        riff_ok = audio_bytes[:4] == b"RIFF"
        debug_placeholder.success(
            f"🎙️ **Audio capture debug:**  \n"
            f"• Status: {status}  \n"
            f"• Size: **{size_str}** ({size:,} bytes)  \n"
            f"• WAV header: `{'RIFF ✅' if riff_ok else 'missing ⚠️'}`  \n"
            f"• Format: {ch_str}, {sr_str}, {dur_str}  \n"
            f"• WebSocket safety: "
            f"{'✅ well under 25 MB limit' if size < 5*1024*1024 else '⚠️ large — may hit limit'}"
        )

    # ── Process a new recording ───────────────────────────────────────────────
    if audio_bytes and audio_bytes not in MIC_MARKERS:
        recording_hash = hash(audio_bytes)
        if st.session_state.get("voice_bytes_hash") != recording_hash:
            st.session_state["voice_bytes_hash"] = recording_hash
            with st.spinner("🎧 Transcribing speech..."):
                result = transcribe_wav_bytes(audio_bytes)
            if result.success:
                st.session_state["voice_transcript"] = result.text
                st.success("Transcription ready — review and edit below, then click Plan My Tasks.")
            else:
                st.error(result.error)

    transcript = st.text_area(
        "Transcript (editable — fix any speech errors before planning)",
        height=120,
        key="voice_transcript",
        placeholder="Your recognized speech appears here after recording…",
    )

    v_c1, v_c2 = st.columns(2)
    with v_c1:
        plan_voice = st.button(
            "🧠 Plan My Tasks",
            type="primary",
            use_container_width=True,
            disabled=not transcript.strip(),
        )
    with v_c2:
        clear_voice = st.button("🗑 Clear Voice Input", use_container_width=True)

    with st.expander("🔧 Troubleshooting — microphone not capturing?"):
        st.markdown(
            "**Check these in order:**\n\n"
            "1. **Browser permission** — your browser must allow microphone access for `localhost`. "
            "Look for a 🔒 or 🎙️ icon in the address bar. Click it and set Microphone to **Allow**.\n\n"
            "2. **Browser compatibility** — Chrome or Edge work best. "
            "Firefox may require `media.navigator.enabled = true` in `about:config`.\n\n"
            "3. **Default microphone** — open Windows Sound Settings → Input and confirm your "
            "microphone is selected and not muted. Test it with the bar that reacts to your voice.\n\n"
            "4. **Debug panel above** — after clicking the icon and speaking, the debug panel "
            "shows the exact byte count. If it shows `None`, the browser did not send audio. "
            "If it shows a small size (< 1 KB), you spoke before the recorder was ready — wait "
            "half a second after clicking before speaking.\n\n"
            "5. **HTTPS / localhost** — `MediaRecorder` requires a secure context. "
            "Running on `localhost:8501` is always treated as secure by modern browsers.\n\n"
            "6. **Still not working?** Use the **⌨️ Type Instead** section below — "
            "it uses the same planning pipeline and produces identical results."
        )

    if clear_voice:
        for key in ("voice_transcript", "voice_bytes_hash"):
            st.session_state.pop(key, None)
        st.rerun()

    if plan_voice and transcript.strip():
        with st.spinner("Analyzing your spoken tasks..."):
            result = run_agent(transcript.strip(), available_hours, start_time=datetime.now())
        _render_plan_result(result)


# ── Page render ───────────────────────────────────────────────────────────────

def render():
    st.markdown("## 🤖 AI Planner")
    st.markdown(
        "Describe your tasks in plain English — by typing or speaking. "
        "The agent will extract them, prioritize by urgency and importance, "
        "and build a schedule that fits your available time."
    )

    # ── Example input quick-fill ──────────────────────────────────────────────
    with st.expander("💡 Try an example"):
        for i, ex in enumerate(EXAMPLE_INPUTS):
            if st.button(f"Example {i+1}", key=f"ex_{i}"):
                st.session_state["planner_input"] = ex

    # ── Shared available-hours control (used by both input paths) ────────────
    available_hours = st.number_input(
        "Available hours today",
        min_value=0.5,
        max_value=16.0,
        value=3.0,
        step=0.5,
        help="How many hours can you realistically work today? "
             "(The agent also reads this from your text if you mention it.)",
    )

    st.markdown("---")

    # ── Voice input ───────────────────────────────────────────────────────────
    _render_voice_section(available_hours)

    st.markdown("---")

    # ── Typed input form ──────────────────────────────────────────────────────
    st.markdown("### ⌨️ Type Instead")
    with st.form("planner_form"):
        user_input = st.text_area(
            "What do you need to get done?",
            value=st.session_state.get("planner_input", ""),
            placeholder=(
                "E.g. I have a Python assignment due tomorrow, "
                "an internship application due Friday, and an interview next Monday. "
                "I have 3 hours available today."
            ),
            height=120,
            key="planner_text_input",
        )

        st.markdown(
            "⏰ To start the schedule at a specific time (e.g. 6 PM), "
            "mention it in your text: *'I have 3 hours available from 6 PM.'*"
        )

        submitted = st.form_submit_button("🧠 Generate Plan", type="primary", use_container_width=True)

    if submitted:
        if not user_input.strip():
            st.warning("Please describe your tasks before generating a plan.")
            return

        with st.spinner("Analyzing your tasks..."):
            result = run_agent(user_input.strip(), available_hours, start_time=datetime.now())
        _render_plan_result(result)
