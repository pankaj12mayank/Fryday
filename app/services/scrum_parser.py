"""Scrum PDF & Excel intelligent extraction (Google Sheets tables, text layouts, and scanned PDF OCR)."""

from dataclasses import dataclass
from datetime import date
from io import BytesIO
import re
from typing import cast
from dateutil import parser as date_parser
import pandas as pd
from PIL import Image
import pymupdf as fitz  # PyMuPDF


@dataclass
class ParsedScrumItem:
    raw_employee_name: str
    raw_employee_code: str | None
    project_name: str | None
    task_description: str | None
    assigned_tasks: str | None
    yesterday_work: str | None
    today_plan: str | None
    completed_tasks: str | None
    pending_tasks: str | None
    delivery_date: date | None
    task_status: str | None
    blockers: str | None
    has_blocker: bool
    attendance_flag: str
    extraction_confidence: float
    extraction_method: str  # table | text | ocr | excel
    needs_review: bool
    raw_text: str


_NO_BLOCKER_RE = re.compile(r"^(none|nil|n/?a|no\s+blockers?|nothing|no|-+|0)$", re.IGNORECASE)
_NO_TASK_RE = re.compile(r"^(na|n/?a|nil|none|-+)$", re.IGNORECASE)
_CODE_PREFIX_RE = re.compile(r"^\[?([A-Za-z]{1,6}[-_]?\d{1,6})\]?\s*[-:|]?\s*(.+)$")
_PROJECT_LINE_RE = re.compile(r"(?:project\s*[–:\-]\s*|^\s*([A-Za-z][A-Za-z0-9 &]{1,32})\s+(?:project|module)\b)", re.IGNORECASE)

_HEADER_PATTERNS = [
    re.compile(r"^(?:employee(?:\s+name)?|member|developer|resource|name)\s*[:\-]\s*(.+)$", re.IGNORECASE),
    re.compile(r"^(?:#{1,4}\s*|\*\*|\d+[.)]\s+)(.+?)(?:\*\*)?$"),
    re.compile(r"^(\[?[A-Za-z]{1,6}[-_]?\d{1,6}\]?\s*[-:|]\s*[A-Za-z].+)$"),
    re.compile(r"^[-=]{2,}\s*(.+?)\s*[-=]{2,}$"),
]

_SECTION_FIELD_RE = re.compile(
    r"^(project|yesterday|done|completed|previous|today|assigned|pending|plan|next|working\s+on|blockers?|adhocs?(?:/hurdels|/hurdles)?|hurdles?|impediments?|issues?|delivery(?:\s+date)?|expected(?:\s+date)?|status|attendance)\s*[:\-]\s*(.*)$",
    re.IGNORECASE,
)


def _extract_code_and_name(header_text: str) -> tuple[str | None, str]:
    clean = header_text.strip().strip("*#").strip()
    paren_match = re.match(r"^(.+?)\s*\(([A-Za-z]{1,6}[-_]?\d{1,6})\)$", clean)
    if paren_match:
        return paren_match.group(2).strip(), paren_match.group(1).strip()

    prefix_match = _CODE_PREFIX_RE.match(clean)
    if prefix_match:
        return prefix_match.group(1).strip(), prefix_match.group(2).strip()

    return None, clean


def _is_meaningful_blocker(text: str | None) -> bool:
    if not text:
        return False
    stripped = text.strip(" .:-")
    if not stripped:
        return False
    return not bool(_NO_BLOCKER_RE.match(stripped))


def _clean_cell(val: str | None) -> str:
    if not val:
        return ""
    return re.sub(r"\s+", " ", str(val).replace("\r", "\n")).strip()


def _clean_multiline_cell(val: str | None) -> str:
    if not val:
        return ""
    lines = [ln.strip() for ln in str(val).splitlines() if ln.strip()]
    return "\n".join(lines)


