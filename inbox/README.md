# Inbox — multi-dataset drop zone (FMCG agent)

This agent is specialized for **FMCG / CPG** analytics. Each **subfolder** is one dataset:

```
inbox/
├── novacare_fmcg/       # sample FMCG dataset (recommended)
│   ├── domain.yaml
│   ├── csv/*.csv
│   └── docs/*.md
├── aethergrid/          # non-FMCG sample (will underperform — wrong domain)
└── <your_fmcg_dataset>/
```

## Ingest an FMCG dataset

```bash
python scripts/generate_inbox_novacare_fmcg.py   # optional sample
make ingest DIR=./inbox/novacare_fmcg
make ingest-accept
make chat
```

Use FMCG-shaped tables (brands/SKUs/regions/channels/sales) and docs (QBR, incidents, policies) for best reliability.
