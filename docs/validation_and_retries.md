# Validation and retries

`nodes/validate.py` uses the router model as a rubric judge:

- grounded — figures traceable to sub_results
- complete — all parts answered
- format_ok — tables/units/citations when needed

On `fail`, the graph bumps `retry_count` and returns to the planner with feedback (max 1 validation retry per `config/settings.yaml`). If still failing, `nodes/degrade.py` returns an honest partial answer instead of a bare apology.

SQL and code agents also self-correct locally (2 and 1 attempts) before the outer validation loop.
