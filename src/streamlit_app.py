import os
import streamlit as st

# --- Password gate (set APP_PASSWORD in your Space: Settings → Variables and secrets) ---
PASSWORD = os.getenv("APP_PASSWORD")

if not PASSWORD:
    st.error("Server misconfigured: APP_PASSWORD is not set. Add it in Settings → Variables and secrets.")
    st.stop()

if "auth_ok" not in st.session_state:
    st.session_state.auth_ok = False

# placeholder so we can remove the login UI after success
gate = st.empty()

if not st.session_state.auth_ok:
    with gate.container():
        st.title("🔐 Access")
        pw = st.text_input("Enter password", type="password", key="pw")
        if st.button("Continue"):
            if pw == PASSWORD:
                st.session_state.auth_ok = True
                gate.empty()
                try:
                    st.rerun()  # Streamlit ≥1.28
                except Exception:
                    st.experimental_rerun()  # fallback for older versions
            else:
                st.error("Wrong password")
    st.stop()
# --- End gate ---

# =========================
# 🧩 Input Parsing + Intent Detection
# =========================
st.divider()
st.subheader("🧩 Input Parsing + Intent Detection")

try:
    from agents.input_parsing_agent import InputParsingAgent
    from agents.intent_detection_agent import IntentDetectionAgent
except Exception as e:
    st.error(f"Agent import failed: {e}")
    st.info("Did you create both files and add 'openai' to requirements.txt?")
else:
    # Reusable placeholders so repeated submits overwrite previous output
    status_box = st.empty()
    output_box = st.empty()

    default_prompt = "Write a persuasive email to jane.doe@example.com asking for a meeting Friday. Keep it under 150 words."
    with st.form("parse_form", clear_on_submit=False):
        user_prompt = st.text_area(
            "Enter your prompt",
            value=default_prompt,
            height=160,
            placeholder="What should the email assistant do?",
            key="user_prompt",
        )
        submitted = st.form_submit_button("Parse Prompt")

    if submitted:
        # Clear previous output and show spinner while running agents
        status_box.empty(); output_box.empty()
        with status_box.container():
            st.info("⏳ Running agents…")

        try:
            with st.spinner("Parsing…"):
                parser = InputParsingAgent()
                parsed = parser.parse(user_prompt)

            with st.spinner("Classifying intent…"):
                classifier = IntentDetectionAgent()
                intent_res = classifier.classify(user_prompt, context=parsed.get("fields", {}))

            # Stash for later steps (e.g., Tone Stylist)
            st.session_state["last_constraints"] = parsed.get("fields", {}).get("constraints", [])
            st.session_state["last_prompt"] = user_prompt

            result = {
                "parsed_fields": parsed,                 # includes .valid, .fields{intent,recipient,tone,constraints}
                "intent_detection": intent_res,          # label, confidence, rationale
            }

            status_box.success("Done.")
            output_box.json(result)

        except Exception as ex:
            status_box.error(f"Error: {ex}")
# =========================
# ✍️ Draft Writer Agent
# =========================
st.divider()
st.subheader("✍️ Draft Writer Agent")

try:
    from agents.draft_writer_agent import DraftWriterAgent
except Exception as e:
    st.error(f"Draft agent import failed: {e}")
    st.info("Make sure src/agents/draft_writer_agent.py exists and 'openai' is in requirements.txt.")
