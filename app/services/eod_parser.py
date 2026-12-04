"""Bulk EOD text & CSV parser extracting employee, project, completed, pending, blockers, commitments & missing fields."""

from dataclasses import dataclass
from io import BytesIO
import re
import pandas as pd


@dataclass
class ParsedEodItem:
    raw_author: str
    raw_code: str | None
    project_name: str | None
    completed_tasks: str | None
    pending_tasks: str | None
    planned_next: str | None
    next_day_commitments: str | None
    blockers: str | None
    hours_logged: float | None
    missing_information: list[str]
    raw_text: str


_BLOCK_DELIM_PATTERNS = [
    re.compile(r"^[-=]{2,}\s*(.+?)\s*[-=]{2,}$"),
    re.compile(r"^@([A-Za-z0-9_.\-\s]{2,80}?)(?:\s*[:\-])?$"),
    re.compile(r"^(?:employee|name|from|author)\s*[:\-]\s*(.+)$", re.IGNORECASE),
    re.compile(r"^([A-Za-z0-9\[\]()_.\-\s]{2,80}):\s*$"),
]

_FIELD_RE = re.compile(
    r"^(project|completed|done|tasks?|today|work\s+done|pending|remaining|in\s+progress|next[\s_-]*day(?:\s+commitments?)?|commitments?|next|plan(?:ned)?|tomorrow|blocked|blockers?|impediments?|issues?|hours(?:\s+logged)?)\s*[:\-]\s*(.*)$",
    re.IGNORECASE,
)

_HOURS_RE = re.compile(r"(?:hours(?:\s+logged)?|total\s+hours|time)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(?:h|hrs|hours)?", re.IGNORECASE)
_INLINE_HOURS_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:hrs?|hours)\b", re.IGNORECASE)
_CODE_EXTRACT_RE = re.compile(r"\[?([A-Za-z]{1,6}[-_]?\d{1,6})\]?")
_NO_BLOCKER_RE = re.compile(r"^(none|nil|n/?a|no\s+blockers?|nothing|no|-+)$", re.IGNORECASE)


def _extract_author_and_code(header: str) -> tuple[str, str | None]:
    clean = header.strip(" :-=*@#")
    code = None
    m_bracket = re.match(r"^\[([A-Za-z]{1,6}[-_]?\d{1,6})\]\s*[-:]?\s*(.+)$", clean)
    if m_bracket:
        return m_bracket.group(2).strip(), m_bracket.group(1).strip()

    m_paren = re.match(r"^(.+?)\s*\(([A-Za-z]{1,6}[-_]?\d{1,6})\)$", clean)
    if m_paren:
        return m_paren.group(1).strip(), m_paren.group(2).strip()

    m_dash = re.match(r"^([A-Za-z]{1,6}[-_]?\d{1,6})\s*[-:|]\s*(.+)$", clean)
    if m_dash:
        return m_dash.group(2).strip(), m_dash.group(1).strip()

    if _CODE_EXTRACT_RE.fullmatch(clean):
        code = clean
    return clean, code


def _compute_missing(project_name: str | None, completed: str | None, pending: str | None, next_commit: str | None) -> list[str]:
    missing: list[str] = []
    if not project_name:
        missing.append("project")
    if not completed:
        missing.append("completed_tasks")
    if not pending:
        missing.append("pending_tasks")
    if not next_commit:
        missing.append("next_day_commitments")
    return missing


