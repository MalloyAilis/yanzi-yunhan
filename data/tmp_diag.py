# -*- coding: utf-8 -*-
import sys
import json
from pathlib import Path
sys.path.insert(0, r'C:\Users\Ailis\bpbc-tool')
from core import excel_io

rows = excel_io.read_rows(Path(r'C:\Users\Ailis\bpbc-tool\templates\批量制函模板.xlsx'))
print('read_rows 现在读取:', len(rows), '行')
for i, r in enumerate(rows):
    print(' ', i + 1, '|账号:', str(r.get('银行账号', '')), '|项目:', str(r.get('项目名称', ''))[:12])

d = json.loads(Path(r'C:\Users\Ailis\bpbc-tool\data\batch_make_test_result.json').read_text(encoding='utf-8'))
print()
print('探针 rows keys:', list(d['rows'][0].keys()) if d.get('rows') else None)
print('探针 rows[0]:', json.dumps(d['rows'][0], ensure_ascii=False)[:300] if d.get('rows') else None)
print('row_count:', d.get('row_count'))
