"""Open Crisp from its Start-menu shortcut, use it, press the window's X, and do it again: 20 times on one installed copy."""
import os, pathlib
from playwright.sync_api import sync_playwright
from win import *

TIMES, BUILD = int(os.environ.get("TIMES", "20")), os.environ["NEW"].split(".")[-1]
menu = [pathlib.Path(os.environ[v]) / "Microsoft/Windows/Start Menu/Programs" for v in ("APPDATA", "PROGRAMDATA")]
links = [f for m in menu for f in m.rglob("*.lnk") if "crisp" in f.name.lower()]
if len(links) != 1: sys.exit(f"::error::expected one Crisp shortcut in the Start menu, found {links}")
rows = []
for n in range(1, TIMES + 1):
    row = {"start": n}
    try:
        with limit(60, f"start {n}: nothing of Crisp is running before it"):
            if crisp(processes()) or port_open(): raise RuntimeError("something of Crisp was still running")
        t = time.time()
        with limit(180, f"start {n}: the page and the engine"), sync_playwright() as p:
            os.startfile(links[0])
            b, page = page_of(p, 90); row["page_s"] = round(time.time() - t, 1)
            answer = health(page); row["engine_s"] = round(time.time() - t, 1); row["build"] = str(answer.get("build"))
            if row["build"] != BUILD: raise RuntimeError(f"the engine says build {row['build']}")
            table = processes(); pid, = shell_pids(table); row["shell"] = pid
            row["family"] = sorted({r["name"] for r in family(pid, table)}); row["rings"] = rings(table)
            row["skipped_welcome"] = skip_welcome(page, pid, 8 if n == 1 else 2)
            page.locator("#license-pill").wait_for(state="visible", timeout=15000)
            press_on_page(page, "#license-pill", pid); page.locator("#license-modal").wait_for(state="visible", timeout=10000); shot(f"{n:02d}-answered")
            page.keyboard.press("Escape"); page.locator("#license-modal").wait_for(state="hidden", timeout=10000); row["answered_a_click"] = True
            b.close()
        with limit(90, f"start {n}: both processes gone after the X"):
            t = time.time(); press_x(pid)
            while time.time() - t < 15 and (crisp(processes()) or port_open()): time.sleep(0.2)
            left = [(r["pid"], r["name"]) for r in crisp(processes())]; row["closed_s"] = round(time.time() - t, 1); row["left"] = left
            if left or port_open(): raise RuntimeError(f"still running 15 s after the X: {left}")
        row["result"] = "OK"
    except Exception as e:  # one bad start is the answer: keep the evidence and stop
        row["result"] = "FAIL"; row["why"] = str(e)[:400]; evidence(f"{n:02d}-fail")
    rows.append(row); print(json.dumps(row), flush=True); (OUT / "reopen.json").write_text(json.dumps(rows, indent=1))
    if row["result"] != "OK": break
good = sum(r["result"] == "OK" for r in rows)
print(f"{good} of {TIMES} clean starts", flush=True); sys.exit(0 if good == TIMES else 1)
