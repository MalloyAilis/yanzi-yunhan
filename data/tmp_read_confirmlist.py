# -*- coding: utf-8 -*-
import json
from pathlib import Path

d = json.loads(Path(r"C:\Users\Ailis\bpbc-tool\data\recon\confirm_full_map.json").read_text(encoding="utf-8"))
cl = d.get("pages", {}).get("confirm_list", {})
print("url:", cl.get("url"))
print("buttons:", cl.get("buttons"))
print("inputs:")
for x in cl.get("inputs", []):
    print("  ", x.get("label"), "| ph:", x.get("ph"), "| type:", x.get("type"))
print("selects:", cl.get("selects"))
print("tables_keys:", list(cl.keys()))
