# streamlit_app.py
import os
import json
from typing import Any, Dict, List, Optional, TypedDict

import streamlit as st
from streamlit.components.v1 import html as st_html  # for copy-to-clipboard button

# Optional: LangGraph scaffolding (we still run step-by-step for live status)
try:
    from langgraph.graph import StateGraph, END
    LANGGRAPH = True
except Exception:
    LANGGRAPH = False

# ---------------------------
# Password gate
# ---------------------------
PASSWORD = os.getenv("APP_PASSWORD")
if not PASSWORD:
    st.error("Server misconfigured: APP_PASSWORD is not set. Add it in Settings → Variables and secrets.")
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
# Imports for agents
# ---------------------------
try:
    from agents.input_parsing_agent import InputParsingAgent
    from agents.intent_detection_agent import IntentDetectionAgent
    from agents.draft_writer_agent import DraftWriterAgent
    from agents.tone_stylist_agent import ToneStylistAgent
    from agents.review_validator_agent import ReviewValidatorAgent
    from agents.personalization_agent import PersonalizationAgent
    from agents.routing_memory_agent import RoutingMemoryAgent
except Exception as e:
    st.error(f"Agent import failed: {e}")
    st.stop()


# ---------------------------
# Unified pipeline state
# ---------------------------
class FlowState(TypedDict, total=False):
    prompt: str
    recipient: Optional[str]
    desired_tone: str
    constraints: List[str]
    include_subject: bool
    length: str
    bullets: bool
    profile: Dict[str, Any]
    prior: List[Dict[str, Any]]
    personalization_depth: str
    expected_tone_for_review: str

    # results
    parsed: Dict[str, Any]
    intent: Dict[str, Any]
    draft_subject: str
    draft_body: str
    styled_text: str
    review: Dict[str, Any]
    personalized_text: str
    routing: Dict[str, Any]
    errors: List[str]


# ---------------------------
# Small helpers for UI logging
# ---------------------------
def init_logs():
    if "logs" not in st.session_state:
        st.session_state["logs"] = []

def log(msg: str):
    st.session_state["logs"].append(msg)
    log_box.write("\n".join(f"• {m}" for m in st.session_state["logs"][-50:]))

def clear_logs():
    st.session_state["logs"] = []
    log_box.write("")


# ---------------------------
# Minimal LangGraph (optional)
# ---------------------------
def build_graph():
    if not LANGGRAPH:
        return None  # we still run sequentially
    def _passthrough(state: Dict[str, Any]):  # placeholder so graph compiles
        return state
    g = StateGraph(FlowState)  # type: ignore
    # We name nodes for documentation; execution is done manually below for live status.
    g.add_node("parse_and_detect", _passthrough)
    g.add_node("draft", _passthrough)
    g.add_node("style", _passthrough)
    g.add_node("review", _passthrough)
    g.add_node("personalize", _passthrough)
    g.add_node("route", _passthrough)

    g.set_entry_point("parse_and_detect")
    g.add_edge("parse_and_detect", "draft")
    g.add_edge("draft", "style")
    g.add_edge("style", "review")
    g.add_edge("review", "personalize")
    g.add_edge("personalize", "route")
    g.add_edge("route", END)
    return g.compile()


# ---------------------------
# UI: One prompt + (optional) advanced settings
# ---------------------------
st.title("📧 Multi-Agent Email Assistant (One-Click Pipeline)")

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
                "Desired tone (draft/style target)",
                options=["neutral", "formal", "friendly", "assertive", "empathetic", "enthusiastic", "apologetic", "persuasive"],
                index=0,
            )
            constraints_text = st.text_area("Constraints (one per line)", value="≤150 words\nInclude a single clear CTA")
        with colB:
            include_subject = st.toggle("Include subject line", value=True)
            length = st.selectbox("Length", options=["short", "medium", "long"], index=1)
            bullets = st.toggle("Use bullet points for key details", value=False)
            expected_tone_for_review = st.selectbox(
                "Expected tone for review",
                options=["neutral", "formal", "friendly", "assertive", "empathetic", "enthusiastic", "apologetic", "persuasive"],
                index=0,
            )

        st.markdown("**Personalization (optional)**")
        colP1, colP2 = st.columns(2)
        default_profile = {
            "recipient_first_name": "Jordan",
            "recipient_role": "PM",
            "recipient_company": "Acme",
            "relationship": "Met at Denver meetup in Sept.",
            "pref_greeting": "Hi",
            "pref_signoff": "Best regards,",
            "sender_name": "Mike Purvis",
            "sender_role": "ML Engineer",
            "sender_company": "Phoenix Labs",
        }
        default_prior = [
            {"from": "Jordan", "date": "2025-09-22", "summary": "Asked for a concise plan and timeline; prefers Friday mornings MT."}
        ]
        with colP1:
            profile_json = st.text_area("Profile JSON", value=json.dumps(default_profile, indent=2), height=180)
        with colP2:
            prior_json = st.text_area("Prior Messages JSON", value=json.dumps(default_prior, indent=2), height=180)
        personalization_depth = st.selectbox("Personalization depth", options=["light", "medium", "deep"], index=0)

    run = st.form_submit_button("Run Pipeline")

