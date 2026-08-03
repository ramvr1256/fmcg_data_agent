# Documentation guide

This folder explains **how the NovaCare FMCG QnA agent works** — for reviewers and anyone running the demo.

**Start here:** [architecture.md](architecture.md) → then [sub_agents.md](sub_agents.md) and [conversation_layer.md](conversation_layer.md).

| Doc | What you'll learn |
|---|---|
| [architecture.md](architecture.md) | How a question flows through the system |
| [conversation_layer.md](conversation_layer.md) | Greetings, typos, follow-ups, memory |
| [sub_agents.md](sub_agents.md) | SQL, documents, web, Python analytics |
| [data_design.md](data_design.md) | The fake warehouse + docs + planted stories |
| [validation_and_retries.md](validation_and_retries.md) | How we check answers before showing them |
| [security.md](security.md) | SQL safety and code sandbox |
| [cost_latency_models.md](cost_latency_models.md) | Which models we use and what they cost |
| [limitations.md](limitations.md) | What this prototype does *not* do |
| [ingest.md](ingest.md) | Loading a new FMCG dataset from `inbox/` |

**Also useful:** [README.md](../README.md) (quickstart), [DESIGN.md](../DESIGN.md) (full build spec), [notebooks/demo.ipynb](../notebooks/demo.ipynb) (live Q&A examples).

## How this maps to the assignment

| Assignment asks for… | Read this |
|---|---|
| Supervisor + sub-agents | architecture, sub_agents |
| Chat, greetings, out-of-scope, clarify | conversation_layer |
| Safe SQL + structured data | security, sub_agents |
| Documents + citations + hybrid search | sub_agents |
| Web search + graceful fallback | sub_agents, limitations |
| Python analytics | sub_agents |
| Answer checking + retry | validation_and_retries |
| Same entities in data *and* docs | data_design |
| Cost / latency thinking | cost_latency_models |
