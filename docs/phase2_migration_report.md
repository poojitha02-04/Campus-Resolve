# Phase 2 Migration & Verification Report

Generated: 2026-12-13T21:33:41

## 1. Source & Backup Integrity (SHA-256 Checksums)
- `database/grievease.db`: `fc038604933f9ec94d3093ab6411b41c70acba246fab5f22c3842204a3d5b37e` (unchanged before and after migration)
- `backup_original/database/grievease.db`: `fc038604933f9ec94d3093ab6411b41c70acba246fab5f22c3842204a3d5b37e` (unchanged before and after migration)
- Target DB created separately at: `backend/grievease.db`
- `PRAGMA foreign_key_check` violations on `backend/grievease.db`: **0**

## 2. Row Count Mapping Verification

| Source (`database/grievease.db`) | Source Rows | Target (`backend/grievease.db`) | Target Rows |
|---|---|---|---|
| `departments` | 10 | `departments` (`id` 1..10) | 10 |
| `admins` | 1 | `users` (`role='admin'`, `id` 1) | 1 |
| `staff` | 10 | `users` (`role='authority'`, `id` 101..110) | 10 |
| `students` | 14 | `users` (`role='student'`, `id` 1001..1014) | 14 |
| `complaints` | 31 | `complaints` (`id` 1..31) | 31 |
| `complaint_timeline` | 92 | `complaint_status_history` (`id` 1..92) | 92 |

## 3. Preserved Complaint Statuses

| Status | Legacy Count | Migrated Count |
|---|---|---|
| `Assigned` | 8 | 8 |
| `Escalated` | 2 | 2 |
| `In Progress` | 9 | 9 |
| `Pending` | 2 | 2 |
| `Resolved` | 10 | 10 |

## 4. Timeline Performer Mapping
- Unambiguously linked to `users.id` (`changed_by_id` set): **31** rows
- Preserved with `performed_by_name` and `changed_by_id = NULL` (`System` or non-user actor): **61** rows

## 5. Legacy Tables Not Migrated (Preserved in Original DB)
The following auxiliary tables remain untouched in `database/grievease.db` and are intentionally excluded from the simplified 4-table target schema:
- `complaint_comments` (0 rows)
- `notifications` (3 rows)
- `audit_logs` (8 rows)

## 6. Data Discrepancies & Observations
- Ambiguous user name 'Test' for role 'student' (IDs [1013, 1014]); timeline rows will not auto-link by name alone if ambiguous.
- Migrated students (`id` 1001..1014) have `hashed_password = NULL` and `password_setup_required = True` (no shared default password assigned).
