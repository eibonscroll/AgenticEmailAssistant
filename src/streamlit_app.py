import os
import json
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
            st.session_state["last_styled_text"] = res["styled_text"]
        else:
            style_status.error("Tone styling failed.")
            if res.get("errors"):
                st.error("\n".join(res["errors"]))

# =========================
# 🧪 Review & Validator
# =========================
st.divider()
st.subheader("🧪 Review & Validator")

try:
    from agents.review_validator_agent import ReviewValidatorAgent, _ALLOWED_TONES as _RV_TONES
except Exception as e:
    st.error(f"Review agent import failed: {e}")
    st.info("Make sure src/agents/review_validator_agent.py exists and 'openai' is in requirements.txt.")
else:
    rv_status = st.empty()
    rv_out = st.empty()

    # Prefer the latest styled text; otherwise the last draft; else a sample
    default_text = (
        st.session_state.get("last_styled_text")
        or st.session_state.get("last_draft_body")
        or "Hi Jordan,\n\nFollowing up on the plan for Friday. Could we set 20 minutes to align on next steps?\n\nThanks,\nMike"
    )

    col1, col2 = st.columns([2, 1])
    with col1:
        review_text = st.text_area(
            "Text to review",
            value=default_text,
            height=240,
            placeholder="Paste the email content to review…",
            key="rv_text",
        )
    with col2:
        expected_tone = st.selectbox(
            "Expected tone",
            options=_RV_TONES,
            index=_RV_TONES.index("neutral"),
            key="rv_expected_tone",
        )
        constraints_text = st.text_area(
            "Constraints (optional, one per line)",
            value="\n".join(st.session_state.get("last_constraints", [])) if st.session_state.get("last_constraints") else "",
            height=120,
            key="rv_constraints",
        )
        recipient = st.text_input("Recipient (optional)", value="", key="rv_recipient")

    with st.form("rv_form", clear_on_submit=False):
        run_review = st.form_submit_button("Run Review")

    if run_review:
        rv_status.empty(); rv_out.empty()
        with rv_status.container():
            st.info("🔎 Reviewing…")

        constraints = [c.strip() for c in constraints_text.splitlines() if c.strip()]
        try:
            agent = ReviewValidatorAgent()
            res = agent.review(
                text=review_text,
                expected_tone=expected_tone,
                recipient=recipient or None,
                constraints=constraints,
                context={"source": "ui"},
            )
        except Exception as ex:
            rv_status.error(f"Review failed: {ex}")
        else:
            rv_status.success("Review complete.")

            # Scores
            g, t, c = res["scores"]["grammar"], res["scores"]["tone"], res["scores"]["coherence"]
            s1, s2, s3 = st.columns(3)
            with s1:
                st.metric("Grammar", f"{g}/100")
                st.progress(g/100)
            with s2:
                st.metric("Tone Alignment", f"{t}/100")
                st.progress(t/100)
            with s3:
                st.metric("Coherence", f"{c}/100")
                st.progress(c/100)

            # Flags / issues / suggestions
            if res.get("flags"):
                st.caption("Flags")
                st.write(", ".join(res["flags"]))
            if res.get("issues"):
                st.caption("Issues")
                for i in res["issues"]:
                    st.write(f"• {i}")
            if res.get("suggestions"):
                st.caption("Suggestions")
                for s in res["suggestions"]:
                    st.write(f"• {s}")

            # Revised text
            st.subheader("Proposed Revision")
            rv_out.markdown(f"```\n{res['revised_text']}\n```")

            # Optionally let user keep this as the latest styled/draft text
            if st.button("Use this revision"):
                st.session_state["last_styled_text"] = res["revised_text"]
                st.session_state["last_draft_body"] = res["revised_text"]
                st.success("Saved revision for downstream steps.")

# =========================
# 🎯 Personalization Agent
# =========================
st.divider()
st.subheader("🎯 Personalization Agent")

