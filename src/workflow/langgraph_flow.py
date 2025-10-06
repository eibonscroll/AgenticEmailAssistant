# src/workflow/langgraph_flow.py
from __future__ import annotations
from typing import Any, Dict, List, Optional, Callable, TypedDict

import json
import os
import re
from pathlib import Path

from config.settings import SETTINGS
from integrations.openai_client import get_client

# Agents
from agents.input_parsing_agent import InputParsingAgent
from agents.intent_detection_agent import IntentDetectionAgent
from agents.draft_writer_agent import DraftWriterAgent
from agents.tone_stylist_agent import ToneStylistAgent
from agents.review_validator_agent import ReviewValidatorAgent
from agents.personalization_agent import PersonalizationAgent
from agents.routing_memory_agent import RoutingMemoryAgent


class PipelineInputs(TypedDict, total=False):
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


class PipelineOutputs(TypedDict, total=False):
    parsed: Dict[str, Any]
    intent: Dict[str, Any]
    draft_subject: str
    draft_body: str
    styled_text: str
    review: Dict[str, Any]
    final_text: str
    routing: Dict[str, Any]
    errors: List[str]


# -----------------------------
# Deterministic name resolution
# -----------------------------
def _name_from_email(addr: str) -> Dict[str, str]:
    # jane.doe@example.com -> {"first":"Jane","last":"Doe","display":"Jane Doe"}
    local = addr.split("@", 1)[0]
    parts = re.split(r"[._\-+]+", local)
    parts = [p for p in parts if p]
    if not parts:
        return {"first": addr, "last": "", "display": addr}
    first = parts[0].title()
    last = parts[1].title() if len(parts) > 1 else ""
    display = f"{first} {last}".strip()
    return {"first": first, "last": last, "display": display}


def _resolve_recipient(inputs: Dict[str, Any], parsed: Dict[str, Any]) -> Dict[str, str]:
    # priority: parsed.fields.recipient -> inputs["recipient"]
    r = (parsed or {}).get("fields", {}).get("recipient") or inputs.get("recipient")
    if not r:
        return {"email": "", "first": "", "last": "", "display": ""}
    if "@" in r and not any(c.isspace() for c in r):
        nm = _name_from_email(r)
        return {"email": r, **nm}
    # free-text name (e.g., "Jake Madden")
    words = [w for w in re.split(r"\s+", r) if w]
    first = words[0].title() if words else r
    last = words[1].title() if len(words) > 1 else ""
    return {"email": "", "first": first, "last": last, "display": f"{first} {last}".strip()}


def _resolve_sender(profile: Dict[str, Any]) -> str:
    return (profile or {}).get("sender_name") or SETTINGS.DEFAULT_SENDER_NAME


# ------------------------------------------
# Anti-template / placeholder text sanitizer
# ------------------------------------------
_PLACEHOLDER_RE = re.compile(r"\[\s*(?:your\s+name|name)\s*\]", re.I)

def _fix_placeholders(text: str, sender: str) -> str:
    if not text:
        return text
    t = _PLACEHOLDER_RE.sub(sender, text)
    # remove a few common boilerplate openings
    for phrase in SETTINGS.BANNED_TEMPLATE_PHRASES:
        t = re.sub(rf"^{re.escape(phrase)}[:,]?\s*", "", t, flags=re.I)
    # collapse triple-newlines introduced by removals
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t