def _parse_date_safe(val: str | None) -> date | None:
    if not val:
        return None
    for chunk in str(val).splitlines():
        s = chunk.strip()
        if not s or _NO_TASK_RE.match(s):
            continue
        if re.match(r"^\d{4}-\d{2}-\d{2}", s):
            try:
                return date.fromisoformat(s[:10])
            except ValueError:
                pass
        try:
            return date_parser.parse(s, dayfirst=True).date()
        except Exception:
            continue
    return None


def _infer_project_name(*texts: str | None) -> str | None:
    combined = "\n".join(t for t in texts if t)
    if not combined:
        return None
    for ln in combined.splitlines():
        m = re.search(r"PROJECT\s*[–:\-]\s*([A-Za-z0-9 &_-]{2,45})", ln, re.IGNORECASE)
        if m:
            return m.group(1).strip(" -–:(")
        m2 = re.search(r"\b([A-Z][A-Za-z0-9]{2,25})\s+[Pp]roject\b", ln)
        if m2:
            return m2.group(1).strip()
        m3 = re.match(r"^([A-Za-z][A-Za-z0-9]{2,20})\s*[–\-:]\s+", ln.strip())
        if m3 and m3.group(1).lower() not in ("fix", "test", "start", "work", "add", "handle", "continue"):
            return m3.group(1).strip()
    return None


