# -*- coding: utf-8 -*-
"""按时间顺序打印 walkthrough 帧的 URL 与按钮变化, 还原用户真实操作流"""
import json
from pathlib import Path

d = json.load(open(Path(__file__).resolve().parents[1] / "data" / "recon" / "walkthrough.json", encoding="utf-8"))
prev = None
for f in d["frames"]:
    url = f["url"].split("#")[-1][:50]
    btns = sorted(set([b for b in f.get("buttons", []) if len(b) <= 8]))
    key = (url, tuple(btns))
    if key != prev:
        print(f"{f['ts'][11:19]} #{url} | {btns}")
        prev = key
