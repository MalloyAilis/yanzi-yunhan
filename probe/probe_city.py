# -*- coding: utf-8 -*-
"""实测批量制函省/市联动下拉，dump 市下拉真实选项，定位"市无法选入"根因。
复用 batch_make_max_cards.py 验证过的登录+dismiss 流程。
用法: .venv\Scripts\python.exe probe\probe_city.py
运行后弹出的浏览器窗口里手动登录，登录成功脚本自动继续。"""
import sys
import time

sys.path.insert(0, ".")
from core import browser, config, dispatcher

DESKTOP_SESSION = r"C:\Users\Ailis\Desktop\Auto Bank-Confirmation\data\session.json"


def dump_val(page, card_idx, field):
    try:
        return page.evaluate(
            "(id) => { const e = document.getElementById(id);"
            " return e ? (e.value || '<EMPTY>') : '<NOT_FOUND>'; }",
            f"confirmArray.{card_idx}.{field}")
    except Exception as e:
        return f"ERR:{e}"


def dump_items(page):
    try:
        return page.eval_on_selector_all(
            ".el-select-dropdown:visible .el-select-dropdown__item",
            "els => els.map(e => e.innerText.trim())")
    except Exception as e:
        return [f"ERR:{e}"]


def main():
    import openpyxl
    wb = openpyxl.load_workbook(r"templates\批量制函模板 （2）.xlsx")
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    hdr = rows[0]
    row = dict(zip(hdr, rows[1]))
    bank_name = row.get("银行名称")
    province = row.get("银行所在省")
    city = row.get("银行所在市")
    print(f"[模板] 银行={bank_name!r} 省={province!r} 市={city!r}")

    with browser.open_browser(headless=False, storage_state=DESKTOP_SESSION) as (page, ctx):
        # 先 goto 登录页, 等用户登录(复用验证过的流程)
        page.goto(config.SITE + "#/login", wait_until="domcontentloaded", timeout=60000)
        time.sleep(3)
        print(">>> 请在浏览器窗口手动登录, 成功后脚本自动继续...")
        deadline = time.time() + 8 * 60
        while time.time() < deadline:
            browser.dismiss_dialog(page)
            if "#/login" not in page.url:
                break
            time.sleep(2)
        if "#/login" in page.url:
            print("!!! 登录超时")
            return
        print("[OK] 登录成功 URL=", page.url)
        ctx.storage_state(path=str(config.SESSION_FILE))
        time.sleep(3)
        browser.dismiss_dialog(page)

        # 进批量制函窗口
        page.goto(config.SITE + "#/confirm/list", wait_until="domcontentloaded", timeout=60000)
        time.sleep(6)
        browser.dismiss_dialog(page)
        time.sleep(2)
        if not dispatcher._js_click_text(page, "批量制函"):
            print("!!! 未找到批量制函入口; 按钮=", dispatcher._dump_buttons(page)[:15])
            return
        time.sleep(3)
        browser.dismiss_dialog(page)
        time.sleep(1)
        dispatcher._js_click_text(page, "确定") or dispatcher._js_click_text(page, "确 定")
        time.sleep(6)
        browser.dismiss_dialog(page)
        time.sleep(1)

        print(f"[选银行前] 省={dump_val(page, 0, 'addressProvince')!r} "
              f"市={dump_val(page, 0, 'addressCity')!r}")
        dispatcher._bm_click_select(page, 0, "bankName", bank_name)
        time.sleep(1.5)
        print(f"[选银行后] 省={dump_val(page, 0, 'addressProvince')!r} "
              f"市={dump_val(page, 0, 'addressCity')!r}")

        ok = dispatcher._bm_click_select(page, 0, "addressProvince", province)
        print(f"[选省后] 返回={ok} 省={dump_val(page, 0, 'addressProvince')!r} "
              f"市={dump_val(page, 0, 'addressCity')!r}")
        time.sleep(1.5)

        # 关键: 打开市下拉, dump 真实选项
        try:
            page.locator("#confirmArray\\.0\\.addressCity").first.click()
            time.sleep(2)
            print(f"[市下拉选项] {dump_items(page)}")
            page.keyboard.press("Escape")
            time.sleep(0.5)
        except Exception as e:
            print(f"[市下拉打开异常] {e}")

        ok2 = dispatcher._bm_click_select(page, 0, "addressCity", city)
        print(f"[选市后] 返回={ok2} 市={dump_val(page, 0, 'addressCity')!r}")
        time.sleep(1)


if __name__ == "__main__":
    main()
