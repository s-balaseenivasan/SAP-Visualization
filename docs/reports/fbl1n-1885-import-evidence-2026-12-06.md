# FBL1N@1885 import, D: device failure and recovery — 2026-12-06

Measured evidence for the fourth published FI dataset, the production
device failure that interrupted it, and the space reclamation. Every
figure here was executed; nothing is inferred.

---

## 1. Outcome

**FBL1N_1885 is IMPORTED, RECONCILED and PUBLISHED into
`historical_data`.** Fourth published dataset.

| Measure | Value |
|---|---|
| Import run | `RFI21EEDAF122` |
| Dataset version | `dsv-fbl1n_1885-rfi21eedaf122` |
| Extraction run | `fbl1n_1885_20100401_20240331` |
| Source sha256 | `7fe60daac426110451ee119bd9c86f92cdb42c1ff24199a181cb747082a34225` |
| Source records | **11,688** |
| Loaded | **11,688** |
| Rejected | **0** |
| Document dates quarantined | **0** |
| Database count (measured in DB) | **11,688** |
| Parser total | `LKR -350,865,194.55` |
| **Database total** | **`LKR -350,865,194.55`** |
| Checkpoint matches | True |
| Reconciled | True |
| Published | True |

The loaded count matches `app/datasets/registry.py`'s independently
measured expectation of 11,688 (17 of 17 periods OK, per-period counts
summing to exactly 11,688) — two independent sources agreeing.

### Production after the import

```
FBL1N/1885    11,688  LKR   -350,865,194.55   <- NEW
FBL1N/6400 1,392,252  INR -1,091,062,891.25
FBL3N/1885   126,874  LKR    180,459,457.08
FBL5N/1885       830  LKR    170,405,737.45
TOTAL      1,531,644        4 PUBLISHED versions
```

The three pre-existing datasets were re-verified **cent-exact and
unchanged** after the import.

### RLS proven on the new rows

Verified through the real request path as `sap_app`, with
`rolsuper=false` and `rolbypassrls=false` **asserted first** so the
result cannot be a superuser illusion (CLAUDE.md records that trap):

| Session scope | Companies visible | FBL1N/1885 rows |
|---|---|---|
| `6400` | `6400` | **0** |
| `1885` | `1885` | **11,688** |

### Backup verified BY RESTORE, not by exit code

`D:\SAP\backup\historical_data_20261206_193203_post_fbl1n1885.dump`
(43.7 MiB) restored into a scratch database compared **identical on
every line**: head `0035`, 35 checksum rows, 1,531,644 rows, 4 published
versions, 76 inferred dates, and all four per-dataset sums to the cent.
`pg_restore` reported **0** errors.

Second copy at `E:\SAP\Backup\...`, sha256-verified identical on both
sides (`638c8cae6fef8d13729b2ceb1755df9be662dda2b81aac9695ef5c6c927e850a`,
45,791,479 bytes).

---

## 2. ⚠ PRODUCTION WENT UNREACHABLE MID-VERIFICATION — AND D: IS A REMOVABLE VOLUME

**This is the significant finding of the session.** While verifying the
*pre*-import backup, `historical_data` became unreachable:

```
FATAL: could not read blocks 0..0 in file
"pg_tblspc/142866788/PG_18_202506291/142872754/2601": Invalid argument
```

`2601` is `pg_am`, a core catalog. The import was **halted immediately**
and not attempted again until the cause was known.

### It was NOT corruption. Measured, not assumed.

The server log gives the root cause directly:

```
LOG: unrecognized win32 error code: 21
CONTEXT: I/O worker executing I/O on behalf of process 35224
```

**Win32 error 21 is `ERROR_NOT_READY` — "the device is not ready".**

| Evidence | Result |
|---|---|
| `GetDriveTypeW("D:\")` | **`DRIVE_REMOVABLE`** |
| Tablespace files read directly from the OS | **476 of 476, 546.66 MiB, 0 failures** |
| The specific failing file `2601` | read OK, 8,192 bytes, valid page header `7000000088c423df...` |
| D: free space | 99.36 GiB — not a full-disk condition |
| Server process | alive throughout (PostgreSQL 18.4) |

So the bytes were perfectly intact and readable by any other process.
PostgreSQL was holding **stale Windows file handles** to a removable
device that had been re-enumerated by the OS. The first error is
timestamped `19:23:49`, immediately after the session's first sustained
read of that volume (`pg_dump` at 19:22) — which itself completed
successfully *before* the drive dropped.

### Remedy: service restart, on explicit owner approval

CLAUDE.md makes restarting PostgreSQL an owner-approval gate. Approval
was requested with the diagnosis and the verified backup in hand, and
granted. `Restart-Service` first failed with *"Cannot open
postgresql-x64-18 service"* (not elevated) and `pg_ctl status` reported
*"no server running"* (it cannot see the service-managed instance); the
restart succeeded via an elevated `Start-Process -Verb RunAs`
(exit code 0). A `CHECKPOINT` was issued first to flush buffers.