def parse_bulk_eod_text(raw_text: str) -> list[ParsedEodItem]:
    """Split a bulk EOD text paste (or TXT file) into structured per-employee EOD submissions."""
    lines = [ln.rstrip() for ln in raw_text.splitlines()]
    blocks: list[tuple[str, list[str]]] = []
    current_author: str | None = None
    current_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        matched_header: str | None = None
        if not _FIELD_RE.match(stripped):
            for pat in _BLOCK_DELIM_PATTERNS:
                m = pat.match(stripped)
                if m:
                    matched_header = m.group(1).strip()
                    break

        if matched_header:
            if current_author and current_lines:
                blocks.append((current_author, current_lines))
            current_author = matched_header
            current_lines = []
        elif current_author is not None:
            current_lines.append(stripped)

    if current_author and current_lines:
        blocks.append((current_author, current_lines))

    items: list[ParsedEodItem] = []
    for author_raw, body_lines in blocks:
        author_name, author_code = _extract_author_and_code(author_raw)
        projects: list[str] = []
        completed: list[str] = []
        pending: list[str] = []
        next_commitments: list[str] = []
        blockers: list[str] = []
        hours_logged: float | None = None
        section = "completed"

        for ln in body_lines:
            hm = _HOURS_RE.search(ln)
            if hm:
                try:
                    hours_logged = min(24.0, float(hm.group(1)))
                except ValueError:
                    pass
                if re.match(r"^(?:hours(?:\s+logged)?|total\s+hours)\s*[:\-]", ln, re.IGNORECASE):
                    continue

            field_m = _FIELD_RE.match(ln)
            if field_m:
                key = field_m.group(1).lower()
                val = field_m.group(2).strip()
                if key == "project":
                    section = "project"
                    if val:
                        projects.append(val)
                elif key in ("pending", "remaining", "in progress"):
                    section = "pending"
                    if val:
                        pending.append(val)
                elif key.startswith(("next", "plan", "tomorrow", "commitment")):
                    section = "next"
                    if val:
                        next_commitments.append(val)
                elif key.startswith(("blocked", "blocker", "impediment", "issue")):
                    section = "blockers"
                    if val:
                        blockers.append(val)
                else:
                    section = "completed"
                    if val:
                        completed.append(val)
                continue

            clean_ln = ln.lstrip("-•* ")
            if section == "pending":
                pending.append(clean_ln)
            elif section == "next":
                next_commitments.append(clean_ln)
            elif section == "blockers":
                blockers.append(clean_ln)
            elif section == "project":
                projects.append(clean_ln)
            else:
                completed.append(clean_ln)

        if hours_logged is None:
            inline_m = _INLINE_HOURS_RE.search("\n".join(body_lines))
            if inline_m:
                try:
                    val = float(inline_m.group(1))
                    if 0 <= val <= 24:
                        hours_logged = val
                except ValueError:
                    pass

        proj_str = ", ".join(projects).strip() or None
        comp_str = "\n".join(completed).strip() or None
        pend_str = "\n".join(pending).strip() or None
        next_str = "\n".join(next_commitments).strip() or pend_str
        blocker_text = "\n".join(blockers).strip() or None
        if blocker_text and _NO_BLOCKER_RE.match(blocker_text):
            blocker_text = None

        missing = _compute_missing(proj_str, comp_str, pend_str, next_str)

        items.append(
            ParsedEodItem(
                raw_author=author_name,
                raw_code=author_code,
                project_name=proj_str,
                completed_tasks=comp_str,
                pending_tasks=pend_str,
                planned_next=next_str,
                next_day_commitments=next_str,
                blockers=blocker_text,
                hours_logged=hours_logged,
                missing_information=missing,
                raw_text=f"Employee: {author_raw}\n" + "\n".join(body_lines),
            )
        )

    return items


def parse_bulk_eod_csv(csv_bytes: bytes) -> list[ParsedEodItem]:
    """Parse a CSV file containing employee EOD updates."""
    df = pd.read_csv(BytesIO(csv_bytes))
    if df.empty:
        return []
    df.columns = [re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_") for c in df.columns]

    def pick(row, *keys) -> str | None:
        for k in keys:
            if k in df.columns and pd.notna(row[k]):
                s = str(row[k]).strip()
                if s and s.lower() != "nan":
                    return s
        return None

    items: list[ParsedEodItem] = []
    for _, row in df.iterrows():
        raw_code = pick(row, "employee_id", "emp_id", "employee_code", "code")
        raw_author = pick(row, "employee_name", "employee", "name", "author") or raw_code
        if not raw_author:
            continue
        proj = pick(row, "project", "project_name")
        comp = pick(row, "completed", "completed_tasks", "done")
        pend = pick(row, "pending", "pending_tasks", "remaining")
        next_c = pick(row, "next_day_commitments", "commitments", "next", "planned_next", "tomorrow") or pend
        blk = pick(row, "blocked", "blockers", "blocker", "issues")
        if blk and _NO_BLOCKER_RE.match(blk):
            blk = None
        hrs_raw = pick(row, "hours", "hours_logged", "working_hours")
        hrs = None
        if hrs_raw:
            try:
                hrs = min(24.0, max(0.0, float(hrs_raw)))
            except ValueError:
                hrs = None

        missing = _compute_missing(proj, comp, pend, next_c)
        raw_txt = f"Employee: {raw_author}\nProject: {proj or '-'}\nCompleted: {comp or '-'}\nPending: {pend or '-'}\nBlocked: {blk or 'None'}"
        items.append(
            ParsedEodItem(
                raw_author=raw_author,
                raw_code=raw_code,
                project_name=proj,
                completed_tasks=comp,
                pending_tasks=pend,
                planned_next=next_c,
                next_day_commitments=next_c,
                blockers=blk,
                hours_logged=hrs,
                missing_information=missing,
                raw_text=raw_txt,
            )
        )
    return items
