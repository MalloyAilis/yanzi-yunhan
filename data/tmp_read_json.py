# -*- coding: utf-8 -*-
import json
from pathlib import Path

p = Path(r"C:\Users\Ailis\bpbc-tool\data\recon\batch_make_form.json")
d = json.loads(p.read_text(encoding="utf-8"))
print("pages:", list(d["pages"].keys()))
for name in ["batch_form", "batch_form_after_add"]:
    r = d["pages"][name]
    print(f"=== {name} ===")
    print("URL:", r["url"])
    print("按钮:", r["buttons"])
    print("表头:", r["table_headers"])
    print("输入框:")
    for i in r["inputs"]:
        print(f"   label={i['label']!r} ph={i['ph']!r} type={i['type']}")
    print()
print("=== dialog_text ===")
print(d.get("dialog_text", ""))
