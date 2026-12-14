# Overnight monitor - started 2026-12-07 00:20:18

Read-only. Observes the archive copy, the API and production integrity.
No import, no schema change, no deletion.

- `00:20:18` copy:   ... 187500 files, 108.53 GiB copied, 17091 s | E: 241.5GiB C: 5.5GiB | api: {"status":"pass"} | rows: 1531644 | FBL1N@6400 sum: -1091062891.25
- `00:25:20` copy:   ... 187500 files, 108.53 GiB copied, 17091 s | E: 238.7GiB C: 5.5GiB | api: {"status":"pass"} | rows: 1531644 | FBL1N@6400 sum: -1091062891.25
- `00:30:35` copy:   ... 188000 files, 124.08 GiB copied, 18737 s | E: 236.5GiB C: 5.7GiB | api: {"status":"pass"} | rows: 1531644 | FBL1N@6400 sum: -1091062891.25

## Targeted copy of ZQM36_6400 + ME80FN_6400 (11,635 files, 45.36 GiB)

Started because the owner intends to delete these two locally and
re-download them in the morning. They must exist VERIFIED on E: first.
Copies only; deletes nothing. Inventory of what was here:
`docs/reports/zqm36-me80fn-inventory-2026-12-07.json`.

- `00:31:14` main:   ... 188000 files, 124.08 GiB copied, 18737 s || targeted: === ZQM36_6400: 7,827 files || E: 236.1GiB || FBL1N@6400: -1091062891.25
- `00:35:51` copy:   ... 188000 files, 124.08 GiB copied, 18737 s | E: 233.4GiB C: 5.6GiB | api: {"status":"pass"} | rows: 1531644 | FBL1N@6400 sum: -1091062891.25
- `00:36:22` main:   ... 188000 files, 124.08 GiB copied, 18737 s || targeted:   ZQM36_6400 1750/7827 verified, 315s || E: 233.2GiB || FBL1N@6400: -1091062891.25
- `00:41:05` copy:   ... 188500 files, 126.22 GiB copied, 19196 s | E: 231.2GiB C: 8.4GiB | api: {"status":"pass"} | rows: 1531644 | FBL1N@6400 sum: -1091062891.25
- `00:41:40` main:   ... 188500 files, 126.22 GiB copied, 19196 s || targeted:   ZQM36_6400 2500/7827 verified, 548s || E: 231GiB || FBL1N@6400: -1091062891.25
- `00:46:22` copy:   ... 189000 files, 126.87 GiB copied, 19513 s | E: 229.2GiB C: 12.1GiB | api: {"status":"pass"} | rows: 1531644 | FBL1N@6400 sum: -1091062891.25
- `00:46:56` main:   ... 189000 files, 126.87 GiB copied, 19513 s || targeted:   ZQM36_6400 3500/7827 verified, 939s || E: 229GiB || FBL1N@6400: -1091062891.25
- `00:51:38` copy: <no line> | E: 227GiB C: 19.7GiB | api: {"status":"pass"} | rows: 1659348 | FBL1N@6400 sum: -1091062891.25
- `00:52:13` main: <none> || targeted: <none> || E: 226.7GiB || FBL1N@6400: -1091062891.25
- `00:57:34` main: <none> || targeted: <none> || E: 224.4GiB || FBL1N@6400: -10088984267.14

### ⛔ ALARM 00:57:34 — FBL1N@6400 reconciliation changed: -10088984267.14

Monitor #2 ended 2026-12-07 01:00:04.
- `00:57:01` copy: <no line> | E: 224.6GiB C: 18.5GiB | api: {"status":"pass"} | rows: 2309348 | FBL1N@6400 sum: -13049206038.68

## ALARM 00:57:01 - FBL1N@6400 reconciliation CHANGED: -13049206038.68 (expected -1091062891.25)

Monitor ended 2026-12-07 01:00:11.
