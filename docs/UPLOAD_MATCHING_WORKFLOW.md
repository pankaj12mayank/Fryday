# Upload, Matching and Batch Status Workflow

This is the path every Scrum, HRMS or EOD import follows.

## 1. Ingest

1. Upload a file (or paste bulk EOD text) in **Uploads**.
2. Fryday parses it, maps columns and shows a **preview** with:
   - `employee_id` when the row matched an employee,
   - `match_status` (`matched`, `ambiguous`, `unmatched`),
   - `is_duplicate_record` when a record already exists for that employee and date.
3. Review the rows, optionally save an alias, and choose whether to overwrite existing records.

## 2. Commit and status

The commit saves only included rows. Each row can end in one of three ways:

| Outcome | Meaning |
|---|---|
| Saved | A new record was written (matched or not). |
| Preserved | An existing record for the same employee/date was kept because overwrite was not confirmed. Nothing was written. |
| Error | The row could not be saved; the reason is stored in the batch error details. |

The batch status is derived from the saved rows:

- **processed** - every saved row is linked to an employee.
- **partial** - at least one saved row has no employee link yet.
- **skipped** - nothing new was saved (all rows were preserved duplicates).

Preserved duplicates never make a batch "partial"; they are listed in the batch notes.

## 3. Matching queue

Rows with `unmatched` or `ambiguous` status appear in **Uploads → Unmatched & Ambiguous**. For each row:

1. Search the directory by name, code, email or department.
2. Pick the employee. Same-name people are marked and shown with code and department.
3. Optionally save the extracted name as an alias for future imports.
4. Press **Match**.

Matching updates the record, recalculates the batch counters, and flips the batch to **processed** when no unmatched rows remain. Employee accounts only see their own profile; PMs only see employees in their assigned projects; HR and Super Admin see the full directory.

## 4. Automatic matching rules

- Employee code / ID is the primary key.
- Unique email is next.
- An exact full name or alias matches only when it is **unique** - duplicate names are never guessed; they stay `ambiguous` for a human decision.
- Fuzzy candidates are suggestions only.

## 5. Locking and deletion

An upload batch can be deleted only while it is unsigned. It becomes locked when a linked HR/PMO/monthly evaluation is approved or an EOD row is verified. Locked batches show the reason, and their Delete button is disabled.
