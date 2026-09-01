# -*- coding: utf-8 -*-
"""分析 walkthrough.json: 提炼制函向导各步字段结构, 供构建 make_letter_fields"""
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
WALK = BASE / "data" / "recon" / "walkthrough.json"


def _clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def main():
    with open(WALK, encoding="utf-8") as f:
        d = json.load(f)
    frames = d["frames"]
    print(f"总帧数: {d['count']}")

    # 按 URL 分组, 每组取有代表性的帧(输入框最多的那帧)
    by_url = {}
    for fr in frames:
        u = fr["url"].split("#")[-1]
        by_url.setdefault(u, []).append(fr)

    for u, frs in by_url.items():
        print(f"\n{'='*70}\nURL: #{u}  ({len(frs)}帧)")
        # 选输入框信息最全的一帧
        best = max(frs, key=lambda f: len(f["inputs"]) + len(f["radios"]))
        labels = sorted(set(x.get("label", "") for x in best["inputs"] if x.get("label")))
        placeholders = sorted(set(x.get("placeholder", "") for x in best["inputs"] if x.get("placeholder")))
        radio_labels = sorted(set(x.get("label", "") for x in best["radios"]))
        check_lbls = sorted(set(x.get("label", "") for x in best["checkboxes"]))
        buttons = sorted(set(best.get("buttons", [])))
        if labels:
            print("  表单label:", labels)
        if placeholders:
            print("  占位符:", placeholders)
        if radio_labels:
            print("  单选:", radio_labels)
        if check_lbls:
            print("  复选:", check_lbls)
        print("  按钮:", [b for b in buttons if len(b) <= 12])
        # 打印该URL首次出现的输入框明细(带type)
        seen = set()
        for x in best["inputs"]:
            key = (x.get("label", ""), x.get("placeholder", ""), x.get("type", ""))
            if key in seen:
                continue
            seen.add(key)
            print(f"    - {x.get('type','?'):8s} label={x.get('label','')!r} ph={x.get('placeholder','')!r}")
        for r in best["radios"]:
            print(f"    * radio label={r.get('label','')!r} value={r.get('value','')!r} checked={r.get('checked')}")


if __name__ == "__main__":
    main()