try:
    from agents.personalization_agent import PersonalizationAgent
except Exception as e:
    st.error(f"Personalization agent import failed: {e}")
    st.info("Make sure src/agents/personalization_agent.py exists and 'openai' is in requirements.txt.")
else:
    p_status = st.empty()
    p_out = st.empty()

    # Prefer the latest styled/draft text
    base_default = (
        st.session_state.get("last_styled_text")
        or st.session_state.get("last_draft_body")
        or "Hi {{recipient_first_name}},\n\nFollowing up on our last conversation about the plan for Friday..."
    )

    # Provide editable JSONs (persist last edits in session)
    if "profile_json" not in st.session_state:
        st.session_state["profile_json"] = json.dumps({
            "recipient_first_name": "Jordan",
            "recipient_role": "PM",
            "recipient_company": "Acme",
            "relationship": "Met at Denver meetup in Sept.",
            "last_interaction": "Spoke on 2025-09-22 about pilot scope",
            "pref_greeting": "Hi",
            "pref_signoff": "Best regards,",
            "sender_name": "Mike Purvis",
            "sender_role": "ML Engineer",
            "sender_company": "Phoenix Labs"
        }, indent=2)

    if "prior_json" not in st.session_state:
        st.session_state["prior_json"] = json.dumps([
            {
                "from": "Jordan",
                "date": "2025-09-22",
                "summary": "Asked for a concise plan and timeline; prefers Friday mornings MT.",
            }
        ], indent=2)

    colL, colR = st.columns([2, 1])
    with colL:
        base_text = st.text_area(
            "Base text to personalize",
            value=base_default,
            height=240,
            placeholder="Paste the email content to personalize…",
            key="pers_base_text",
        )
    with colR:
        depth = st.selectbox("Personalization depth", options=["light", "medium", "deep"], index=0, key="pers_depth")
        constraints_text = st.text_area(
            "Constraints (optional, one per line)",
            value="\n".join(st.session_state.get("last_constraints", [])) if st.session_state.get("last_constraints") else "",
            height=100,
            key="pers_constraints",
        )
        st.caption("Profile JSON")
        st.session_state["profile_json"] = st.text_area(
            label=" ",
            value=st.session_state["profile_json"],
            height=180,
            key="pers_profile_json_area",
            label_visibility="collapsed",
        )
        st.caption("Prior Messages JSON")
        st.session_state["prior_json"] = st.text_area(
            label="  ",
            value=st.session_state["prior_json"],
            height=140,
            key="pers_prior_json_area",
            label_visibility="collapsed",
        )

    with st.form("personalize_form", clear_on_submit=False):
        submit_pers = st.form_submit_button("Personalize")

    if submit_pers:
        p_status.empty(); p_out.empty()
        with p_status.container():
            st.info("🎯 Personalizing…")

        # Parse JSON inputs
        try:
            profile = json.loads(st.session_state["profile_json"]) if st.session_state["profile_json"].strip() else {}
            prior_msgs = json.loads(st.session_state["prior_json"]) if st.session_state["prior_json"].strip() else []
        except Exception as e:
            p_status.error(f"Invalid JSON: {e}")
        else:
            constraints = [c.strip() for c in constraints_text.splitlines() if c.strip()]
            try:
                agent = PersonalizationAgent()
                res = agent.personalize(
                    base_text=base_text,
                    profile=profile,
                    prior_messages=prior_msgs,
                    depth=depth,
                    constraints=constraints,
                )
            except Exception as ex:
                p_status.error(f"Personalization failed: {ex}")
            else:
                if res.get("ok"):
                    p_status.success("Personalization complete.")
                    st.session_state["last_personalized_text"] = res.get("personalized_text", base_text)
                    p_out.markdown(f"```\n{st.session_state['last_personalized_text']}\n```")

                    with st.expander("Details"):
                        used = res.get("used_profile_fields") or []
                        refs = res.get("referenced_messages") or []
                        warns = res.get("warnings") or []
                        if used:
                            st.write("**Used profile fields:** " + ", ".join(used))
                        if refs:
                            st.write("**Referenced messages:**")
                            for r in refs:
                                st.write(f"• {r}")
                        if warns:
                            st.write("**Warnings:**")
                            for w in warns:
                                st.write(f"• {w}")
                else:
                    p_status.error("Personalization returned no result.")

