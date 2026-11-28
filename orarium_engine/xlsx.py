# ============================================================================
# ORARIUM ENGINE  ·  PHASE 07 / 20  ·  Read-only workbook reader
# File: xlsx.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Read the university spreadsheet without mutating it and without third-party packages.
#
# DESIGN NOTES
# - Uses zipfile + ElementTree so the engine runs on a bare Python install.
# - Kept deliberately read-only: the Excel file is evidence, not a database.
# ============================================================================

"""Minimal read-only XLSX reader using only the standard library.

Returns, for each sheet, a mapping ``(column, row) -> value`` with 1-based
column and row numbers.  This avoids an openpyxl dependency and works for the
university workbook.
"""

from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
M = "{%s}" % NS_MAIN


# --- PHASE 07 · def _col_number: engine stage marker ---


def _col_number(ref: str) -> tuple[int, int]:
    m = re.match(r"([A-Z]+)(\d+)", ref)
    if not m:
        raise ValueError(f"bad cell reference {ref}")
    col = 0
    for ch in m.group(1):
        col = col * 26 + (ord(ch) - 64)
    return col, int(m.group(2))


# --- PHASE 07 · def read_workbook: engine stage marker ---


def read_workbook(path: str | Path) -> dict[str, dict[tuple[int, int], object]]:
    z = zipfile.ZipFile(path)

    # shared strings
    shared: list[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root.findall(f"{M}si"):
            shared.append("".join(t.text or "" for t in si.iter(f"{M}t")))

    # workbook sheet name -> target file
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    rid_to_target = {
        rel.attrib["Id"]: rel.attrib["Target"]
        for rel in rels.findall(f"{{{NS_PKG_REL}}}Relationship")
    }
    sheets: dict[str, str] = {}
    for sheet in wb.find(f"{M}sheets"):
        name = sheet.attrib["name"]
        rid = sheet.attrib[f"{{{NS_REL}}}id"]
        target = rid_to_target[rid].lstrip("/")
        if not target.startswith("xl/"):
            target = "xl/" + target
        sheets[name] = target

    out: dict[str, dict[tuple[int, int], object]] = {}
    for name, target in sheets.items():
        root = ET.fromstring(z.read(target))
        cells: dict[tuple[int, int], object] = {}
        for c in root.iter(f"{M}c"):
            ref = c.attrib.get("r")
            if not ref:
                continue
            cell_type = c.attrib.get("t")
            v = c.find(f"{M}v")
            inline = c.find(f"{M}is")
            value: object | None = None
            if cell_type == "s" and v is not None:
                value = shared[int(v.text)]
            elif cell_type == "inlineStr" and inline is not None:
                value = "".join(t.text or "" for t in inline.iter(f"{M}t"))
            elif v is not None:
                value = v.text
            if value is None:
                continue
            if isinstance(value, str):
                value = value.strip()
                if not value:
                    continue
            cells[_col_number(ref)] = value
        out[name] = cells
    return out
