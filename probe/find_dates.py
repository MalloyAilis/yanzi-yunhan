# -*- coding: utf-8 -*-
"""从 event_record.json 找日期输入框的结构"""
import json
import re
from pathlib import Path

d = json.load(open(Path(__file__).resolve().parents[1] / "data" / "recon" / "event_record.json", encoding="utf-8"))

# 找 click/input 事件里 placeholder 含 日期/开始/结束 的
seen = set()
for item in d:
    e = item.get("event") or item.get("evt")
    if not e:
        continue
    ph = e.get("ph", "") or ""
    if ("日期" in ph) or ("开始" in ph) or ("结束" in ph) or (e.get("val") and re.search(r"20\d\d-", e.get("val", ""))):
        key = (e.get("type"), ph, e.get("val", ""))
        if key in seen:
            continue
        seen.add(key)
        print(f"{e.get('type')} <{e.get('tag')}> ph={ph!r} val={e.get('val','')[:30]!r}")
        if e.get("outer"):
            print(f"   OUTER: {e['outer'][:200]!r}")

# 也找状态帧里的日期字段
print("\n=== STATE 帧中含日期值的字段 ===")
sseen = set()
for item in d:
    st = item.get("st")
    if not st:
        continue
    for f in st.get("fields", []):
        v = str(f.get("v", ""))
        if re.search(r"20\d\d-\d\d-\d\d", v):
            key = (f.get("ph", ""), v)
            if key in sseen:
                continue
            sseen.add(key)
            print(f"ph={f.get('ph','')!r} v={v!r} ro={f.get('ro','')}")
