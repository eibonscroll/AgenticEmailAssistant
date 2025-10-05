import os
import streamlit as st

# --- Password gate (set APP_PASSWORD in your Space: Settings → Variables and secrets) ---
PASSWORD = os.getenv("APP_PASSWORD")

if not PASSWORD:
    st.error("Server misconfigured: APP_PASSWORD is not set. Add it in Settings → Variables and secrets.")
    st.stop()

if "auth_ok" not in st.session_state:
    st.session_state.auth_ok = False

if not st.session_state.auth_ok:
    st.title("🔐 Access")
    pw = st.text_input("Enter password", type="password")
    if st.button("Continue"):
        st.session_state.auth_ok = (pw == PASSWORD)
        if not st.session_state.auth_ok:
            st.error("Wrong password")
    st.stop()
# --- End gate ---

st.title("Hello World")
