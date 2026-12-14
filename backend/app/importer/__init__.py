"""The reusable historical import engine (Phase C/D).

Read-only with respect to every source: nothing in this package writes to
`Data/`, `Templates/`, `UI Refer/` or any extraction-tool copy. See
`app.inventory.protected_paths`, which enforces that independently of
anything here.

Module layout, in the order a dataset moves through them:

| module | wave | role |
|---|---|---|
| `registration` | C1 | what a dataset IS: runs, manifest, schema, mapping version, parsing config, reconciliation rules, publication requirements |
| `layout` | C2 | does the delivered file match the approved schema? |
| `parsers` | C3 | bounded-memory CSV/TXT/Excel reading |
| `conversion` | C4 | typed English business values, provenance preserved |
| `loading` | C5 | PostgreSQL COPY, transactional batches |
| `recovery` | D1 | durable checkpoints, resumable imports |
| `identity` | D2 | duplicate classification and import idempotency |
| `reconcile` | D3 | exact financial reconciliation |
| `publication` | D4 | controlled state transitions |

Two package-wide rules, both from standing project constraints rather than
from any one wave:

* **Nothing is discarded silently.** A record that cannot be parsed,
  converted or reconciled is quarantined and reported. "Never silently
  discard source records or fields."
* **Nothing unverified is activated.** Real mappings stay inactive until
  separately approved, and no real historical data is imported without
  explicit authorization.
"""
