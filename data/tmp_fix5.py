# -*- coding: utf-8 -*-
"""修复 batch_test.py: 登录后处理 chrome-error + 引导弹窗"""
from pathlib import Path

p = Path(r"C:\Users\Ailis\bpbc-tool\probe\batch_test.py")
s = p.read_text(encoding="utf-8")

old = '''            log(f"登录成功 {page.url}")
            ctx.storage_state(path=str(DATA / "session.json"))
            time.sleep(3)
            dismiss(page)
            time.sleep(2)'''

new = '''            log(f"登录成功 {page.url}")
            ctx.storage_state(path=str(DATA / "session.json"))
            time.sleep(3)
            dismiss(page)
            # 处理 chrome-error 错误页: 重新导航
            for _ in range(3):
                if "chrome-error" in page.url or "chromewebdata" in page.url:
                    log("检测到错误页, 重新导航...")
                    try:
                        page.goto(SITE + "#/index", wait_until="domcontentloaded", timeout=60000)
                    except Exception as e:
                        log(f"重导航异常: {e}")
                    time.sleep(5)
                    dismiss(page)
                else:
                    break
            time.sleep(2)'''

if old in s:
    s = s.replace(old, new)
    print("登录后处理已更新")
else:
    print("未找到目标块, 搜索登录成功行:")
    for i, line in enumerate(s.splitlines(), 1):
        if "登录成功" in line or "storage_state" in line:
            print(f"  {i}: {line}")

p.write_text(s, encoding="utf-8")
print("保存完成")