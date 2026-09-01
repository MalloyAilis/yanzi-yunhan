# -*- coding: utf-8 -*-
import json
from pathlib import Path

d = json.loads(Path(r"C:\Users\Ailis\bpbc-tool\data\recon\confirm_full_map.json").read_text(encoding="utf-8"))
cl = d.get("pages", {}).get("confirm_list", {})
print("table_headers:", json.dumps(cl.get("table_headers"), ensure_ascii=False))
print("row_ops:", json.dumps(cl.get("row_ops"), ensure_ascii=False)[:400])
print("status_options:", json.dumps(cl.get("status_options"), ensure_ascii=False))
print("dialogs:")
for dl in cl.get("dialogs", []):
    print("  ", json.dumps(dl, ensure_ascii=False)[:200])
