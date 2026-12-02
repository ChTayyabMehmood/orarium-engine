"""Minimal Excel (.xlsx) reading and writing using only the standard library.

Cells are exchanged as plain text or numbers. Formulas are never written, and
reading uses the cached value a spreadsheet application stored for a formula.
"""

from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree
from xml.sax.saxutils import escape, quoteattr

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
MAX_UNPACKED = 32 * 1024 * 1024
MAX_ROWS = 20_000
MAX_COLUMNS = 200
MAX_SHEETS = 50
_ILLEGAL_XML = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")


def _column_name(index: int) -> str:
    name = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def _column_index(reference: str) -> int:
    index = 0
    for char in reference:
        if not char.isalpha():
            break
        index = index * 26 + ord(char.upper()) - 64
    return index - 1


def _sheet_names(sheets: list[dict]) -> list[str]:
    names: list[str] = []
    for number, sheet in enumerate(sheets, 1):
        base = re.sub(r"[\[\]:*?/\\]", " ", str(sheet.get("name") or f"Sheet{number}")).strip("' ")
        name = base[:31] or f"Sheet{number}"
        suffix = 2
        while name.lower() in {n.lower() for n in names}:
            name = f"{base[:27]} {suffix}"
            suffix += 1
        names.append(name)
    return names


def _sheet_xml(rows: list[list], header_rows: set[int]) -> str:
    widths: dict[int, int] = {}
    body = []
    for r, row in enumerate(rows):
        cells = []
        for c, value in enumerate(row):
            if value is None or value == "":
                continue
            reference = f"{_column_name(c)}{r + 1}"
            style = ' s="1"' if r in header_rows else ' s="2"'
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                cells.append(f'<c r="{reference}"{style}><v>{value}</v></c>')
                length = len(str(value))
            else:
                text = _ILLEGAL_XML.sub("", str(value))[:32767]
                cells.append(f'<c r="{reference}" t="inlineStr"{style}>'
                             f'<is><t xml:space="preserve">{escape(text)}</t></is></c>')
                length = max((len(line) for line in text.split("\n")), default=0)
            widths[c] = max(widths.get(c, 8), min(length + 2, 40))
        body.append(f'<row r="{r + 1}">{"".join(cells)}</row>')
    columns = "".join(f'<col min="{c + 1}" max="{c + 1}" width="{w}" customWidth="1"/>'
                      for c, w in sorted(widths.items()))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<worksheet xmlns="{NS[1:-1]}">'
            '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
            + (f"<cols>{columns}</cols>" if columns else "")
            + f'<sheetData>{"".join(body)}</sheetData>'
            '<pageMargins left="0.3" right="0.3" top="0.4" bottom="0.4" header="0" footer="0"/>'
            '<pageSetup paperSize="9" orientation="landscape" fitToWidth="1" fitToHeight="0"/>'
            "</worksheet>")


