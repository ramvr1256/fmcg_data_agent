# Conversation layer

This is everything that happens **before and around** SQL/RAG — making the agent feel like a real assistant, not just a query box.

Code lives in `nodes/preprocess.py`, `intent.py`, `smalltalk.py`, `clarify.py`, `memory.py`, `followups.py`.

## What we support

| Capability | How it works |
|---|---|
| **Hello / what can you do?** | Intent routes to `smalltalk`; shows a capability card from the semantic layer |
| **Off-topic requests** | Polite decline + example FMCG questions |
| **Intent before retrieval** | `intent_gate` runs *before* planner / SQL / RAG |
| **Clarification** | One focused question; turn ends; thread is preserved |
| **Typos & aliases** | `entity_registry.py` + fuzzy matching; “aquafiz”, “NR”, “kirana” |
| **Hinglish / mixed language** | Detect language in preprocess; answer in the same style |
| **Follow-up pronouns** | Recent messages + summary help resolve “And West?” |
| **Multi-turn** | LangGraph checkpointer + `thread_id` |
| **Long chats** | After 12 turns, summarize old context; keep last 6 turns verbatim |
| **Suggested follow-ups** | End of every answer — tied to real KPIs/brands in the data |

## Examples

**Messy query → clean analytics**

> `aquafiz net revnue last quater in south`

The agent fixes the typo, maps to **AquaFizz**, resolves **last quarter** to Q1 FY26 (Apr–Jun 2025), then runs SQL.

**Too vague → ask first**

> `How is performance?`

Intent flags `needs_clarification`. The agent asks which KPI, brand, or region you mean — *then* queries on the next turn.

**Follow-up without repeating yourself**

Turn 1: AquaFizz revenue in South.  
Turn 2: `And how does that compare with West?`  
Preprocess uses thread history so “that” still means AquaFizz + same period.
