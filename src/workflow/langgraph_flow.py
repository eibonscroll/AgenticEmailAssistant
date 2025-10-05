# workflow/langgraph_flow.py
from __future__ import annotations
from typing import Any, Dict, List, Optional, Callable, TypedDict

import json
import os

from config.settings import SETTINGS
from integrations.openai_client import get_client

# Reuse your existing agents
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

def _ensure_dirs() -> None:
    """Make sure runtime-writable files/dirs exist; seed from repo defaults if available."""
    # Ensure parent dirs
    Path(SETTINGS.USER_PROFILES_PATH).parent.mkdir(parents=True, exist_ok=True)
    Path(SETTINGS.TONE_TOKENS_PATH).parent.mkdir(parents=True, exist_ok=True)

    # Seed tone tokens if missing
    tone_file = Path(SETTINGS.TONE_TOKENS_PATH)
    if not tone_file.exists():
        default_tone_file = Path(SETTINGS.DEFAULT_TONE_TOKENS_PATH)
        if default_tone_file.exists():
            tone_file.write_text(default_tone_file.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            # Minimal empty structure so downstream code doesn’t crash
            tone_file.write_text("{}", encoding="utf-8")

def run_pipeline(
    inp: PipelineInputs,
    on_status: Callable[[str], None] = lambda _: None,
    on_log: Callable[[str], None] = lambda _: None,
    on_progress: Callable[[int], None] = lambda _p: None,
) -> PipelineOutputs:
    """
    Orchestrates the multi-agent flow; UI calls this with callbacks.
    """
    _ensure_dirs()
    errors: List[str] = []
    client = get_client()

    # ---- Step 1: Parse + Detect
    on_status("🔎 Parsing prompt and detecting intent…"); on_log("Parsing prompt…")
    parser = InputParsingAgent(model=SETTINGS.PARSER_MODEL) ; parser.client = client
    parsed = parser.parse(inp["prompt"])
    if not parsed.get("valid"):
        return {"parsed": parsed, "errors": parsed.get("errors", ["Parsing invalid."])}

    on_log("Classifying intent…")
    classifier = IntentDetectionAgent(model=SETTINGS.INTENT_MODEL) ; classifier.client = client
    intent = classifier.classify(inp["prompt"], context=parsed.get("fields", {}))
    on_progress(15)

    # ---- Step 2: Draft
    on_status("✍️ Generating initial draft…"); on_log("Writing draft…")
    writer = DraftWriterAgent(model=SETTINGS.DRAFT_MODEL) ; writer.client = client
    draft = writer.write(
        purpose=inp["prompt"],
        intent=intent.get("label"),
        tone=inp["desired_tone"],
        recipient=inp.get("recipient"),
        constraints=inp.get("constraints", []),
        bullets=bool(inp.get("bullets", False)),
        length=inp.get("length", "medium"),
        include_subject=bool(inp.get("include_subject", True)),
        sender_name=(inp.get("profile", {}) or {}).get("sender_name"),
    )
    if not draft.get("ok"):
        return {"parsed": parsed, "intent": intent, "errors": draft.get("errors", ["Draft failed."])}
    draft_subject = draft.get("subject", "")
    draft_body = draft.get("body", "")
    on_log("Draft ready."); on_progress(40)

    # ---- Step 3: Tone Style
    on_status("🎨 Styling tone…"); on_log(f"Styling to '{inp['desired_tone']}'…")
    stylist = ToneStylistAgent(model=SETTINGS.STYLE_MODEL) ; stylist.client = client
    styled = stylist.style(base_text=draft_body, tone=inp["desired_tone"], constraints=inp.get("constraints", []))
    styled_text = styled["styled_text"] if styled.get("ok") else draft_body
    on_progress(60)

    # ---- Step 4: Review
    on_status("🧪 Reviewing grammar, tone, coherence…"); on_log("Running review…")
    reviewer = ReviewValidatorAgent(model=SETTINGS.REVIEW_MODEL) ; reviewer.client = client
    review = reviewer.review(
        text=styled_text,
        expected_tone=inp.get("expected_tone_for_review", "neutral"),
        recipient=inp.get("recipient"),
        constraints=inp.get("constraints", []),
        context={"intent": intent.get("label")},
    )
    revised = review.get("revised_text") or styled_text
    on_progress(80)

    # ---- Step 5: Personalize
    on_status("🎯 Personalizing (if profile/prior provided)…"); on_log("Personalizing draft…")
    personalizer = PersonalizationAgent(model=SETTINGS.PERS_MODEL) ; personalizer.client = client
    pers = personalizer.personalize(
        base_text=revised,
        profile=inp.get("profile", {}),
        prior_messages=inp.get("prior", []),
        depth=inp.get("personalization_depth", "light"),
        constraints=inp.get("constraints", []),
    )
    final_text = pers.get("personalized_text", revised)
    on_progress(90)

    # ---- Step 6: Route & Memory
    on_status("🧭 Logging & computing next recommended step…"); on_log("Routing & memory update…")
    router = RoutingMemoryAgent()  # uses its own persistence
    decision = router.log_and_route(
        text=final_text,
        subject=draft_subject,
        stage="personalized",
        recipient=inp.get("recipient"),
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
