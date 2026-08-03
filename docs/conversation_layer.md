# Conversation layer

Implemented in `nodes/preprocess.py`, `intent.py`, `smalltalk.py`, `clarify.py`, `memory.py`.

| Capability | How |
|---|---|
| Greeting / capability | Intent → smalltalk; capability card built from `meta_kpi` + doc types |
| Out of scope | Polite decline + example in-scope asks |
| Intent before retrieval | `intent_gate` runs before planner/SQL/RAG |
| Clarification | One targeted question; turn ends; checkpointer keeps thread |
| Aliases / typos | `entity_registry` + rapidfuzz |
| Multilingual | Detect language; answer mirrors user (Hinglish supported) |
| Coreference | Preprocess LLM sees recent history + rolling summary |
| Memory optimization | After 12 human turns, summarize older context |
| Follow-ups | Post-answer suggestions constrained to known domains |
