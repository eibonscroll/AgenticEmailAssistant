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
st.title("Hello World")

st.divider()
st.subheader("🧩 Input Parsing Agent (demo)")

# Lazy-import so app still loads even if openai isn't installed yet
try:
    from agents.input_parsing_agent import InputParsingAgent
except Exception as e:
    st.error(f"Agent import failed: {e}")
    st.info("Did you create src/agents/input_parsing_agent.py and add 'openai' to requirements.txt?")
else:
    # Prompt box + submit button
    default_prompt = "Write a persuasive email to jane.doe@example.com asking for a meeting Friday. Keep it under 150 words."
    user_prompt = st.text_area("Enter your prompt", value=default_prompt, height=160, placeholder="What should the email assistant do?")
    if st.button("Parse Prompt"):
        with st.spinner("Parsing..."):
            try:
                agent = InputParsingAgent()  # uses model='gpt-4o-mini' by default
                result = agent.parse(user_prompt)
                st.success("Parsed successfully." if result["valid"] else "Parsed with warnings.")
                st.json(result)
            except Exception as ex:
                st.error(f"Error: {ex}")
                st.stop()

# Authenticated view only
st.title("Hello World")

st.divider()
st.subheader("🧩 Input Parsing Agent (demo)")

try:
    from agents.input_parsing_agent import InputParsingAgent
except Exception as e:
    st.error(f"Agent import failed: {e}")
    st.info("Did you create src/agents/input_parsing_agent.py and add 'openai' to requirements.txt?")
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
        # Clear previous output and show spinner while parsing
        status_box.empty()
        output_box.empty()
        with status_box.container():
            st.info("⏳ Parsing…")
        with st.spinner("Parsing…"):
            try:
                agent = InputParsingAgent()  # model defaults inside the class
                result = agent.parse(user_prompt)
                status_box.success("Parsed successfully." if result["valid"] else "Parsed with warnings.")
                output_box.json(result)
            except Exception as ex:
                status_box.error(f"Error: {ex}")