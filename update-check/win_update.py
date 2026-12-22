"""The released Crisp for Windows finds a newer build, installs it from its own button and opens again."""
from playwright.sync_api import sync_playwright
from win import *

OLD, NEW = os.environ["OLD"], os.environ["NEW"]; out = {}
def version(): return ps(f"(Get-Item '{EXE}').VersionInfo.ProductVersion") if EXE.exists() else ""
def done(result, why):
    evidence("9-end"); out.update(result=result, why=why, after=version()); (OUT / "summary.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1), flush=True); print("OK" if result == "OK" else f"::error::{result}: {why}", flush=True); os._exit(result != "OK")
try:
    out["before"] = version()
    if not out["before"].startswith(OLD): done("NOT PROVEN", "the old version is not installed")
    with limit(420, "the released app offers the update"), sync_playwright() as p:
        subprocess.Popen([str(EXE)], cwd=str(FOLDER)); b, page = page_of(p, 90); out["old_build"] = health(page).get("build")
        old = shell_pids(); skip_welcome(page, old[0], 8); shot("1-open")
        page.evaluate("() => localStorage.setItem('update-check-marker', 'kept')")
        marker = pathlib.Path.home() / ".crisp" / "update-check-marker"; marker.parent.mkdir(exist_ok=True); marker.write_text("kept")
        try: page.locator("#update-install").wait_for(state="visible", timeout=180000)
        except Exception: done("FAIL", "the released app did not offer the update")
        out["banner"] = page.locator("#update-text").inner_text(); shot("2-banner")
        press_on_page(page, "#update-install", old[0]); time.sleep(2); shot("3-installing")
    with limit(420, "the update installs and Crisp opens again"):
        end = time.time() + 300
        while time.time() < end:
            now = shell_pids()
            if version().startswith(NEW) and now and not set(now) & set(old): break
            time.sleep(2)
        else: done("FAIL", f"after 300 s: on disk {version()}, running {shell_pids()}")
    with limit(240, "the new version's window"), sync_playwright() as p:
        b, page = page_of(p, 90); out["new_build"] = str(health(page).get("build")); out["stored"] = page.evaluate("() => localStorage.getItem('update-check-marker')")
        out["folder"] = marker.read_text() if marker.exists() else ""; time.sleep(3); shot("4-new")
    if out["new_build"] != NEW.split(".")[-1]: done("FAIL", "the new engine is not the new build")
    if out["stored"] != "kept" or out["folder"] != "kept": done("FAIL", "the update lost something Crisp had saved")
    done("OK", f"{OLD} offered the update, installed it from its own button and opened again as {NEW}")
except Exception as e: done("FAIL", str(e)[:400])
