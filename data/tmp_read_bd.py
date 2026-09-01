# -*- coding: utf-8 -*-
import json
from pathlib import Path

for name in ("batch_download_map3", "batch_download_map4"):
    p = Path(rf"C:\Users\Ailis\bpbc-tool\data\recon\{name}.json")
    if not p.exists():
        print(f"{name}: 不存在")
        continue
    d = json.loads(p.read_text(encoding="utf-8"))
    print("=" * 20, name, "=" * 20)
    print("empty_text:", d.get("empty_text"))
    print("table_rows:", d.get("table_rows"))
    print("row_count:", d.get("row_count"))
    print("row_count_after:", d.get("row_count_after"))
    print("checked:", d.get("checked"))
    print("batch_download_els:", json.dumps(d.get("batch_download_els"), ensure_ascii=False)[:600])
    print("batch_download_after_check:", json.dumps(d.get("batch_download_after_check"), ensure_ascii=False)[:600])
    print("rows_sample:", json.dumps(d.get("rows_sample"), ensure_ascii=False)[:400])
    print("status_options:", json.dumps(d.get("status_options"), ensure_ascii=False)[:300])
    print("screenshot:", d.get("screenshot"))
    print("err:", d.get("err"))
    bt = d.get("body_text", "")
    if bt:
        # 检查是否含"暂无数据"
        print("含'暂无数据':", "暂无数据" in bt)
        print("body_text 尾部200:", bt[-200:].replace("\n", " | "))
