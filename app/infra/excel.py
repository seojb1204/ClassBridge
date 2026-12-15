"""엑셀 내보내기. 원문은 DB에 유지하고 파일 형식에 맞춰 표시한다."""
from __future__ import annotations

import re
from io import BytesIO
from typing import Iterable, Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

DANGEROUS_PREFIX = ("=", "+", "-", "@", "\t", "\r", "\n")
# XML 1.0 cannot represent these code points. Tabs and line breaks are valid.
UNSUPPORTED = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
LEADING_SPACE = re.compile(r"^[\s\u200b-\u200f\ufeff]+")
WIDTHS = {"상담 시작": 21, "상담 종료": 21, "이름": 18, "장소": 24, "신청 주제": 40, "이메일": 34,
          "교수자 전용 상담 기록": 52, "학번": 18, "상태": 24, "선택지": 32, "문항": 46}


def printable_text(value: str) -> str:
    return UNSUPPORTED.sub("\ufffd", value)


def sanitize_cell(value: object) -> object:
    if isinstance(value, str):
        value = printable_text(value)
        stripped = LEADING_SPACE.sub("", value)
        if value.startswith(DANGEROUS_PREFIX) or stripped.startswith(DANGEROUS_PREFIX):
            return "'" + value
    return value


def build_workbook(sheets: Sequence[tuple[str, Sequence[str], Iterable[Sequence[object]]]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    header_font = Font(name="맑은 고딕", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="66351F")
    wrapped = Alignment(vertical="top", wrap_text=True)
    for title, header, rows in sheets:
        ws = wb.create_sheet(title=title[:31])
        ws.freeze_panes = "A2"
        ws.print_title_rows = "1:1"
        ws.append([sanitize_cell(h) for h in header])
        for cell, label in zip(ws[1], header, strict=True):
            cell.font = header_font
            cell.fill = header_fill
            ws.column_dimensions[cell.column_letter].width = 38 if title == "응답" else WIDTHS.get(label, 16)
        for row in rows:
            ws.append([sanitize_cell(v) for v in row])
        ws.auto_filter.ref = ws.dimensions
        # Keep student numbers and dates as text, even if a viewer guesses a number or formula.
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                    cell.alignment = wrapped
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
