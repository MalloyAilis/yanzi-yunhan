# -*- coding: utf-8 -*-
"""提取 walkthrough.json 中 #/confirm/make 页面的完整字段结构到 clean 文本文件"""
import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
WALK = BASE / "data" / "recon" / "walkthrough.json"
OUT = BASE / "data" / "recon" / "make_fields_clean.txt"


def _clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def main():
    d = json.load(open(WALK, encoding="utf-8"))
    frames = d["frames"]
    lines = []
    # 收集 confirm/make 帧
    mk = [f for f in frames if "/confirm/make" in f["url"]]
    lines.append(f"#/confirm/make 帧数: {len(mk)}")
    if not mk:
        lines.append("未找到 make 帧")
        Path(OUT).write_text("\n".join(lines), encoding="utf-8")
        return
    best = max(mk, key=lambda f: len(f["inputs"]) + len(f["radios"]) + len(f["checkboxes"]))
    lines.append(f"代表帧 URL: {best['url']}")
    lines.append("")
    lines.append("=== 输入框 ===")
    for x in best["inputs"]:
        lines.append(f"  type={x.get('type','?'):8s} label={x.get('label','')!r} placeholder={x.get('placeholder','')!r} value={x.get('value','')!r}")
    lines.append("")
    lines.append("=== 单选 ===")
    for r in best["radios"]:
        lines.append(f"  label={r.get('label','')!r} value={r.get('value','')!r} checked={r.get('checked')}")
    lines.append("")
    lines.append("=== 复选 ===")
    for c in best["checkboxes"]:
        lines.append(f"  label={c.get('label','')!r} checked={c.get('checked')}")
    lines.append("")
    lines.append("=== 按钮 ===")
    lines.append(f"  {best.get('buttons', [])}")
    lines.append("")
    lines.append("=== 页面正文(前1500) ===")
    lines.append(best.get("body", "")[:1500])
    Path(OUT).write_text("\n".join(lines), encoding="utf-8")
    print(f"已写入 {OUT}")


if __name__ == "__main__":
    main()