else:
    draft_status = st.empty()
    draft_output = st.empty()

    # Seed values from previous step if available
    parsed_fields = {}
    if "last_prompt" in st.session_state:
        seed_prompt = st.session_state["last_prompt"]
    else:
        seed_prompt = "We need to schedule a 20-minute call this Friday to align on next steps."

    # If you stored parsed fields earlier:
    # (Optional: unwrap from result dict if you kept the whole object)
    last_constraints = st.session_state.get("last_constraints", [])
    last_tone = st.session_state.get("last_tone", "neutral")  # set this if you want to track tone upstream
    last_intent_guess = None
    try:
        # If you kept the full parsed object in a session key, you could pull intent here.
        pass
    except Exception:
        pass

    colA, colB = st.columns([2, 1])

    with colA:
        purpose = st.text_area(
            "What should this draft achieve?",
            value=seed_prompt,
            height=160,
            placeholder="Describe the goal or paste notes. The agent will turn this into a structured email.",
            key="draft_purpose",
        )
        recipient = st.text_input(
            "Recipient (optional)",
            value="",
            placeholder="name or email (e.g., jordan@example.com)",
            key="draft_recipient",
        )
    with colB:
        tone_for_draft = st.selectbox(
            "Tone",
            options=["neutral", "formal", "friendly", "assertive", "empathetic", "enthusiastic", "apologetic", "persuasive"],
            index=["neutral", "formal", "friendly", "assertive", "empathetic", "enthusiastic", "apologetic", "persuasive"].index(
                last_tone if last_tone in ["neutral","formal","friendly","assertive","empathetic","enthusiastic","apologetic","persuasive"] else "neutral"
            ),
            key="draft_tone",
        )
        length = st.selectbox("Length", options=["short", "medium", "long"], index=1, key="draft_length")
        bullets = st.toggle("Use bullet points for key details", value=False, key="draft_bullets")
        include_subject = st.toggle("Include subject line", value=True, key="draft_include_subject")
        sender_name = st.text_input("Sender name (optional)", value="", key="draft_sender")

    constraints_text = st.text_area(
        "Constraints (optional, one per line)",
        value="\n".join(last_constraints) if last_constraints else "",
        height=100,
        key="draft_constraints",
    )

    with st.form("draft_form", clear_on_submit=False):
        submit_draft = st.form_submit_button("Generate Draft")

    if submit_draft:
        draft_status.empty(); draft_output.empty()
        with draft_status.container():
            st.info("✍️ Generating draft…")

        constraints = [c.strip() for c in constraints_text.splitlines() if c.strip()]
        try:
            agent = DraftWriterAgent()
            draft = agent.write(
                purpose=purpose,
                intent=last_intent_guess,           # keep None if you don't have a stored guess
                tone=tone_for_draft,
                recipient=recipient or None,
                constraints=constraints,
                bullets=bullets,
                length=length,
                include_subject=include_subject,
                sender_name=(sender_name or None),
            )
        except Exception as ex:
            draft_status.error(f"Draft generation failed: {ex}")
        else:
            if draft.get("ok"):
                draft_status.success("Draft ready.")
                # Save to session so the Tone Stylist can reuse it easily
                st.session_state["last_draft_subject"] = draft.get("subject", "")
                st.session_state["last_draft_body"] = draft.get("body", "")

                if draft.get("subject"):
                    st.markdown(f"**Subject:** {draft['subject']}")
                draft_output.markdown(f"```\n{draft['body']}\n```")

                with st.expander("Outline / Debug"):
                    st.write(draft.get("outline", []))
            else:
                draft_status.error("Draft generation failed.")
                errs = draft.get("errors") or []
                if errs:
                    st.error("\n".join(errs))

# =========================
# 🎨 Tone Stylist Agent
# =========================
st.divider()
st.subheader("🎨 Tone Stylist Agent")

try:
    from agents.tone_stylist_agent import ToneStylistAgent, STYLE_TOKENS
except Exception as e:
    st.error(f"Tone agent import failed: {e}")
    st.info("Make sure src/agents/tone_stylist_agent.py exists and 'openai' is in requirements.txt.")
else:
    # Placeholders so successive runs clear old output
    style_status = st.empty()
    style_output = st.empty()

    # Defaults: reuse last prompt/constraints if available
    base_default = st.session_state.get(
        "last_prompt",
        "Subject: Quick sync this Friday?\n\nHi Jordan,\nHope you're well. Could we grab 20 minutes on Friday to review the plan?\nThanks,\nMike",
    )
    constraints_default = st.session_state.get("last_constraints", [])

    col1, col2 = st.columns([2, 1])
    with col1:
        base_text = st.text_area(
            "Base text to style",
            value=base_default,
            height=220,
            placeholder="Paste the email content to restyle…",
            key="style_base_text",
        )
    with col2:
        tone = st.selectbox(
            "Target tone",
            options=list(STYLE_TOKENS.keys()),
            index=list(STYLE_TOKENS.keys()).index("neutral"),
            key="style_tone",
        )
        constraints_text = st.text_area(
            "Constraints (optional, one per line)",
            value="\n".join(constraints_default) if constraints_default else "",
            height=120,
            key="style_constraints",
        )

    # Use a form so repeated clicks re-trigger cleanly
    with st.form("style_form", clear_on_submit=False):
        submitted_style = st.form_submit_button("Style Tone")

    if submitted_style:
        # Clear previous output and show spinner
        style_status.empty(); style_output.empty()
        with style_status.container():
            st.info("🎛️ Styling tone…")

        # Build constraints list from textarea
        constraints = [line.strip() for line in constraints_text.splitlines() if line.strip()]

        with st.spinner("Rewriting…"):
            agent = ToneStylistAgent()
            res = agent.style(base_text=base_text, tone=tone, constraints=constraints)

        if res["ok"]:
            style_status.success(f"Done. Applied tone: {res['tone']}")
            style_output.markdown(f"```\n{res['styled_text']}\n```")
            with st.expander("Debug: tokens used"):
                st.write(res["tokens"])
        else:
            style_status.error("Tone styling failed.")
            if res.get("errors"):
                st.error("\n".join(res["errors"]))
