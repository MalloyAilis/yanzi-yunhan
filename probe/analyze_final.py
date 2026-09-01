# -*- coding: utf-8 -*-
"""分析确定版录制: 事件序列 + 每次状态变化"""
import json
import re
from pathlib import Path

d = json.load(open(Path(__file__).resolve().parents[1] / "data" / "recon" / "final_record.json", encoding="utf-8"))
print(f"总记录: {len(d)}")

for item in d:
    if "evt" in item:
        e = item["evt"]
        ts = (e.get("ts") or 0)
        mm = ts % 60000 // 1000
        print(f"[{mm:02d}s] {e.get('type')} <{e.get('tag')}> text={e.get('text','')[:36]!r} ph={e.get('ph','')!r} val={e.get('val','')[:26]!r}")
        if e.get("outer"):
            print(f"        OUTER: {e['outer'][:150]!r}")
    elif "st" in item:
        st = item["st"]
        # 只在面板有变化或字段值得变化时打印
        vis_panels = [(p["sel"], p["text"][:60]) for p in st.get("panels", []) if p.get("visible")]
        fields = [(f["ph"] or "?", f["v"]) for f in st.get("fields", []) if f.get("v")]
        if vis_panels or fields:
            print(f"  STATE url={st['url'].split('#')[-1][:35]}")
            for s, t in vis_panels[:4]:
                print(f"    PANEL[{s}] vis: {t!r}")
            print(f"    FIELDS: {fields[:20]}")