def extract_text_from_pdf(pdf_bytes: bytes) -> tuple[str, str, float]:
    """Extract text via PyMuPDF, falling back to OCR via pytesseract on scanned image pages."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    pages: list[str] = []
    ocr_used = False
    try:
        for page_index in range(doc.page_count):
            page = doc.load_page(page_index)
            txt = page.get_text("text") or ""
            if len(txt.strip()) >= 25:
                pages.append(txt)
            else:
                # Scanned page fallback using PyMuPDF pixmap + pytesseract OCR
                try:
                    import pytesseract

                    pix = page.get_pixmap(dpi=220)
                    img = Image.open(BytesIO(pix.tobytes("png")))
                    ocr_txt = pytesseract.image_to_string(img) or ""
                    if ocr_txt.strip():
                        pages.append(ocr_txt)
                        ocr_used = True
                except Exception:
                    # OCR binary missing or page blank; keep empty safely
                    if txt.strip():
                        pages.append(txt)
    finally:
        doc.close()

    if ocr_used:
        return "\n".join(pages), "ocr", 0.65
    return "\n".join(pages), "text", 0.9


def _map_table_columns(header_row: list[str | None]) -> dict[str, int] | None:
    """Identify Google Sheets Scrum table column indexes from short header cells."""
    col_map: dict[str, int] = {}
    for idx, cell in enumerate(header_row):
        norm = re.sub(r"[^a-z0-9]+", " ", (cell or "").lower()).strip()
        if not norm or len(norm) > 36:
            continue
        if norm in ("members", "member", "employee", "employee name", "name", "developer", "resource"):
            col_map.setdefault("member", idx)
        elif norm in ("employee id", "emp id", "employee code", "emp code", "id", "code"):
            col_map.setdefault("code", idx)
        elif norm in ("project", "project name", "projects"):
            col_map.setdefault("project", idx)
        elif norm in ("designation", "role", "title"):
            col_map.setdefault("designation", idx)
        elif norm in ("today", "today s work", "todays work", "today plan", "plan", "assigned", "assigned tasks", "pending", "pending tasks"):
            col_map.setdefault("today", idx)
        elif norm in ("yesterday", "yesterday s work", "yesterdays work", "done", "completed", "completed tasks", "previous"):
            col_map.setdefault("yesterday", idx)
        elif any(k in norm for k in ("adhoc", "hurdel", "hurdle", "blocker", "impediment")):
            col_map.setdefault("blockers", idx)
        elif "expected" in norm or "due date" in norm or "delivery" in norm:
            col_map.setdefault("expected_date", idx)
        elif norm in ("status", "task status", "attendance", "state"):
            col_map.setdefault("status", idx)

    if ("member" in col_map or "code" in col_map) and ("today" in col_map or "yesterday" in col_map):
        return col_map
    return None


def _parse_google_sheets_tables(pdf_bytes: bytes) -> list[ParsedScrumItem]:
    """Extract Scrum rows from Google Sheets-exported PDF tables using PyMuPDF table detection."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    grouped: list[dict] = []
    current: dict | None = None

    try:
        for page_index in range(doc.page_count):
            page = doc.load_page(page_index)
            tables = page.find_tables()
            for tbl in tables.tables:
                rows = tbl.extract()
                if not rows:
                    continue
                col_map: dict[str, int] | None = None
                start_idx = 0
                for r_idx, row in enumerate(rows[:3]):
                    mapped = _map_table_columns(row)
                    if mapped:
                        col_map = mapped
                        start_idx = r_idx + 1
                        break
                if not col_map:
                    continue

                for row in rows[start_idx:]:
                    if _map_table_columns(row):
                        continue

                    def cell(key: str) -> str:
                        ci = col_map.get(key)
                        if ci is None or ci >= len(row):
                            return ""
                        return _clean_multiline_cell(row[ci])

                    member_raw = _clean_cell(row[col_map["member"]] if "member" in col_map and col_map["member"] < len(row) else "")
                    code_raw = _clean_cell(row[col_map["code"]] if "code" in col_map and col_map["code"] < len(row) else "")
                    proj_raw = cell("project")
                    desig = cell("designation")
                    today_txt = cell("today")
                    yest_txt = cell("yesterday")
                    blk_txt = cell("blockers")
                    exp_txt = cell("expected_date")
                    st_txt = cell("status")

                    if not any([member_raw, code_raw, today_txt, yest_txt, blk_txt, st_txt]):
                        continue

                    if member_raw or code_raw:
                        if current:
                            grouped.append(current)
                        current = {
                            "member": member_raw or code_raw,
                            "code": code_raw or None,
                            "projects": [],
                            "designation": desig,
                            "today": [],
                            "yesterday": [],
                            "blockers": [],
                            "expected_dates": [],
                            "statuses": [],
                        }

                    if current is None:
                        continue

                    if proj_raw and not _NO_TASK_RE.match(proj_raw):
                        current["projects"].append(proj_raw)
                    if today_txt and not _NO_TASK_RE.match(today_txt):
                        current["today"].append(today_txt)
                    if yest_txt and not _NO_TASK_RE.match(yest_txt):
                        current["yesterday"].append(yest_txt)
                    if blk_txt and _is_meaningful_blocker(blk_txt):
                        current["blockers"].append(blk_txt)
                    if exp_txt:
                        current["expected_dates"].append(exp_txt)
                    if st_txt:
                        current["statuses"].append(st_txt)
    finally:
        doc.close()

    if current:
        grouped.append(current)

    items: list[ParsedScrumItem] = []
    for g in grouped:
        code_from_name, name = _extract_code_and_name(g["member"])
        final_code = g["code"] or code_from_name
        today_str = "\n".join(g["today"]).strip() or None
        yest_str = "\n".join(g["yesterday"]).strip() or None
        blk_str = "\n".join(g["blockers"]).strip() or None
        statuses = ", ".join(dict.fromkeys(g["statuses"])) or None
        exp_dates = ", ".join(dict.fromkeys(g["expected_dates"])) or None
        delivery_dt = _parse_date_safe(exp_dates)
        project_name = ", ".join(dict.fromkeys(g["projects"])) or _infer_project_name(today_str, yest_str)

        combined_leave_check = " ".join([statuses or "", today_str or "", yest_str or ""]).lower()
        attendance_flag = "on_leave" if re.search(r"\bon\s+leave\b", combined_leave_check) else "present"

        desc_parts = []
        if today_str:
            desc_parts.append(f"Today: {today_str}")
        if yest_str:
            desc_parts.append(f"Yesterday: {yest_str}")
        task_desc = "\n".join(desc_parts) or None

        raw_parts = [f"Member: {g['member']}"]
        if final_code:
            raw_parts.append(f"Employee ID: {final_code}")
        if g["designation"]:
            raw_parts.append(f"Designation: {g['designation']}")
        if project_name:
            raw_parts.append(f"Project: {project_name}")
        if today_str:
            raw_parts.append(f"Today: {today_str}")
        if yest_str:
            raw_parts.append(f"Yesterday: {yest_str}")
        if blk_str:
            raw_parts.append(f"Adhocs/Hurdles: {blk_str}")
        if exp_dates:
            raw_parts.append(f"Expected Date: {exp_dates}")
        if statuses:
            raw_parts.append(f"Status: {statuses}")

        items.append(
            ParsedScrumItem(
                raw_employee_name=name,
                raw_employee_code=final_code,
                project_name=project_name,
                task_description=task_desc,
                assigned_tasks=today_str,
                yesterday_work=yest_str,
                today_plan=today_str,
                completed_tasks=yest_str,
                pending_tasks=today_str,
                delivery_date=delivery_dt,
                task_status=statuses,
                blockers=blk_str,
                has_blocker=bool(blk_str),
                attendance_flag=attendance_flag,
                extraction_confidence=0.96,
                extraction_method="table",
                needs_review=False,
                raw_text="\n".join(raw_parts),
            )
        )

    return items