# Status + results area
status = st.empty()
progress = st.progress(0)
log_box = st.empty()
result_box = st.empty()
final_editor = st.empty()  # <-- editable final email UI will render here

# ---------------------------
# Pipeline implementation
# ---------------------------
def run_pipeline():
    clear_logs()
    progress.progress(0)

    # Build initial state
    try:
        profile = json.loads(profile_json) if profile_json.strip() else {}
    except Exception as e:
        st.error(f"Invalid Profile JSON: {e}")
        return
    try:
        prior = json.loads(prior_json) if prior_json.strip() else []
    except Exception as e:
        st.error(f"Invalid Prior Messages JSON: {e}")
        return

    state: FlowState = {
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
        "errors": [],
    }

    # (Optional) compile graph just for documentation
    build_graph()

    # ---- Step 1: Parse + Detect Intent
    status.info("🔎 Parsing prompt and detecting intent…")
    log("Parsing prompt…")
    parser = InputParsingAgent()
    parsed = parser.parse(state["prompt"])
    state["parsed"] = parsed
    if not parsed.get("valid"):
        state["errors"].extend(parsed.get("errors", []))
        status.error("Parsing failed. Please add more detail to the prompt.")
        log("Parsing failed; stopping.")
        progress.progress(100)
        result_box.json({"parsed": parsed, "errors": state["errors"]})
        final_editor.empty()
        return
    log("Classifying intent…")
    classifier = IntentDetectionAgent()
    intent = classifier.classify(state["prompt"], context=parsed.get("fields", {}))
    state["intent"] = intent
    progress.progress(15)

    # ---- Step 2: Draft
    status.info("✍️ Generating initial draft…")
    log("Writing draft…")
    writer = DraftWriterAgent()
    draft = writer.write(
        purpose=state["prompt"],
        intent=intent.get("label"),
        tone=state["desired_tone"],
        recipient=state["recipient"],
        constraints=state["constraints"],
        bullets=state["bullets"],
        length=state["length"],
        include_subject=state["include_subject"],
        sender_name=(state["profile"].get("sender_name") if isinstance(state["profile"], dict) else None),
    )
    if not draft.get("ok"):
        state["errors"].extend(draft.get("errors", []))
        status.error("Draft generation failed.")
        log("Draft generation failed; stopping.")
        progress.progress(100)
        result_box.json({"parsed": parsed, "intent": intent, "draft": draft, "errors": state["errors"]})
        final_editor.empty()
        return
    state["draft_subject"] = draft.get("subject", "")
    state["draft_body"] = draft.get("body", "")
    log("Draft ready.")
    progress.progress(40)

    # ---- Step 3: Tone Style
    status.info("🎨 Styling tone…")
    log(f"Styling to '{state['desired_tone']}'…")
    stylist = ToneStylistAgent()
    styled = stylist.style(
        base_text=state["draft_body"],
        tone=state["desired_tone"],
        constraints=state["constraints"],
    )
    if styled.get("ok"):
        state["styled_text"] = styled["styled_text"]
        log("Tone styling complete.")
    else:
        # fallback to raw draft body
        state["styled_text"] = state["draft_body"]
        log("Tone styling failed; using draft as-is.")
    progress.progress(60)

    # ---- Step 4: Review
    status.info("🧪 Reviewing grammar, tone, coherence…")
    log("Running review…")
    reviewer = ReviewValidatorAgent()
    review = reviewer.review(
        text=state["styled_text"],
        expected_tone=state["expected_tone_for_review"],
        recipient=state["recipient"],
        constraints=state["constraints"],
        context={"intent": intent.get("label")},
    )
    state["review"] = review
    log(f"Scores → Grammar: {review['scores']['grammar']}, Tone: {review['scores']['tone']}, Coherence: {review['scores']['coherence']}")
    # Prefer the revised text, otherwise keep styled
    revised = review.get("revised_text") or state["styled_text"]
    progress.progress(80)

    # ---- Step 5: Personalize (optional, still one-click)
    status.info("🎯 Personalizing (if profile/prior provided)…")
    log("Personalizing draft…")
    personalizer = PersonalizationAgent()
    pers = personalizer.personalize(
        base_text=revised,
        profile=state["profile"],
        prior_messages=state["prior"],
        depth=state["personalization_depth"],
        constraints=state["constraints"],
    )
    state["personalized_text"] = pers.get("personalized_text", revised)
    progress.progress(90)

    # ---- Step 6: Route & Memory
    status.info("🧭 Logging & computing next recommended step…")
    log("Routing & memory update…")
    router = RoutingMemoryAgent()
    decision = router.log_and_route(
        text=state["personalized_text"],
        subject=state.get("draft_subject", ""),
        stage="personalized",
        recipient=state["recipient"],
        parsed_fields=state["parsed"],
        intent_detection=state["intent"],
        review_result=state["review"],
        profile_updates=state["profile"] if isinstance(state["profile"], dict) else None,
    )
    state["routing"] = decision
    log(f"Next route → {decision['route']}: {decision.get('reason','')}")
    progress.progress(100)

    # ---- Final Results JSON
    status.success("✅ Pipeline complete")
    output = {
        "parsed": parsed,
        "intent": intent,
        "draft_subject": state["draft_subject"],
        "draft_body": state["draft_body"],
        "final_text": state["personalized_text"],
        "review": review,
        "routing": decision,
    }
    result_box.json(output)

    # ---- Final Editable Email + Copy/Export
    with final_editor.container():
        st.subheader("✍️ Final Email (editable)")

        # Pre-fill with final values
        subj_key = "final_subject"
        body_key = "final_body"

        # Initialize once so user edits persist across reruns
        if subj_key not in st.session_state:
            st.session_state[subj_key] = state.get("draft_subject", "") or ""
        if body_key not in st.session_state:
            st.session_state[body_key] = state.get("personalized_text", "") or state.get("styled_text", "")

        edited_subject = st.text_input("Subject", value=st.session_state[subj_key], key=subj_key)
        edited_body = st.text_area("Body", value=st.session_state[body_key], height=260, key=body_key)

        col1, col2, col3, col4 = st.columns([1,1,1,2])
        with col1:
            if st.button("Save edits"):
                # Persist edits back to session for downstream steps or subsequent downloads
                st.session_state["last_draft_subject"] = edited_subject
                st.session_state["last_personalized_text"] = edited_body
                st.success("Edits saved.")

        # Copy to clipboard (browser-side)
        with col2:
            st_html(
                f"""
                <button onclick="navigator.clipboard.writeText({json.dumps(edited_body)})"
                        style="padding:8px 12px; cursor:pointer;">
                    Copy Body
                </button>
                """,
                height=40,
            )

        # Download as .txt
        with col3:
            txt_content = (f"Subject: {edited_subject}\n\n{edited_body}").encode("utf-8")
            st.download_button(
                "Download .txt",
                data=txt_content,
                file_name="email.txt",
                mime="text/plain",
            )

        # Download as .eml (simple RFC822)
        with col4:
            eml_lines = []
            if state.get("recipient"):
                eml_lines.append(f"To: {state['recipient']}")
            eml_lines.append(f"Subject: {edited_subject}")
            eml_lines.append("MIME-Version: 1.0")
            eml_lines.append("Content-Type: text/plain; charset=utf-8")
            eml_lines.append("")  # header/body separator
            eml = ("\n".join(eml_lines) + edited_body).encode("utf-8")
            st.download_button(
                "Download .eml",
                data=eml,
                file_name="email.eml",
                mime="message/rfc822",
            )

    # Save for future runs
    st.session_state["last_parsed"] = parsed
    st.session_state["last_intent"] = intent
    st.session_state["last_draft_subject"] = edited_subject if 'edited_subject' in locals() else state["draft_subject"]
    st.session_state["last_draft_body"] = state["draft_body"]
    st.session_state["last_styled_text"] = state.get("styled_text", "")
    st.session_state["last_review"] = review
    st.session_state["last_personalized_text"] = edited_body if 'edited_body' in locals() else state["personalized_text"]


# Run if requested
if run:
    init_logs()
    log_box = st.empty()  # create now so log() can write
    run_pipeline()
