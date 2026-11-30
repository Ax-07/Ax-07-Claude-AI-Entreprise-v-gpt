"""Bounded XLSX profile. Optional local MIT openpyxl + PSF defusedxml; no external relationships."""
import csv
import io
import zipfile
import re

HEADER = ["email","name","source","opposed"]
ALLOWED = {
    "[Content_Types].xml","_rels/.rels","docProps/app.xml","docProps/core.xml",
    "xl/workbook.xml","xl/_rels/workbook.xml.rels","xl/worksheets/sheet1.xml",
    "xl/styles.xml","xl/theme/theme1.xml","xl/sharedStrings.xml",
}
REQUIRED = {"[Content_Types].xml","_rels/.rels","xl/workbook.xml",
            "xl/_rels/workbook.xml.rels","xl/worksheets/sheet1.xml"}


def dependencies():
    try:
        import openpyxl
        from defusedxml import ElementTree
    except ImportError as e:
        raise ValueError("Excel nécessite les dépendances locales openpyxl et defusedxml") from e
    return openpyxl, ElementTree


def inspect(data, columns=4):
    if columns not in (3,4): raise ValueError("Invalid workbook profile")
    _, xml = dependencies()
    if not isinstance(data,bytes) or len(data)>1_000_000:
        raise ValueError("Invalid XLSX size")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members=archive.infolist()
            names={m.filename for m in members}
            if len(members)!=len(names) or not REQUIRED <= names or not names <= ALLOWED:
                raise ValueError("Unsupported workbook parts")
            if sum(m.file_size for m in members)>8_000_000 or any(
                    m.flag_bits & 1 or m.file_size>4_000_000 for m in members):
                raise ValueError("Unsafe XLSX archive")
            for m in members:
                root=xml.fromstring(archive.read(m),forbid_dtd=True,forbid_entities=True,forbid_external=True)
                if m.filename=="xl/worksheets/sheet1.xml":
                    for row in root.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row"):
                        if any(c.attrib.get("r","")[1:]!=row.attrib.get("r") for c in row if c.tag.endswith("}c")):
                            raise ValueError("Worksheet cell/row mismatch")
                seen_rows, seen_cells = set(), set()
                for node in root.iter():
                    tag=node.tag.rsplit("}",1)[-1]
                    if tag in {"f","definedName","externalReference","hyperlink","drawing","oleObject","mergeCell"}:
                        raise ValueError("Active or unsupported workbook content")
                    if tag=="row":
                        r=node.attrib.get("r","")
                        if not r.isdigit() or not 1<=int(r)<=1001 or r in seen_rows:
                            raise ValueError("Invalid worksheet row")
                        seen_rows.add(r)
                    if tag=="c" and not re.fullmatch(r"[A-"+chr(64+columns)+r"][1-9][0-9]{0,3}",node.attrib.get("r","")):
                        raise ValueError("Invalid worksheet cell")
                    if tag=="c":
                        addr=node.attrib["r"]
                        if int(addr[1:])>1001 or addr in seen_cells:
                            raise ValueError("Invalid worksheet cell")
                        seen_cells.add(addr)
                    if tag=="Relationship":
                        target=node.attrib.get("Target","")
                        if node.attrib.get("TargetMode","Internal")!="Internal" or ":" in target or "\\" in target or ".." in target.split("/") or target.startswith("//"):
                            raise ValueError("External or unsafe relationship")
    except Exception as e:
        raise ValueError("Invalid workbook") from e


def to_csv(data, columns=4):
    openpyxl,_=dependencies()
    inspect(data,columns)
    try:
        book=openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
    except Exception as e:
        raise ValueError("Invalid workbook") from e
    try:
        if len(book.sheetnames)!=1:
            raise ValueError("Exactly one sheet required")
        sheet=book.active
        # The XML dimension is advisory; iterate actual cells with reset_dimensions.
        if (sheet.max_row or 0)>1001 or (sheet.max_column or 0)>columns:
            raise ValueError("Workbook limits exceeded")
        sheet.reset_dimensions()
        out=io.StringIO(newline="")
        writer=csv.writer(out)
        for i,row in enumerate(sheet.iter_rows()):
            if i>=1001 or len(row)!=columns:
                raise ValueError("Invalid worksheet size")
            values=[]
            for j,cell in enumerate(row):
                value=cell.value
                if cell.data_type=="f":
                    raise ValueError("Formula refused")
                if columns==4 and j==3 and i>0 and type(value) is int and value in (0,1):
                    value=str(value)
                if columns==4 and value is None and j==1 and i>0:
                    value=""
                if not isinstance(value,str):
                    raise ValueError("Only text cells accepted")
                values.append(value)
            writer.writerow(values)
        return out.getvalue().encode("utf-8")
    finally:
        book.close()


def import_xlsx(crm,data):
    return crm.import_csv(to_csv(data))


def export_xlsx(crm):
    openpyxl,_=dependencies()
    book=openpyxl.Workbook()
    try:
        sheet=book.active
        sheet.title="Contacts"
        for row in csv.reader(io.StringIO(crm.export_csv().decode("utf-8"))):
            sheet.append(row)
            for cell in sheet[sheet.max_row]:
                cell.data_type="s"
        out=io.BytesIO()
        book.save(out)
        data=out.getvalue()
        if len(data)>1_000_000:
            raise ValueError("Export size exceeded")
        return data
    finally:
        book.close()
