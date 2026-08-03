# Inbox

Drop files here, then run:

```bash
make ingest DIR=./inbox
make ingest-accept   # after reviewing data/semantic/manifest.yaml
make chat
```

Supported: `.csv`, `.md`, `.pdf`, `.docx`, `.txt`, optional `domain.yaml`.

If this folder is empty, `make ingest` falls back to `data/raw` + `data/documents`.