**After the restart, production returned with zero data loss** — head
`0035`, 35 checksum rows, 1,519,956 rows, 3 published versions, 76
inferred dates, and all three sums cent-exact.

### ⚠ THE UNDERLYING RISK IS NOT FIXED

A **removable** volume is the wrong location for a production financial
archive, and `historical_data` is on one: tablespace `sap_archive` at
`D:\SAP\pgdata`. **This failure will recur.** It is recorded here as an
open risk rather than treated as resolved by the restart.

`E:` cannot substitute — see §3.

---

## 3. E: measured — 4.65 TiB, but exFAT

| Drive | Filesystem | Type | Total | Free (end of session) |
|---|---|---|---|---|
| C: | NTFS | FIXED | 475.93 GiB | 5.71 GiB |
| D: | NTFS | **REMOVABLE** | 114.56 GiB | 99.31 GiB |
| E: | **exFAT** | FIXED ("One Touch") | 4,657.24 GiB | 330.43 GiB |

**E: is exFAT and therefore cannot hold a PostgreSQL tablespace or data
directory**: no POSIX file semantics, no permission model, no reliable
`fsync` guarantee, no hard links. Placing archived financial data there
risks silent corruption.

E: **is** suitable for read-only source files and backup copies, which
is what it is used for:

* `E:\SAP\Data` — verified copy of `Data/` (§4)
* `E:\SAP\Backup` — second copy of the post-import dump, hash-verified

---

## 4. `Data/` copied to E: — COPY and VERIFY, never move

Per CLAUDE.md, `Data/` is read-only always, and SAP is decommissioned,
so an incomplete copy is unrecoverable. The copy script therefore
**copies only** — it has no move or delete path at all — and
**sha256-hashes both sides of every file**, reporting any mismatch or
unreadable file.

In progress at the time of writing: **12,500+ files, 15.04 GiB,
0 hash mismatches, 0 failures.**

**No source file has been deleted, and deleting one remains a separate
owner decision requiring a complete, verified copy first.** This follows
the precedent by which deleting `Data/KE5Z_6400` was refused.

---

## 5. Space reclaimed — 1.18 GiB on C:, zero rows lost

Measured with `pgstattuple` rather than estimated.

| Action | Reclaimed |
|---|---|
| Dropped `backup_verify_scratch` (created this session for backup verification) | 525 MB |
| `VACUUM FULL` on `sap_provision_test.sap_fi.line_item` | 890 MB → **545 MB** |
| Dropped 1 orphan `sap_staging` table | 24 kB |

Bloat in `sap_provision_test` was **41.14% free space** (289 MB
reclaimable) from the known double-load; now **1.64%**. Production's
fact table was already clean at **1.27%** — a fresh load — so nothing
was reclaimable there and none was attempted.

**No data was lost.** Row counts and per-dataset sums before and after
`VACUUM FULL` are identical: 1,659,448 rows; FBL1N/1885 11,688,
FBL1N/6400 1,392,352, FBL3N/1885 253,748, FBL5N/1885 1,660, with every
sum unchanged.

C: free space: **4.51 → 5.69 GiB**.

### What was deliberately NOT deleted

| Object | Size | Why kept |
|---|---|---|
| `sap_bench` | 3,387 MB | **PROTECTED.** The 1,392,252-row / `−1,091,062,891.25` benchmark reference |
| `sap_provision_test` contents | 1,659,448 rows | *"Disposable"* means Alembic may rebuild its **schema**, not that its contents are worthless. **No script reloads these rows** |
| `sap_drift_test` | 8.5 MB | Deliberate drift fixture; must keep failing `verify` |
| `usmp`, `powergridpro`, `school_management*`, `crm`, `ecommerce`, `trustfolio`, `hms_production`, `mahalir_kuzhu`, `cmms_platform`, `AssertManagemt`, `master_data` | ~2.5 GB | **Not this project's databases.** Out of scope to delete |
| 3 earlier dumps on D: | 129 MB | Each is a valid distinct point in time; the 13:23 one predates publication |

---

## 6. Still open

* **D: is removable** (§2). Production needs a non-removable NTFS home.
  C: has only 5.71 GiB free, so this needs a capacity decision.
* `real_chain.py` / `real_fi.py` are **FI-only**, so no non-FI T-Code can
  be imported without a generalised loader.
* Each remaining dataset needs **measured** declaration facts (date form
  proven per column, thousands separator, real row count via a CSV
  reader, currency set) before import.
* Schema names `sap_fi`, `sap_co`, `sap_mm`, `sap_aa`, `sap_pca`,
  `sap_ps`, `sap_qm` are SAP module abbreviations. A rename to English
  business names was requested; `sap_fi` carries **266** references and
  3 tables including the published fact table, while the other six are
  **empty** (0 tables, ~9 references each). Not attempted during an
  import.
