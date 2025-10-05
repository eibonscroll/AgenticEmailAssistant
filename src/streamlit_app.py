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
