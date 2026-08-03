.PHONY: setup data index ingest ingest-list ingest-accept chat test notebook clean

PYTHON ?= python3
export PYTHONPATH := src:$(PYTHONPATH)
DIR ?=
INGEST_FLAGS ?=

setup:
	$(PYTHON) -m pip install -r requirements.txt
	mkdir -p runs chroma data/raw data/documents data/semantic inbox

data:
	$(PYTHON) data/generate_structured.py
	$(PYTHON) data/generate_documents.py
	$(PYTHON) scripts/build_db.py

index:
	$(PYTHON) scripts/build_index.py

# Drop-folder ingest (one dataset folder at a time). Examples:
#   make ingest DIR=./inbox/aethergrid
#   make ingest-list
#   make ingest DIR=./inbox/aethergrid INGEST_FLAGS="--skip-llm --auto-accept"
#   python scripts/generate_inbox_novacare_fmcg.py   # FMCG sample dataset
#   make ingest DIR=./inbox/novacare_fmcg
# Live SQL Server: set WAREHOUSE_URL in .env, or pass --warehouse-url via INGEST_FLAGS
ingest:
	$(PYTHON) scripts/ingest.py $(if $(DIR),--dir $(DIR),) $(INGEST_FLAGS)

ingest-list:
	$(PYTHON) scripts/ingest.py --list


ingest-accept:
	$(PYTHON) scripts/ingest_accept.py

chat:
	$(PYTHON) scripts/chat.py

test:
	$(PYTHON) -m pytest tests/ -q

notebook:
	jupyter nbconvert --to notebook --execute notebooks/demo.ipynb --inplace

clean:
	rm -rf runs/* chroma/* data/raw/* data/warehouse.db data/entity_registry.json \
		data/semantic data/ingest data/bm25_index.json data/chunk_store.json data/ingest_report.md
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
