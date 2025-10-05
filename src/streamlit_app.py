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

# Authenticated view only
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

            result = {
                "parsed_fields": parsed,                 # includes .valid, .fields{intent,recipient,tone,constraints}
                "intent_detection": intent_res,          # label, confidence, rationale
            }

            status_box.success("Done.")
            output_box.json(result)

        except Exception as ex:
            status_box.error(f"Error: {ex}")