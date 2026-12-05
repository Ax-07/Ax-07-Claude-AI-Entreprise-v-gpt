"""Exports of aggregates only; no paths or individual CRM records."""
import base64
import csv
import io
import json

def export_report(report,fmt):
    if fmt=="json":
        raw=json.dumps(report,ensure_ascii=False,sort_keys=True,allow_nan=False).encode("utf-8")
    elif fmt=="csv":
        out=io.StringIO(newline="")
        writer=csv.writer(out)
        writer.writerow(["schema_version","mode","currency","metric","value"])
        def walk(path,value):
            if isinstance(value,dict):
                for key in sorted(value): walk(path+"."+key if path else key,value[key])
            elif isinstance(value,list):
                for index,item in enumerate(value): walk(f"{path}[{index}]",item)
            else:
                if isinstance(value,str) and (value.lstrip().startswith(("=","+","-","@")) or value.startswith(("\t","\r","\n"))):
                    value="'"+value
                writer.writerow([report["schema_version"],"demo","EUR",path,value])
        walk("",report)
        raw=out.getvalue().encode("utf-8-sig")
    else: raise ValueError("Format indicateurs inconnu")
    return {"filename":"indicateurs-commerciaux-demo."+fmt,"data":base64.b64encode(raw).decode("ascii")}
