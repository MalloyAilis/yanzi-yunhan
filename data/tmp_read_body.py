# -*- coding: utf-8 -*-
import json
from pathlib import Path

p = Path(r"C:\Users\Ailis\bpbc-tool\data\recon\batch_make_form.json")
d = json.loads(p.read_text(encoding="utf-8"))
b = d["pages"]["batch_form"]
print(b["body"])
