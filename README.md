---
title: Email Assistant
emoji: 🚀
colorFrom: red
colorTo: red
sdk: docker
app_port: 7860
tags:
- streamlit
pinned: false
short_description: Streamlit template space
license: mit
---

# Eamil Writing Assistant!

```
                                        ┌───────────────────────────────────┐
                                        │           UI / App             │
                                        │  streamlit_app → run_pipeline  │
                                        └──────────────┬────────────────────┘
                                                      │ inputs (PipelineInputs)
                                                      v
                           ┌────────────────────────────┴────────────────────────────────┐
                           │                _ensure_dirs()                          │
                           │  (choose writable base: $PERSIST_DIR or /tmp/appdata)  │
                           │  ├── seeds tone_tokens.json (if missing)               │
                           │  └── seeds user_profiles.json (if missing)             │
                           └────────────────────────────┬────────────────────────────────┘
                                                      │
                                                      v
                                             ┌─────────┴───────────┐
                                             │   get_client()    │
                                             │ OpenAI API client │
                                             └─────────┬───────────┘
                                                      │(injected into agents)
                                                      v
┌─────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                      MAIN FORWARD PATH                                      │
│                                                                                             │
│  ┌───────────────┐      parsed        ┌─────────────────┐      intent         ┌──────────────┐  │
│  │ InputParsing  │ ─────────────────▶ │ IntentDetection │ ─────────────────▶ │ Name/Meta   │  │
│  │    Agent      │                    │     Agent       │                  │ Helpers     │  │
│  │ (parse prompt)│                    │ (classify)      │                  │             │  │
│  └──────┬────────┘                    └────────┬────────┘                     │ _resolve_   │  │
│         │ parsed.fields (recipient, tone, constraints, …)                  │  recipient  │  │
│         │                                                                  │ _resolve_   │  │
│         v                                                                  │  sender     │  │
│  ┌───────────────┐                                                          │ + signoff   │  │
│  │ DraftWriter   │  ───────────────────────────────────────────────────────▶   └───────┬──────┘  │
│  │    Agent      │   prompt + intent + tone + constraints + sender + signoff      │         │
│  │ (subject/body)│                                                                │ draft   │
│  └───┬───────────┘                                                                 │         │
│      │ draft_subject, draft_body                                                  v         │
│      v                                                                     ┌───────────────┐  │
│  ┌────────────────┐   styled_text                                            │ ToneStylist  │ │
│  │ Review-Driven │◀─────────────────────────────────────────────────────────────│    Agent     │  │
│  │  Text Buffer  │                                                         │  (style)      │ │
│  └────────────────┘                                                          └─────────┬──────┘ │
│                                                                                     │        │
│                                                                                     v        │
│                                                                              ┌──────────────┐│
│                                                                              │   Review     ││
│                                                                              │  Validator   ││
│                                                                              │    Agent     ││
│                                                                              └──────┬───────┘│
│                                                                                     │review  │
│                                                                                     v        │
│                                                                              ┌──────────────┐│
│                                                                              │Personalizer  ││
│                                                                              │    Agent     ││
│                                                                              └──────┬───────┘│
│                                                                                     │final   │
│                                                                                     v        │
│                                                                              ┌──────────────┐ │
│                                                                              │  Router &   │ │
│                                                                              │   Memory    │ │
│                                                                              │    Agent    │ │
│                                                                              └──────────────┘ │
└─────────────────────────────────────────────────────────────────────────────────────────────┘─────────

```

Artifacts at each stage
-----------------------
parsed → intent → (recipient/sender/signoff) → draft_subject/draft_body
→ styled_text → review (scores, issues, revised_text) → final_text → routing decision

Placeholder & Template Sanitation
---------------------------------
_fix_placeholders(text, sender):
  - Replaces "[Your Name]" etc. with sender_name
  - Strips banned openings (SETTINGS.BANNED_TEMPLATE_PHRASES)
  - Collapses excessive newlines

Autorepair / Retry Loop (added)
-------------------------------
If Review flags issues (errors/issues/flags/warnings):
  1) Restyle with feedback once:
     styled' = ToneStylistAgent(style( styled_text + "[EDITOR FEEDBACK] …" ))
     review' = ReviewValidatorAgent(review(styled'))
     If review' still has issues:
  2) Re-draft with feedback once:
     draft'  = DraftWriterAgent(write( prompt + "[EDITOR FEEDBACK] …" ))
     styled''= ToneStylistAgent(style(draft'.body + feedback))
     review''= ReviewValidatorAgent(review(styled''))
     (then proceed with best revised)

External Integrations & Config
------------------------------
- SETTINGS (config.settings.SETTINGS)
   • DEFAULT_SIGNOFF, DEFAULT_SENDER_NAME, BANNED_TEMPLATE_PHRASES
   • PERSIST_DIR, DEFAULT_*_PATHS
- File system
   • tone_tokens.json, user_profiles.json
- OpenAI client
   • Provided by integrations.openai_client.get_client()
   • Injected into each agent (parser, classifier, writer, stylist, reviewer, personalizer)

Legend
------
[ Agent ]          : encapsulated component using OpenAI client
─────▶              : data flow (success path)
… feedback loop …  : retry path using validator feedback
(helpers)          : pure functions (no API calls)
