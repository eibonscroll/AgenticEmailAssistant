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