def _looks_like_person_header(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 100:
        return None
    if _SECTION_FIELD_RE.match(stripped):
        return None
    lower = stripped.lower()
    if any(
        title in lower
        for title in ("daily scrum", "weekly scrum", "standup report", "scrum report", "generated on", "date:", "sprint:", "page ")
    ):
        return None

    for idx, pattern in enumerate(_HEADER_PATTERNS):
        m = pattern.match(stripped)
        if m:
            candidate = m.group(1).strip()
            if idx == 1 and re.match(r"^\d+[.)]", stripped):
                words = candidate.split()
                if len(words) > 5 or any(ch in candidate for ch in (".", "/", ";")):
                    return None
            if len(candidate) >= 2:
                return candidate
    return None


def parse_scrum_text(
    raw_text: str,
    *,
    extraction_method: str = "text",
    extraction_confidence: float = 0.9,
) -> list[ParsedScrumItem]:
    """Parse extracted text or OCR Scrum report into per-employee structured entries."""
    lines = [ln.rstrip() for ln in raw_text.splitlines()]
    blocks: list[tuple[str, list[str]]] = []
    current_header: str | None = None
    current_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        if stripped.count("|") >= 3 and not stripped.lower().startswith(("emp", "code", "name", "id")):
            parts = [p.strip() for p in stripped.split("|")]
            if len(parts) >= 4 and not all(set(p) <= {"-", "="} for p in parts):
                blocks.append((f"{parts[0]} - {parts[1]}", [f"Yesterday: {parts[2]}", f"Today: {parts[3]}", f"Blockers: {parts[4] if len(parts) > 4 else 'None'}"]))
                continue

        header_candidate = _looks_like_person_header(stripped)
        if header_candidate:
            if current_header and current_lines:
                blocks.append((current_header, current_lines))
            current_header = header_candidate
            current_lines = []
        elif current_header is not None:
            current_lines.append(stripped)

    if current_header and current_lines:
        blocks.append((current_header, current_lines))

    items: list[ParsedScrumItem] = []
    for header, body_lines in blocks:
        code, name = _extract_code_and_name(header)
        yesterday_parts: list[str] = []
        today_parts: list[str] = []
        pending_parts: list[str] = []
        blocker_parts: list[str] = []
        project_parts: list[str] = []
        delivery_dt: date | None = None
        task_status: str | None = None
        attendance_flag = "present"
        active_field: str | None = None

        for ln in body_lines:
            field_match = _SECTION_FIELD_RE.match(ln)
            if field_match:
                key = field_match.group(1).lower()
                val = field_match.group(2).strip()
                if key == "project":
                    active_field = "project"
                    if val:
                        project_parts.append(val)
                elif key in ("yesterday", "done", "completed", "previous"):
                    active_field = "yesterday"
                    if val:
                        yesterday_parts.append(val)
                elif key in ("today", "assigned", "plan", "next", "working on"):
                    active_field = "today"
                    if val:
                        today_parts.append(val)
                elif key == "pending":
                    active_field = "pending"
                    if val:
                        pending_parts.append(val)
                elif key.startswith(("blocker", "adhoc", "hurdle", "impediment", "issue")):
                    active_field = "blockers"
                    if val:
                        blocker_parts.append(val)
                elif key.startswith(("delivery", "expected")):
                    active_field = "delivery"
                    delivery_dt = delivery_dt or _parse_date_safe(val)
                elif key in ("status", "attendance"):
                    active_field = "status"
                    if val:
                        task_status = val
                    if any(w in val.lower() for w in ("leave", "absent", "off", "ooo")):
                        attendance_flag = "on_leave"
                continue

            if active_field == "yesterday":
                yesterday_parts.append(ln.lstrip("-•* "))
            elif active_field == "today":
                today_parts.append(ln.lstrip("-•* "))
            elif active_field == "pending":
                pending_parts.append(ln.lstrip("-•* "))
            elif active_field == "blockers":
                blocker_parts.append(ln.lstrip("-•* "))
            elif active_field == "project":
                project_parts.append(ln.lstrip("-•* "))
            else:
                today_parts.append(ln.lstrip("-•* "))

        yesterday_str = "\n".join(yesterday_parts).strip() or None
        today_str = "\n".join(today_parts).strip() or None
        pending_str = "\n".join(pending_parts).strip() or today_str
        blocker_str = "\n".join(blocker_parts).strip() or None
        has_blocker = _is_meaningful_blocker(blocker_str)
        project_name = ", ".join(project_parts).strip() or _infer_project_name(today_str, yesterday_str)
        task_desc = "\n".join(x for x in (today_str, yesterday_str) if x) or None

        needs_review = extraction_method == "ocr" or extraction_confidence < 0.75

        items.append(
            ParsedScrumItem(
                raw_employee_name=name,
                raw_employee_code=code,
                project_name=project_name,
                task_description=task_desc,
                assigned_tasks=today_str,
                yesterday_work=yesterday_str,
                today_plan=today_str,
                completed_tasks=yesterday_str,
                pending_tasks=pending_str,
                delivery_date=delivery_dt,
                task_status=task_status,
                blockers=blocker_str,
                has_blocker=has_blocker,
                attendance_flag=attendance_flag,
                extraction_confidence=extraction_confidence,
                extraction_method=extraction_method,
                needs_review=needs_review,
                raw_text=f"{header}\n" + "\n".join(body_lines),
            )
        )

    return items


def parse_scrum_pdf(pdf_bytes: bytes) -> list[ParsedScrumItem]:
    """Parse Scrum PDF preferring Google Sheets tables, falling back to text or OCR."""
    table_items = _parse_google_sheets_tables(pdf_bytes)
    if table_items:
        return table_items
    raw_text, method, conf = extract_text_from_pdf(pdf_bytes)
    return parse_scrum_text(raw_text, extraction_method=method, extraction_confidence=conf)


SCRUM_COLUMN_ALIASES: dict[str, set[str]] = {
    "employee_code": {"employee_id", "emp_id", "employee_code", "emp_code", "code", "id"},
    "employee_name": {"members", "member", "employee_name", "employee", "name", "full_name", "developer"},
    "project_name": {"project", "project_name", "projects"},
    "assigned_tasks": {"assigned", "assigned_tasks", "today", "plan", "todays_work"},
    "completed_tasks": {"completed", "completed_tasks", "yesterday", "done", "yesterdays_work"},
    "pending_tasks": {"pending", "pending_tasks"},
    "blockers": {"blockers", "blocker", "adhocs_hurdels", "adhocs", "hurdles", "impediments"},
    "delivery_date": {"delivery_date", "expected_date", "due_date"},
    "task_status": {"status", "task_status", "attendance"},
}


def parse_scrum_spreadsheet(
    file_bytes: bytes,
    *,
    filename: str,
    column_mapping: dict[str, str] | None = None,
) -> tuple[list[ParsedScrumItem], list[str], dict[str, str], list[dict]]:
    """Parse Scrum Excel (.xlsx/.xls) or CSV with auto/manual column mapping."""
    if filename.lower().endswith(".csv"):
        df = pd.read_csv(BytesIO(file_bytes))
    else:
        df = pd.read_excel(BytesIO(file_bytes), engine="openpyxl")

    if df.empty:
        return [], [], {}, [{"row": 0, "error": "Uploaded Scrum sheet has no rows."}]

    headers = [str(c) for c in df.columns]
    col_lookup: dict[str, str] = {}
    for raw_col in headers:
        nc = re.sub(r"[^a-z0-9]+", "_", raw_col.strip().lower()).strip("_")
        for canonical, aliases in SCRUM_COLUMN_ALIASES.items():
            if nc in aliases and canonical not in col_lookup:
                col_lookup[canonical] = raw_col

    if column_mapping:
        for canonical, user_col in column_mapping.items():
            if user_col and user_col in headers:
                col_lookup[canonical] = user_col

    if "employee_name" not in col_lookup and "employee_code" not in col_lookup:
        return [], headers, col_lookup, [{"row": 0, "error": "Missing Employee Name or Employee ID column."}]

    items: list[ParsedScrumItem] = []
    errors: list[dict] = []
    for idx, row in df.iterrows():
        row_num = int(cast(int, idx)) + 2

        def val(key: str) -> str:
            col = col_lookup.get(key)
            if col is None or pd.isna(row[col]):
                return ""
            return str(row[col]).strip()

        raw_code = val("employee_code") or None
        raw_name = val("employee_name") or (raw_code or "")
        if not raw_name:
            continue

        proj = val("project_name") or None
        assigned = val("assigned_tasks") or None
        completed = val("completed_tasks") or None
        pending = val("pending_tasks") or assigned
        blk = val("blockers") or None
        if blk and not _is_meaningful_blocker(blk):
            blk = None
        st = val("task_status") or None
        del_raw = val("delivery_date")
        del_dt = _parse_date_safe(del_raw) if del_raw else None
        if del_raw and del_dt is None:
            errors.append({"row": row_num, "employee": raw_name, "error": f"Invalid delivery date '{del_raw}'."})

        att_flag = "on_leave" if st and "leave" in st.lower() else "present"
        proj = proj or _infer_project_name(assigned, completed, pending)

        items.append(
            ParsedScrumItem(
                raw_employee_name=raw_name,
                raw_employee_code=raw_code,
                project_name=proj,
                task_description="\n".join(x for x in (assigned, completed) if x) or None,
                assigned_tasks=assigned,
                yesterday_work=completed,
                today_plan=assigned,
                completed_tasks=completed,
                pending_tasks=pending,
                delivery_date=del_dt,
                task_status=st,
                blockers=blk,
                has_blocker=bool(blk),
                attendance_flag=att_flag,
                extraction_confidence=1.0,
                extraction_method="excel",
                needs_review=False,
                raw_text=f"{raw_name} | Project: {proj or '-'} | Assigned: {assigned or '-'} | Completed: {completed or '-'}",
            )
        )

    return items, headers, col_lookup, errors
