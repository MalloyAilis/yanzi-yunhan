# -*- coding: utf-8 -*-
import json
from pathlib import Path

d = json.loads(Path(r"C:\Users\Ailis\bpbc-tool\data\multitest_result.json").read_text(encoding="utf-8"))
print("=== 路径1: 逐条制函(发函清单模板) ===")
print("耗时:", d.get("dispatch_elapsed"), "s")
for r in d.get("dispatch", []):
    fv = r.get("字段验证", [])
    ok = sum(1 for x in fv if "OK" in x)
    print(f"  {r['银行账号']} | {r['状态']} | 字段验证 {ok}/{len(fv)} | {r.get('失败原因','')}")
print("=== 路径2: 批量制函(批量制函模板) ===")
print("耗时:", d.get("batch_make_elapsed"), "s")
for r in d.get("batch_make", []):
    print(f"  {r['银行账号']} | {r['状态']} | {r.get('失败原因','')}")
print("err:", d.get("err", "无"))
