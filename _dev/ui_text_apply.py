# -*- coding: utf-8 -*-
"""把「界面文字清单.xlsx」里填写的新文字回填到代码。

用法：
    .venv\\Scripts\\python.exe _dev\\ui_text_apply.py            # 预览（不写文件）
    .venv\\Scripts\\python.exe _dev\\ui_text_apply.py --write     # 实际写入

规则：
  - 只处理「新文字」非空的条目；留空=保持原文。
  - 跨行条目（同一段文字被拆在多个字符串字面量里）只替换第一个，
    其余清空（Python/Inno 字符串拼接，语法依然成立）。
  - 用户输入中的换行：Python 写成 \\n 转义；Inno 写成 ' + #13#10 + '。
  - 写完自动用 ast.parse 校验 gui/app.py；installer.iss 另行提示。
"""
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join(ROOT, "_dev", "ui_text_spec.json")
XLSX = os.path.join(ROOT, "_dev", "界面文字清单.xlsx")


def load_new_texts():
    from openpyxl import load_workbook
    wb = load_workbook(XLSX)
    ws = wb["界面文字清单"]
    out = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        uid = (row[0] or "").strip() if row[0] else ""
        new = row[5] if len(row) > 5 else None
        if not uid:
            continue
        if new is None:
            continue
        new = str(new)
        if new.strip() == "":
            continue
        if new.strip() == str(row[4] or "").strip():
            continue          # 与原文相同，跳过
        out[uid] = new
    return out


def normalize_input(text: str) -> str:
    """用户输入归一化：把字面的 \\n / \\r\\n 当成换行（Excel 里不便直接敲换行）。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\\r\\n", "\n").replace("\\n", "\n")
    return text


def render_py(text: str, quote: str) -> str:
    """返回完整的 Python 字符串字面量（含首尾引号）。"""
    t = text.replace("\\", "\\\\").replace(quote, "\\" + quote).replace("\n", "\\n")
    return quote + t + quote


def render_iss(text: str) -> str:
    """返回完整的 Inno Pascal 字符串字面量：换行写成 ' + #13#10 + ' 连接。"""
    parts = [p.replace("'", "''") for p in text.split("\n")]
    return "'" + ("' + #13#10 + '").join(parts) + "'"


def apply_one(content: str, item: dict, new_text: str) -> tuple:
    """返回 (new_content, changed, message)"""
    lines = content.split("\n")
    s, e = item["start"], item["end"]
    block = "\n".join(lines[s - 1:e])
    new_text = normalize_input(new_text)

    # --- 部分替换（如「卸载 {#MyAppName}」） ---
    if item.get("partial"):
        old = item["partial"]
        if old not in block:
            return content, False, "未找到原文字（代码可能已改动）"
        lines[s - 1:e] = block.replace(old, new_text, 1).split("\n")
        return "\n".join(lines), True, ""

    q = item["quote"] or '"'
    pat = re.compile(q + r"((?:[^" + q + r"\\]|\\.)*)" + q)
    ms = list(pat.finditer(block))
    idx = item["index"]
    if len(ms) <= idx:
        return content, False, "未找到目标字符串（位置可能已变）"

    if item["file"].endswith(".iss"):
        literal = render_iss(new_text)
    else:
        literal = render_py(new_text, q)

    # 跨行条目：整段合并为一个字面量（保留前缀 f 与后缀括号/逗号）
    if item["end"] > item["start"]:
        first, last = ms[idx], ms[-1]
        merged = block[:first.start()] + literal + block[last.end():]
        lines[s - 1:e] = merged.split("\n")
        return "\n".join(lines), True, ""

    m = ms[idx]
    out = block[:m.start()] + literal + block[m.end():]
    lines[s - 1:e] = out.split("\n")
    return "\n".join(lines), True, ""


def main():
    write = "--write" in sys.argv
    spec = {it["id"]: it for it in json.load(open(SPEC, encoding="utf-8"))}
    new_texts = load_new_texts()

    if not new_texts:
        print("清单里没有填写任何「新文字」，无需改动。")
        return

    print(f"待替换 {len(new_texts)} 条" + ("" if write else "（预览模式，不写文件）"))

    by_file = {}
    for uid, txt in new_texts.items():
        it = spec.get(uid)
        if it is None:
            print(f"  ? {uid} 不在映射表中，跳过")
            continue
        by_file.setdefault(it["file"], []).append(it)

    for fn, items in by_file.items():
        path = os.path.join(ROOT, fn)
        content = open(path, encoding="utf-8").read()
        # 从后往前改，避免行号错位
        for it in sorted(items, key=lambda x: x["start"], reverse=True):
            txt = new_texts[it["id"]]
            # 只提示「新文字里出现了代码中不存在的占位符」——这是真正会 NameError 的错误
            block_tokens = set(it.get("tokens") or [])
            new_tokens = set(re.findall(r"\{[^{}\"'\\n]{1,40}\}", normalize_input(txt)))
            unknown = new_tokens - block_tokens
            if unknown:
                print(f"  ! {it['id']} 新文字含代码里不存在的占位符 {sorted(unknown)}"
                      f"（可用：{sorted(block_tokens) or '无'}），可能导致运行报错")
            new_content, ok, msg = apply_one(content, it, txt)
            if ok:
                content = new_content
                print(f"  ✓ {it['id']} → {txt.splitlines()[0][:30]}")
            else:
                print(f"  ✗ {it['id']} 失败：{msg}")

        if write:
            open(path, "w", encoding="utf-8", newline="\n").write(content)
            print(f"  已写入 {fn}")
        else:
            print(f"  （预览）{fn} 将被修改")

    # 语法校验
    if write:
        app = os.path.join(ROOT, "gui", "app.py")
        try:
            ast.parse(open(app, encoding="utf-8").read())
            print("\n✓ gui/app.py 语法检查通过")
        except SyntaxError as e:
            print(f"\n✗ gui/app.py 语法错误：第 {e.lineno} 行 {e.msg}")
            print("  请把该行发我，或执行 git checkout gui/app.py 回退后重试")
    else:
        print("\n预览完成。确认无误后加 --write 执行写入。")


if __name__ == "__main__":
    main()