def write_workbook(sheets: list[dict]) -> bytes:
    """Build a workbook from ``[{"name", "rows", "headerRows"?}]``."""
    if not isinstance(sheets, list) or not 0 < len(sheets) <= MAX_SHEETS:
        raise ValueError(f"A workbook needs between 1 and {MAX_SHEETS} sheets.")
    for sheet in sheets:
        rows = sheet.get("rows") if isinstance(sheet, dict) else None
        if (not isinstance(rows, list) or len(rows) > MAX_ROWS
                or any(not isinstance(row, list) or len(row) > MAX_COLUMNS for row in rows)):
            raise ValueError("Each sheet needs a list of rows within the size limits.")
    names = _sheet_names(sheets)
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    package = "http://schemas.openxmlformats.org/package/2006"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    ml = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    parts = {
        "[Content_Types].xml": head + f'<Types xmlns="{package}/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{ml}.sheet.main+xml"/>'
        f'<Override PartName="/xl/styles.xml" ContentType="{ml}.styles+xml"/>'
        + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{ml}.worksheet+xml"/>'
                  for i in range(1, len(sheets) + 1)) + "</Types>",
        "_rels/.rels": head + f'<Relationships xmlns="{package}/relationships">'
        f'<Relationship Id="rId1" Type="{office}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": head + f'<workbook xmlns="{NS[1:-1]}" xmlns:r="{office}"><sheets>'
        + "".join(f'<sheet name={quoteattr(name)} sheetId="{i}" r:id="rId{i}"/>'
                  for i, name in enumerate(names, 1)) + "</sheets></workbook>",
        "xl/_rels/workbook.xml.rels": head + f'<Relationships xmlns="{package}/relationships">'
        + "".join(f'<Relationship Id="rId{i}" Type="{office}/worksheet" Target="worksheets/sheet{i}.xml"/>'
                  for i in range(1, len(sheets) + 1))
        + f'<Relationship Id="rId{len(sheets) + 1}" Type="{office}/styles" Target="styles.xml"/>'
        "</Relationships>",
        "xl/styles.xml": head + f'<styleSheet xmlns="{NS[1:-1]}">'
        '<fonts count="2"><font><sz val="10"/><name val="Calibri"/></font>'
        '<font><b/><sz val="10"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="3"><xf/>'
        '<xf fontId="1" applyFont="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
        '<xf applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
        "</cellXfs></styleSheet>",
    }
    for i, sheet in enumerate(sheets, 1):
        parts[f"xl/worksheets/sheet{i}.xml"] = _sheet_xml(sheet["rows"], set(sheet.get("headerRows", [0])))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, text in parts.items():
            archive.writestr(path, text.encode("utf-8"))
    return buffer.getvalue()


def _parse(archive: zipfile.ZipFile, path: str):
    data = archive.read(path)
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ValueError("Workbook XML must not declare document types or entities.")
    return ElementTree.fromstring(data)


def _text(element) -> str:
    # Rich text is split into runs; phonetic hints are not part of the value.
    parts = [t.text or "" for t in element.findall(f"{NS}t")]
    parts += [t.text or "" for t in element.findall(f"{NS}r/{NS}t")]
    return "".join(parts)


def read_workbook(data: bytes) -> list[dict]:
    """Return ``[{"name", "rows"}]`` with every cell as text."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_UNPACKED:
                raise ValueError("Workbook is too large.")
            files = set(archive.namelist())
            shared = ([_text(item) for item in _parse(archive, "xl/sharedStrings.xml").findall(f"{NS}si")]
                      if "xl/sharedStrings.xml" in files else [])
            targets = {rel.get("Id"): rel.get("Target")
                       for rel in _parse(archive, "xl/_rels/workbook.xml.rels")}
            sheets = []
            for sheet in _parse(archive, "xl/workbook.xml").iter(f"{NS}sheet"):
                if len(sheets) >= MAX_SHEETS:
                    break
                target = targets[sheet.get(REL_ID)]
                path = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
                sheets.append({"name": sheet.get("name"), "rows": _rows(_parse(archive, path), shared)})
            return sheets
    except (zipfile.BadZipFile, KeyError, IndexError, ElementTree.ParseError) as exc:
        raise ValueError(f"Not a readable .xlsx workbook ({exc.__class__.__name__}).") from exc


def _rows(root, shared: list[str]) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in root.iter(f"{NS}row"):
        number = int(row.get("r", len(rows) + 1))
        if not 1 <= number <= MAX_ROWS:
            raise ValueError(f"Sheets are limited to {MAX_ROWS} rows.")
        while len(rows) < number:
            rows.append([])
        values = rows[number - 1]
        for cell in row.findall(f"{NS}c"):
            reference = cell.get("r")
            column = _column_index(reference) if reference else len(values)
            if not 0 <= column < MAX_COLUMNS:
                raise ValueError(f"Sheets are limited to {MAX_COLUMNS} columns.")
            kind = cell.get("t", "n")
            if kind == "inlineStr":
                inline = cell.find(f"{NS}is")
                value = _text(inline) if inline is not None else ""
            else:
                value = cell.findtext(f"{NS}v") or ""
                if kind == "s" and value:
                    value = shared[int(value)]
                elif kind == "e":
                    raise ValueError(f"Cell {reference} contains a spreadsheet error {value}.")
                elif kind == "n" and value.endswith(".0"):
                    value = value[:-2]
            values.extend([""] * (column + 1 - len(values)))
            values[column] = value
    return rows
