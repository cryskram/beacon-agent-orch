Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Config as code (YAML import/export).** You own ONLY: api/beacon/features/configio.py, api/tests/test_configio.py
YAML shape: {"monitors": [{name,type,target,interval_s,timeout_s,enabled,config}], "channels": [{name,type,config,enabled}]}.
`router`:
- GET /config/export -> application/x-yaml of all monitors and channels (sorted by name, push tokens included).
- POST /config/import?dry_run=false&prune=false with a raw YAML body (read request.body(); 422 on invalid YAML or schema). Upsert by name: create missing, update changed fields; prune=true deletes monitors/channels not in the file. Returns {"created":[names],"updated":[names],"deleted":[names],"unchanged":[names]} for monitors and channels separately; dry_run computes it without writing.
Validate each monitor minimally yourself (type in http|tcp|dns|ssl|push, target non-empty except push, interval_s >= 10). Tests: round trip export->import is all unchanged, create/update/prune, dry run writes nothing, bad YAML 422.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_configio.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
