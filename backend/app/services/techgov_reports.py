"""Technology governance documents: meeting packs, minutes, board papers and the governance workbook.

PLACEHOLDER: minimal versions so the API and the demo export run end to end. To be replaced with the
full print-ready documents (see the module contract in the router and export_demo).
"""
from __future__ import annotations

import html
import io

import pandas as pd
from sqlalchemy.orm import Session


def _page(title: str, body: str) -> str:
    return f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>{html.escape(title)}</title></head><body>{body}</body></html>"


def meeting_pack_html(db: Session, meeting_id: int) -> str:
    from ..routers.techgov import meeting_detail
    d = meeting_detail(db, meeting_id)
    return _page(f"Meeting pack {d['meeting_ref']}", f"<h1>{html.escape(d['title'])}</h1>")


def minutes_html(db: Session, meeting_id: int) -> str:
    from ..routers.techgov import meeting_detail
    d = meeting_detail(db, meeting_id)
    return _page(f"Minutes {d['meeting_ref']}", "".join(f"<p>{html.escape(m['text'])}</p>" for m in d["minutes"]))


def board_paper_html(db: Session, group: str) -> str:
    return _page(f"Technology update {group}", f"<h1>Technology update ({html.escape(group)})</h1>")


def governance_workbook_xlsx(db: Session) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        pd.DataFrame([{"note": "placeholder"}]).to_excel(xw, sheet_name="Summary", index=False)
    return buf.getvalue()
