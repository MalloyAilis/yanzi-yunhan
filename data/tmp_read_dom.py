# -*- coding: utf-8 -*-
import json
from pathlib import Path

p = Path(r"C:\Users\Ailis\bpbc-tool\data\recon\batch_make_dom.json")
d = json.loads(p.read_text(encoding="utf-8"))
print("=== sample (card head node) ===")
print(d["dom"].get("sample", "")[:1500])
print()
print("=== card_html ===")
print(d.get("card_html", "")[:4000])
