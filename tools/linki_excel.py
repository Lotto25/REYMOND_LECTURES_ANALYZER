"""Dodaje odsyłacze do PDF jako natywne linki w gotowym arkuszu."""

import json
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


SHEET = "xl/worksheets/sheet1.xml"
RELS = "xl/worksheets/_rels/sheet1.xml.rels"
SPREADSHEET = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
OFFICE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_REL = "http://schemas.openxmlformats.org/package/2006/relationships"


def insert_links(report_path, filename):
    evidence = json.loads(report_path.read_text(encoding="utf-8"))["evidence"]
    if not evidence:
        return
    with tempfile.TemporaryDirectory(dir=filename.parent) as temp:
        updated = Path(temp) / filename.name
        with zipfile.ZipFile(filename) as source, zipfile.ZipFile(updated, "w", zipfile.ZIP_DEFLATED) as result:
            sheet = ET.fromstring(source.read(SHEET))
            relationships = ET.fromstring(source.read(RELS))
            if sheet.find(f"{{{SPREADSHEET}}}hyperlinks") is not None:
                raise ValueError("Arkusz ma już dodane odsyłacze.")
            links = ET.Element(f"{{{SPREADSHEET}}}hyperlinks")
            before = {"printOptions", "pageMargins", "pageSetup", "headerFooter",
                      "rowBreaks", "colBreaks", "drawing", "legacyDrawing", "tableParts", "extLst"}
            position = next((i for i, element in enumerate(sheet) if element.tag.split("}")[-1] in before),
                            len(sheet))
            sheet.insert(position, links)
            for number, row in enumerate(evidence, start=6):
                link_id = f"rIdPdfPage{number}"
                ET.SubElement(links, f"{{{SPREADSHEET}}}hyperlink",
                              {"ref": f"H{number}", f"{{{OFFICE_REL}}}id": link_id})
                ET.SubElement(relationships, f"{{{PACKAGE_REL}}}Relationship", {
                    "Id": link_id, "Type": f"{OFFICE_REL}/hyperlink", "Target": row[7], "TargetMode": "External",
                })
            ET.register_namespace("", SPREADSHEET)
            ET.register_namespace("r", OFFICE_REL)
            for item in source.infolist():
                if item.filename == SHEET:
                    content = ET.tostring(sheet, encoding="utf-8", xml_declaration=True)
                elif item.filename == RELS:
                    content = ET.tostring(relationships, encoding="utf-8", xml_declaration=True)
                else:
                    content = source.read(item)
                result.writestr(item, content)
        updated.replace(filename)


if __name__ == "__main__":
    insert_links(Path(sys.argv[1]), Path(sys.argv[2]))