# =========================
# 🧭 Routing & Memory Agent
# =========================
st.divider()
st.subheader("🧭 Routing & Memory Agent")

try:
    from agents.routing_memory_agent import RoutingMemoryAgent, MemoryStore
except Exception as e:
    st.error(f"Routing/Memory agent import failed: {e}")
    st.info("Make sure src/agents/routing_memory_agent.py exists.")
else:
    route_status = st.empty()
    route_out = st.empty()

    # Choose what text/stage we're routing
    latest_text = (
        st.session_state.get("last_personalized_text")
        or st.session_state.get("last_styled_text")
        or st.session_state.get("last_draft_body")
        or ""
    )
    # Infer stage from what we have
    if "last_personalized_text" in st.session_state:
        inferred_stage = "personalized"
    elif "last_styled_text" in st.session_state:
        inferred_stage = "styled"
    elif "last_draft_body" in st.session_state:
        inferred_stage = "draft"
    else:
        inferred_stage = "draft"

    with st.form("route_form", clear_on_submit=False):
        stage = st.selectbox("Current stage", options=["draft", "styled", "personalized"], index=["draft","styled","personalized"].index(inferred_stage))
        recipient = st.text_input("Recipient key (email/name)", value="", placeholder="e.g., jordan@example.com")
        subject = st.text_input("Subject (optional)", value=st.session_state.get("last_draft_subject", ""))

        # Optional profile updates (merged into memory)
        st.caption("Profile updates (JSON, optional)")
        profile_updates_str = st.text_area(
            label=" ",
            height=120,
            value=json.dumps({
                "recipient_first_name": "Jordan",
                "pref_greeting": "Hi",
                "time_zone": "America/Denver"
            }, indent=2),
            label_visibility="collapsed",
            key="route_profile_updates",
        )

        # Context wiring (best-effort from session state)
        parsed_ctx = st.session_state.get("last_parsed") if "last_parsed" in st.session_state else None
        intent_ctx = st.session_state.get("last_intent") if "last_intent" in st.session_state else None
        review_ctx = st.session_state.get("last_review") if "last_review" in st.session_state else None

        submit_route = st.form_submit_button("Log & Recommend Next Step")

    if submit_route:
        route_status.empty(); route_out.empty()
        with route_status.container():
            st.info("🗂️ Logging & routing…")

        # Parse profile updates JSON
        try:
            profile_updates = json.loads(profile_updates_str) if profile_updates_str.strip() else {}
        except Exception as e:
            route_status.error(f"Invalid profile JSON: {e}")
        else:
            try:
                agent = RoutingMemoryAgent()
                decision = agent.log_and_route(
                    text=latest_text,
                    subject=subject or "",
                    stage=stage,
                    recipient=recipient or None,
                    parsed_fields=parsed_ctx,
                    intent_detection=intent_ctx,
                    review_result=review_ctx,
                    profile_updates=profile_updates,
                )
            except Exception as ex:
                route_status.error(f"Routing failed: {ex}")
            else:
                route_status.success(f"Next route: {decision['route']}")
                st.caption(decision.get("reason", ""))

                with st.expander("Decision details"):
                    st.json({
                        "next_steps": decision.get("next_steps"),
                        "quality": decision.get("quality"),
                        "profile_updated": decision.get("profile_updated"),
                    })

                with st.expander("Recent draft logs"):
                    st.json(decision.get("recent_logs", []))

                if decision.get("profile"):
                    with st.expander("Merged Profile"):
                        st.json(decision["profile"])

