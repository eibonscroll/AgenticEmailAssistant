# streamlit_app.py
import os, sys, json
from pathlib import Path
from config.settings import SETTINGS


os.environ.setdefault("HOME", "/home/appuser")
os.environ.setdefault("STREAMLIT_BROWSER_GATHER_USAGE_STATS", "false")

# Make sure Python can see sibling packages like "config"
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))  # -> /app
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
# ---------------------------------------------------------------

from typing import Any, Dict, List, Optional
import streamlit as st
from streamlit.components.v1 import html as st_html

from config.settings import SETTINGS
from workflow.langgraph_flow import run_pipeline, PipelineInputs  # UI -> workflow

def _ensure_profile_file():
    """If /data/user_profiles.json doesn't exist, seed it from the repo default."""
    dst = Path(SETTINGS.USER_PROFILES_PATH)
    src = Path(SETTINGS.DEFAULT_PROFILES_PATH)
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() and src.exists():
            dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    except Exception as e:
        st.warning(f"Profile init warning: {e}")

def load_profiles_default():
    """Try persisted path → repo path → sample."""
    candidates = [Path(SETTINGS.USER_PROFILES_PATH), Path(SETTINGS.DEFAULT_PROFILES_PATH)]
    for p in candidates:
        try:
            if p.exists():
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                st.caption(f"Loaded profiles from: `{p}`")
                return data
        except Exception as e:
            st.warning(f"Could not load profiles from {p}: {e}")
    # Safe sample fallback
    return {
        "default": {
            "sender_name": "Mike Purvis",
            "sender_role": "ML Engineer",
            "sender_company": "Phoenix Labs",
            "pref_greeting": "Hi",
            "pref_signoff": "Best regards,"
        }
    }

# Call once before UI
_ensure_profile_file()


# ---------------------------
# Password gate
# ---------------------------
PASSWORD = os.getenv("APP_PASSWORD")
if not PASSWORD:
    st.error("Server misconfigured: APP_PASSWORD is not set.")
    st.stop()

if "auth_ok" not in st.session_state:
    st.session_state.auth_ok = False

if not st.session_state.auth_ok:
    with st.form("login_form", clear_on_submit=True):
        st.title("🔐 Access")
        pw = st.text_input("Enter password", type="password")
        ok = st.form_submit_button("Continue")
    if ok:
        if pw == PASSWORD:
            st.session_state.auth_ok = True
            st.rerun()
        else:
            st.error("Wrong password")
    st.stop()

