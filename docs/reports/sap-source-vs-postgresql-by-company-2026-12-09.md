# SAP source and PostgreSQL comparison by company code

Snapshot taken on 9 December 2026 at 10:00 p.m. IST. Source columns are counted from the import-ready CSV headers. PostgreSQL column counts include provenance and derived fields. Row counts cover the main reports, with ME2K’s unassigned items listed on their own line.

## Attachment and import status

- Copied 4,108 missing attachments. The main index and per-T-code indexes agree with the 13,862 files in the [attachment folder](../../Attachments/). The 17 VCUST notes and 2 QM03 files previously missing from the folder now match their PostgreSQL checksums.
- KSB1 6400 has 5,385 indexed attachment files. PostgreSQL had committed 16,670,269 of 47,046,870 report rows (35.4%) at the time of the snapshot.
- ME80FN 6400 is pending with 0 report rows in PostgreSQL. Its 2,141 source attachments have been copied into its T-code folder.

## Company code 1885

| T-code | Source rows | DB rows | Source columns | DB columns | Status |
|---|---:|---:|---:|---:|---|
| CJI3 | 13,037 | 13,037 | 123 | 131 | Published |
| FBL1N | 11,688 | 11,688 | 190 | 197 | Published |
| FBL3N | 126,874 | 126,874 | 187 | 194 | Published |
| FBL5N | 830 | 830 | 185 | 192 | Published |
| KE5Z | 64,526 | 64,526 | 109 | 117 | Loaded |
| KSB1 | 37,535 | 37,535 | 149 | 172 | Loaded |
| MB51 | 20,776 | 20,776 | 227 | 247 | Published |
| ME2J | 2,066 | 2,066 | 131 | 141 | Published |
| ME2K, assigned | 3,705 | 3,705 | 185 | 193 | Published |
| ME2K, unassigned | 5,014 | 5,014 | 220 | 146 | Published |
| ME2M | 8,719 | 8,719 | 624 | 137 | Published |
| ME2N | 8,719 | 8,719 | 76 | 83 | Published |
| ZMM173 | 5 | 5 | 21 | 29 | Loaded |

## Company code 6400

| T-code | Source rows | DB rows | Source columns | DB columns | Status |
|---|---:|---:|---:|---:|---|
| CJI3 | 8,823,036 | 8,823,036 | 123 | 131 | Published |
| COOIS | 277,296 | 277,296 | 246 | 286 | Loaded |
| FBL1N | 1,392,252 | 1,392,252 | 190 | 197 | Published |
| KE5Z | 88,051,776 | 88,051,776 | 109 | 117 | Loaded |
| **KSB1** | **47,046,870** | **16,670,269** | 149 | 172 | **Importing** |
| MB51 | 25,395,902 | 25,395,902 | 227 | 247 | Published |
| ME2J | 372,099 | 372,099 | 131 | 141 | Published |
| ME2K | 626,621 | 626,621 | 185 | 193 | Published |
| ME2M | 1,965,021 | 1,965,021 | 624 | 137 | Published |
| ME2N | 1,198,981 | 1,198,981 | 76 | 83 | Published |
| **ME80FN** | **1,965,021** | **0** | 285 | 293 | **Pending** |
| MKVZ | 11,712 | 11,712 | 30 | 39 | Published |
| QM03 | 1,151 | 1,151 | 130 | 140 | Loaded |
| VA05 | 343,173 | 343,173 | 52 | 61 | Published |
| VCUST | 2,781 | 2,781 | 29 | 39 | Published |
| ZFI111 | 458,867 | 458,867 | 101 | 110 | Loaded |
| ZFI114 | 860,426 | 860,426 | 53 | 70 | Loaded |
| ZMM67 | 2,913,543 | 2,913,543 | 49 | 58 | Loaded |
| ZMM173 | 91 | 91 | 21 | 29 | Loaded |
| ZMM198 | 31 | 31 | 20 | 29 | Loaded |
| ZQM36 | 16,185,935 | 16,185,935 | 51 | 58 | Loaded |

## ZLO04 by purchasing organization

ZLO04 is keyed by purchasing organization. PostgreSQL records its company scope as `MULTI`.

| Purchasing org | Source rows | DB rows | Source columns | DB columns | Status |
|---|---:|---:|---:|---:|---|
| 9004 | 53,107 | 53,107 | 52 | 61 | Loaded |
| 9009 | 22,196 | 22,196 | 52 | 61 | Loaded |

All completed imports match their source row counts. For ME2M, populated values from unnamed SAP fields are retained in a JSON column, which accounts for much of the difference between source and PostgreSQL column counts. CJ20N and J1IGSUBCON 6400 were excluded from the comparison as requested.
