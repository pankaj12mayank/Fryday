"""Employee-wise data matching engine (ID primary, exact name/alias secondary, never guessing ambiguous matches)."""

from collections import defaultdict
from difflib import SequenceMatcher
from typing import Any
import re
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.uploads import EodSubmission, HrmsAttendanceRecord, ScrumEntry, UploadBatch
from app.services.settings_service import get_float_setting, get_settings_map


def _norm(value: str | None) -> str:
    if not value:
        return ""
    cleaned = re.sub(r"[^a-z0-9@._+\s-]", " ", value.lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


class EmployeeMatcher:
    """Strict employee matcher: Employee ID primary, exact unique name/alias secondary, never auto-assigns guesses."""

    def __init__(self, db: Session):
        settings = get_settings_map(db)
        self.candidate_threshold = min(0.72, get_float_setting(settings, "fuzzy_match_threshold", 0.84))
        self.employees: list[Employee] = db.query(Employee).all()

        self.by_code: dict[str, Employee] = {}
        self.by_email: dict[str, Employee] = {}
        self.by_name: dict[str, list[Employee]] = defaultdict(list)
        self.by_alias: dict[str, list[Employee]] = defaultdict(list)

        for emp in self.employees:
            if emp.employee_code:
                self.by_code[emp.employee_code.strip().lower()] = emp
            if emp.email:
                self.by_email[emp.email.strip().lower()] = emp
            if emp.full_name:
                self.by_name[_norm(emp.full_name)].append(emp)
            for alias in emp.aliases or []:
                norm_alias = _norm(str(alias))
                if norm_alias:
                    self.by_alias[norm_alias].append(emp)

    def match_detailed(
        self,
        *,
        code: str | None = None,
        email: str | None = None,
        name: str | None = None,
    ) -> tuple[Employee | None, str, float, list[dict]]:
        """Return (Employee | None, match_status ['matched'|'ambiguous'|'unmatched'], confidence, candidates)."""
        # 1. Primary key: Employee ID / Code
        if code:
            c = code.strip().lower()
            if c in self.by_code:
                return self.by_code[c], "matched", 1.0, []

        # 2. Unique Email
        if email:
            e = email.strip().lower()
            if e in self.by_email:
                return self.by_email[e], "matched", 1.0, []

        norm_name = _norm(name)
        if not norm_name:
            return None, "unmatched", 0.0, []

        if norm_name in self.by_code:
            return self.by_code[norm_name], "matched", 1.0, []

        # 3. Secondary key: Exact full name (auto-match ONLY if unambiguous)
        name_hits = self.by_name.get(norm_name, [])
        if len(name_hits) == 1:
            return name_hits[0], "matched", 0.98, []
        if len(name_hits) > 1:
            cands = [{"id": e.id, "employee_code": e.employee_code, "full_name": e.full_name, "score": 0.98} for e in name_hits]
            return None, "ambiguous", 0.98, cands

        # 4. Exact unique alias
        alias_hits = self.by_alias.get(norm_name, [])
        if len(alias_hits) == 1:
            return alias_hits[0], "matched", 0.95, []
        if len(alias_hits) > 1:
            cands = [{"id": e.id, "employee_code": e.employee_code, "full_name": e.full_name, "score": 0.95} for e in alias_hits]
            return None, "ambiguous", 0.95, cands

        # 5. Never guess employee identity: suggest near candidates as 'ambiguous' for manual confirmation
        scored: list[tuple[float, Employee]] = []
        for emp in self.employees:
            candidates = [_norm(emp.full_name)] + [_norm(str(a)) for a in (emp.aliases or [])]
            emp_best = max((SequenceMatcher(None, norm_name, cand).ratio() for cand in candidates if cand), default=0.0)
            # Also check first-name-only unambiguous prefix/token (e.g. "kailash" vs "Kailash Sharma")
            tokens = _norm(emp.full_name).split()
            if len(norm_name.split()) == 1 and tokens and tokens[0] == norm_name:
                emp_best = max(emp_best, 0.88)
            if emp_best >= self.candidate_threshold:
                scored.append((round(emp_best, 3), emp))

        if scored:
            scored.sort(key=lambda x: -x[0])
            cands = [
                {"id": e.id, "employee_code": e.employee_code, "full_name": e.full_name, "score": sc}
                for sc, e in scored[:5]
            ]
            return None, "ambiguous", scored[0][0], cands

        return None, "unmatched", 0.0, []

    def match(
        self,
        *,
        code: str | None = None,
        email: str | None = None,
        name: str | None = None,
    ) -> tuple[Employee | None, str, float]:
        """Backward-compatible wrapper returning (Employee | None, match_status, confidence)."""
        emp, st, conf, _ = self.match_detailed(code=code, email=email, name=name)
        return emp, st, conf


def refresh_batch_match_counts(db: Session, batch_id: int | None) -> None:
    """Recalculate matched vs unmatched counters on an UploadBatch."""
    if not batch_id:
        return
    batch = db.get(UploadBatch, batch_id)
    if not batch:
        return

    if batch.batch_type == "scrum_pdf":
        rows: list = db.query(ScrumEntry).filter(ScrumEntry.batch_id == batch_id).all()
        total = len(rows)
        matched = sum(1 for r in rows if r.employee_id is not None)
        batch.total_records = total
        batch.matched_records = matched
        batch.unmatched_records = total - matched
        batch.status = "processed" if matched == total else "partial"
    elif batch.batch_type == "hrms_excel":
        rows = db.query(HrmsAttendanceRecord).filter(HrmsAttendanceRecord.batch_id == batch_id).all()
        total = len(rows)
        matched = sum(1 for r in rows if r.employee_id is not None)
        batch.total_records = total
        batch.matched_records = matched
        batch.unmatched_records = total - matched
        batch.status = "processed" if matched == total else "partial"
    else:
        rows = db.query(EodSubmission).filter(EodSubmission.batch_id == batch_id).all()
        total = len(rows)
        matched = sum(1 for r in rows if r.employee_id is not None)
        batch.total_records = total
        batch.matched_records = matched
        batch.unmatched_records = total - matched
        batch.status = "processed" if matched == total else "partial"


def resolve_unmatched_record(
    db: Session,
    *,
    record_type: str,
    record_id: int,
    employee: Employee,
    save_alias: bool = True,
):
    """Manually map an unmatched/ambiguous Scrum, HRMS, or EOD record to an employee and optionally store alias."""
    raw_label: str | None = None
    batch_id: int | None = None
    record: Any = None

    if record_type == "scrum":
        record = db.get(ScrumEntry, record_id)
        if not record:
            return None
        raw_label = record.raw_employee_name
        batch_id = record.batch_id
    elif record_type == "hrms":
        record = db.get(HrmsAttendanceRecord, record_id)
        if not record:
            return None
        raw_label = record.raw_employee_name
        batch_id = record.batch_id
    elif record_type == "eod":
        record = db.get(EodSubmission, record_id)
        if not record:
            return None
        raw_label = record.raw_author
        batch_id = record.batch_id
    else:
        return None

    record.employee_id = employee.id
    record.match_status = "manual_matched"
    record.match_confidence = 1.0

    if save_alias and raw_label:
        clean_label = raw_label.strip()
        existing = [str(a).strip() for a in (employee.aliases or [])]
        if clean_label and clean_label.lower() != employee.full_name.lower() and all(
            a.lower() != clean_label.lower() for a in existing
        ):
            employee.aliases = [*existing, clean_label]

    db.flush()
    refresh_batch_match_counts(db, batch_id)
    return record