# ---------------------------
# Helpers
# ---------------------------
def load_profiles_default() -> Dict[str, Any]:
    try:
        if os.path.exists(SETTINGS.USER_PROFILES_PATH):
            with open(SETTINGS.USER_PROFILES_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {"default": {}}

def init_logs():
    if "logs" not in st.session_state:
        st.session_state["logs"] = []

def log_ui_write(msg: str):
    st.session_state["logs"].append(msg)
    log_box.write("\n".join(f"• {m}" for m in st.session_state["logs"][-80:]))

def clear_logs():
    st.session_state["logs"] = []
    log_box.write("")

# ---------------------------
# UI (single prompt)
# ---------------------------
st.title("📧 Multi-Agent Email Assistant")

profiles = load_profiles_default()
default_profile = profiles.get("default", {
    "sender_name": "Mike Purvis",
    "sender_role": "ML Engineer",
    "sender_company": "Phoenix Labs",
    "pref_greeting": "Hi",
    "pref_signoff": "Best regards,"
})
default_prior = [
    {"from": "Jordan", "date": "2025-09-22", "summary": "Asked for a concise plan; prefers Friday mornings MT."}
]

with st.form("pipeline_form", clear_on_submit=False):
    user_prompt = st.text_area(
        "Describe what the email should do",
        height=140,
        value="Write a persuasive email to jane.doe@example.com asking for a 20-minute sync on Friday morning. Keep it under 150 words.",
    )

    with st.expander("Advanced options", expanded=False):
        colA, colB = st.columns([2, 1])
        with colA:
            recipient = st.text_input("Recipient (optional)", value="")
            desired_tone = st.selectbox(
                "Desired tone",
                options=["neutral","formal","friendly","assertive","empathetic","enthusiastic","apologetic","persuasive"],
                index=0,
            )
            constraints_text = st.text_area("Constraints (one per line)", value="≤150 words\nInclude a single clear CTA")
        with colB:
            include_subject = st.toggle("Include subject line", value=True)
            length = st.selectbox("Length", options=["short","medium","long"], index=1)
            bullets = st.toggle("Use bullet points", value=False)
            expected_tone_for_review = st.selectbox(
                "Expected tone for review",
                options=["neutral","formal","friendly","assertive","empathetic","enthusiastic","apologetic","persuasive"],
                index=0,
            )
        st.markdown("**Personalization (optional)**")
        colP1, colP2 = st.columns(2)
        with colP1:
            profile_json = st.text_area("Profile JSON", value=json.dumps(default_profile, indent=2), height=180)
        with colP2:
            prior_json = st.text_area("Prior Messages JSON", value=json.dumps(default_prior, indent=2), height=180)
        personalization_depth = st.selectbox("Personalization depth", options=["light","medium","deep"], index=0)

    run = st.form_submit_button("Run Pipeline")

# Status area
status = st.empty()
progress = st.progress(0)
log_box = st.empty()
result_box = st.empty()
final_editor = st.empty()

def on_status(msg: str): status.info(msg)
def on_log(msg: str): log_ui_write(msg)
def on_progress(pct: int): progress.progress(max(0, min(100, pct)))

def render_final_editor(subject: str, body: str, to_addr: Optional[str]):
    with final_editor.container():
        st.subheader("✍️ Final Email (editable)")
        subj_key, body_key = "final_subject", "final_body"
        if subj_key not in st.session_state: st.session_state[subj_key] = subject or ""
        if body_key not in st.session_state: st.session_state[body_key] = body or ""
        edited_subject = st.text_input("Subject", value=st.session_state[subj_key], key=subj_key)
        edited_body = st.text_area("Body", value=st.session_state[body_key], height=260, key=body_key)

        col1, col2, col3, col4 = st.columns([1,1,1,2])
        with col1:
            if st.button("Save edits"):
                st.session_state["last_draft_subject"] = edited_subject
                st.session_state["last_personalized_text"] = edited_body
                st.success("Edits saved.")

        with col2:
            # More reliable copy (Clipboard API + fallback to execCommand)
            st_html(
                f"""
                <div>
                  <button id="copyBtn" style="padding:8px 12px; cursor:pointer;"
                    onclick="(async () => {{
                      const text = {json.dumps(edited_body)};
                      try {{
                        // Try modern Clipboard API
                        await navigator.clipboard.writeText(text);
                      }} catch (e) {{
                        // Fallback: create a hidden textarea and execCommand('copy')
                        const ta = document.createElement('textarea');
                        ta.value = text;
                        ta.style.position = 'fixed';
                        ta.style.left = '-9999px';
                        document.body.appendChild(ta);
                        ta.focus();
                        ta.select();
                        document.execCommand('copy');
                        document.body.removeChild(ta);
                      }}
                      // Visual feedback on the button
                      const btn = document.getElementById('copyBtn');
                      const old = btn.innerText;
                      btn.innerText = 'Copied!';
                      setTimeout(() => btn.innerText = old, 1200);
                    }})()">
                    Copy Body
                  </button>
                </div>
                """,
                height=50,
            )

        with col3:
            txt_content = (f"Subject: {edited_subject}\n\n{edited_body}").encode("utf-8")
            st.download_button("Download .txt", data=txt_content, file_name="email.txt", mime="text/plain")

        with col4:
            eml_lines = []
            if to_addr: eml_lines.append(f"To: {to_addr}")
            eml_lines.append(f"Subject: {edited_subject}")
            eml_lines.append("MIME-Version: 1.0")
            eml_lines.append("Content-Type: text/plain; charset=utf-8")
            eml_lines.append("")
            eml = ("\n".join(eml_lines) + edited_body).encode("utf-8")
            st.download_button("Download .eml", data=eml, file_name="email.eml", mime="message/rfc822")

# Run
if run:
    init_logs(); clear_logs()

    # Validate JSON inputs early
    try:
        profile = json.loads(profile_json) if profile_json.strip() else {}
    except Exception as e:
        st.error(f"Invalid Profile JSON: {e}"); st.stop()
    try:
        prior = json.loads(prior_json) if prior_json.strip() else []
    except Exception as e:
        st.error(f"Invalid Prior Messages JSON: {e}"); st.stop()

    inputs: PipelineInputs = {
        "prompt": user_prompt.strip(),
        "recipient": (recipient or None),
        "desired_tone": desired_tone,
        "constraints": [c.strip() for c in constraints_text.splitlines() if c.strip()],
        "include_subject": include_subject,
        "length": length,
        "bullets": bool(bullets),
        "profile": profile,
        "prior": prior,
        "personalization_depth": personalization_depth,
        "expected_tone_for_review": expected_tone_for_review,
    }

    outputs = run_pipeline(inputs, on_status=on_status, on_log=on_log, on_progress=on_progress)

    if outputs.get("errors"):
        status.error("Pipeline finished with errors.")
        result_box.json(outputs); final_editor.empty()
    else:
        status.success("✅ Pipeline complete")
        result_box.json(outputs)
        # Editable final surface
        render_final_editor(
            subject=outputs.get("draft_subject", ""),
            body=outputs.get("final_text", ""),
            to_addr=recipient or None,
        )

        # Cache for next runs
        st.session_state["last_parsed"] = outputs.get("parsed")
        st.session_state["last_intent"] = outputs.get("intent")
        st.session_state["last_draft_subject"] = outputs.get("draft_subject", "")
        st.session_state["last_draft_body"] = outputs.get("draft_body", "")
        st.session_state["last_styled_text"] = outputs.get("styled_text", "")
        st.session_state["last_review"] = outputs.get("review")
        st.session_state["last_personalized_text"] = outputs.get("final_text", "")