# -----------------
# Runtime file prep
# -----------------
def _ensure_dirs() -> Path:
    """
    Ensure a writable base dir exists and seed profile/tone files if missing.
    Returns the effective base Path being used.
    """
    base = Path(getattr(SETTINGS, "PERSIST_DIR", str(Path.home() / ".appdata")))
    try:
        base.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        # Fall back to a guaranteed-writable ephemeral dir
        base = Path("/tmp/appdata")
        base.mkdir(parents=True, exist_ok=True)

    # Paths we use at runtime
    profiles_path = base / "user_profiles.json"
    tones_path    = base / "tone_tokens.json"

    # Seed tone tokens if missing
    if not tones_path.exists():
        default_tones = Path(getattr(SETTINGS, "DEFAULT_TONE_TOKENS_PATH",
                                     str(Path(__file__).resolve().parents[2] / "data" / "tonesamples" / "tokens.json")))
        if default_tones.exists():
            tones_path.write_text(default_tones.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            tones_path.write_text("{}", encoding="utf-8")

    # Seed profiles if missing
    if not profiles_path.exists():
        default_profiles = Path(getattr(SETTINGS, "DEFAULT_PROFILES_PATH",
                                        str(Path(__file__).resolve().parents[2] / "memory" / "user_profiles.json")))
        if default_profiles.exists():
            profiles_path.write_text(default_profiles.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            profiles_path.write_text(json.dumps({"default": {}}, indent=2), encoding="utf-8")

    return base

# -----------------
# --- Retry helpers
# -----------------
def _collect_feedback(obj: Dict[str, Any]) -> List[str]:
    """Gather textual feedback from a result dict (errors/issues/flags/warnings)."""
    msgs: List[str] = []
    for k in ("errors", "issues", "flags", "warnings"):
        v = obj.get(k)
        if isinstance(v, list):
            msgs.extend([str(x) for x in v if x])
    return msgs

def _augment_with_feedback(text: str, feedback: List[str], constraints: List[str]) -> str:
    """Append a short, explicit editor note that models tend to follow."""
    if not feedback and not constraints:
        return text
    fb = "; ".join(feedback) if feedback else ""
    cs = "; ".join(constraints) if constraints else ""
    note_bits = [b for b in (fb, cs) if b]
    note = " | ".join(note_bits)
    return f"{text}\n\n[EDITOR FEEDBACK] Please revise to address: {note}"

# -------------
# Main pipeline
# -------------
def run_pipeline(
    inp: PipelineInputs,
    on_status: Callable[[str], None] = lambda _: None,
    on_log: Callable[[str], None] = lambda _: None,
    on_progress: Callable[[int], None] = lambda _p: None,
) -> PipelineOutputs:
    """
    Orchestrates the multi-agent flow with single-step autorepair:
    - If Review flags issues, re-style with feedback once; if still failing, re-draft with feedback once.
    - If Draft fails, re-draft once with feedback (if any).
    """
    _ensure_dirs()
    errors: List[str] = []
    client = get_client()

    # ---- Step 1: Parse + Detect
    on_status("🔎 Parsing prompt and detecting intent…"); on_log("Parsing prompt…")
    parser = InputParsingAgent(model=SETTINGS.PARSER_MODEL); parser.client = client
    parsed = parser.parse(inp["prompt"])
    if not parsed.get("valid"):
        return {"parsed": parsed, "errors": parsed.get("errors", ["Parsing invalid."])}

    on_log("Classifying intent…")
    classifier = IntentDetectionAgent(model=SETTINGS.INTENT_MODEL); classifier.client = client
    intent = classifier.classify(inp["prompt"], context=parsed.get("fields", {}))
    on_progress(15)

    # ---- Resolve names/signoff once and reuse everywhere
    recipient_res = _resolve_recipient(inp, parsed)
    sender_name = _resolve_sender(inp.get("profile", {}))
    signoff = (inp.get("profile", {}) or {}).get("pref_signoff") or SETTINGS.DEFAULT_SIGNOFF
    on_log(f"Recipient resolved: {recipient_res.get('display') or recipient_res.get('email') or 'unknown'}")
    on_log(f"Sender resolved: {sender_name}")

    # ---- Step 2: Draft (with one retry if it fails)
    on_status("✍️ Generating initial draft…"); on_log("Writing draft…")
    writer = DraftWriterAgent(model=SETTINGS.DRAFT_MODEL); writer.client = client

    def _call_writer(prompt_text: str) -> Dict[str, Any]:
        return writer.write(
            purpose=prompt_text,
            intent=intent.get("label"),
            tone=inp["desired_tone"],
            recipient=recipient_res.get("email") or recipient_res.get("display") or None,
            constraints=inp.get("constraints", []),
            bullets=bool(inp.get("bullets", False)),
            length=inp.get("length", "medium"),
            include_subject=bool(inp.get("include_subject", True)),
            sender_name=sender_name,
            signoff=signoff,
        )

    draft = _call_writer(inp["prompt"])
    if not draft.get("ok"):
        fb = _collect_feedback(draft)
        on_log(f"Draft failed, retrying with feedback: {fb or 'no detail'}")
        draft = _call_writer(_augment_with_feedback(inp["prompt"], fb, inp.get("constraints", [])))
        if not draft.get("ok"):
            return {"parsed": parsed, "intent": intent, "errors": draft.get("errors", ["Draft failed."])}

    draft_subject = draft.get("subject", "")
    draft_body = _fix_placeholders(draft.get("body", ""), sender_name)
    on_log("Draft ready."); on_progress(40)

    # ---- Step 3: Tone Style
    on_status("🎨 Styling tone…"); on_log(f"Styling to '{inp['desired_tone']}'…")
    stylist = ToneStylistAgent(model=SETTINGS.STYLE_MODEL); stylist.client = client
    styled = stylist.style(base_text=draft_body, tone=inp["desired_tone"], constraints=inp.get("constraints", []))
    styled_text = _fix_placeholders(styled["styled_text"] if styled.get("ok") else draft_body, sender_name)
    on_progress(60)

    # ---- Step 4: Review (with autorepair loop)
    on_status("🧪 Reviewing grammar, tone, coherence…"); on_log("Running review…")
    reviewer = ReviewValidatorAgent(model=SETTINGS.REVIEW_MODEL); reviewer.client = client

    def _call_review(text: str) -> Dict[str, Any]:
        return reviewer.review(
            text=text,
            expected_tone=inp.get("expected_tone_for_review", "neutral"),
            recipient=recipient_res.get("display") or recipient_res.get("email") or None,
            constraints=inp.get("constraints", []),
            context={"intent": intent.get("label"), "sender_name": sender_name},
        )

    review = _call_review(styled_text)
    revised = _fix_placeholders(review.get("revised_text") or styled_text, sender_name)

    # --- NEW RETRY LOGIC: if review found issues, re-run the PREVIOUS step with feedback once
    feedback = _collect_feedback(review)
    if feedback:
        on_status("🔁 Issues detected — restyling with validator feedback…")
        on_log("Validator feedback: " + "; ".join(feedback))
        styled_fb = stylist.style(
            base_text=_augment_with_feedback(styled_text, feedback, inp.get("constraints", [])),
            tone=inp["desired_tone"],
            constraints=inp.get("constraints", []),
        )
        styled_text2 = _fix_placeholders(styled_fb["styled_text"] if styled_fb.get("ok") else styled_text, sender_name)
        review2 = _call_review(styled_text2)
        revised2 = _fix_placeholders(review2.get("revised_text") or styled_text2, sender_name)

        # If still has issues, escalate one level back (re-draft) with feedback
        feedback2 = _collect_feedback(review2)
        if feedback2:
            on_status("🔁 Still issues — regenerating draft with feedback…")
            on_log("Escalating to re-draft with: " + "; ".join(feedback2))
            draft_fb = _call_writer(_augment_with_feedback(inp["prompt"], feedback2, inp.get("constraints", [])))
            if draft_fb.get("ok"):
                draft_subject = draft_fb.get("subject", "") or draft_subject
                draft_body_fb = _fix_placeholders(draft_fb.get("body", ""), sender_name)
                styled_fb2 = stylist.style(
                    base_text=_augment_with_feedback(draft_body_fb, feedback2, inp.get("constraints", [])),
                    tone=inp["desired_tone"],
                    constraints=inp.get("constraints", []),
                )
                styled_text = _fix_placeholders(styled_fb2["styled_text"] if styled_fb2.get("ok") else draft_body_fb, sender_name)
                review = _call_review(styled_text)
                revised = _fix_placeholders(review.get("revised_text") or styled_text, sender_name)
            else:
                # If re-draft also failed, keep the best revised so far
                review = review2
                revised = revised2
        else:
            # Restyle fixed it
            review = review2
            revised = revised2

    on_progress(80)

    # ---- Step 5: Personalize
    on_status("🎯 Personalizing (if profile/prior provided)…"); on_log("Personalizing draft…")
    personalizer = PersonalizationAgent(model=SETTINGS.PERS_MODEL); personalizer.client = client
    pers = personalizer.personalize(
        base_text=revised,
        profile=inp.get("profile", {}),
        prior_messages=inp.get("prior", []),
        depth=inp.get("personalization_depth", "light"),
        constraints=inp.get("constraints", []),
    )
    final_text = _fix_placeholders(pers.get("personalized_text", revised), sender_name)
    on_progress(90)

    # ---- Step 6: Route & Memory
    on_status("🧭 Logging & computing next recommended step…"); on_log("Routing & memory update…")
    router = RoutingMemoryAgent()
    decision = router.log_and_route(
        text=final_text,
        subject=draft_subject,
        stage="personalized",
        recipient=recipient_res.get("display") or recipient_res.get("email") or None,
        parsed_fields=parsed,
        intent_detection=intent,
        review_result=review,
        profile_updates=inp.get("profile"),
    )
    on_progress(100)

    return {
        "parsed": parsed,
        "intent": intent,
        "draft_subject": draft_subject,
        "draft_body": draft_body,
        "styled_text": styled_text,
        "review": review,
        "final_text": final_text,
        "routing": decision,
        "errors": errors,
    }
