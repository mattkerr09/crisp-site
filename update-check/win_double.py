"""A real double-click on Buy must send the browser one checkout link. Windows' own log of started programs does the counting."""
import re, subprocess
from playwright.sync_api import sync_playwright
from win import *

with limit(60, "the start log"):
    subprocess.run(["auditpol", "/set", "/subcategory:{0CCE922B-69AE-11D9-BED3-505054503030}", "/success:enable"], check=True)
    subprocess.run(["reg", "add", r"HKLM\Software\Microsoft\Windows\CurrentVersion\Policies\System\Audit", "/v",
                    "ProcessCreationIncludeCmdLine_Enabled", "/t", "REG_DWORD", "/d", "1", "/f"], check=True)
def launches(word):
    raw = ps("@(Get-WinEvent -FilterHashtable @{LogName='Security'; Id=4688} -ErrorAction SilentlyContinue | ForEach-Object { $x=[xml]$_.ToXml(); "
             "$d=@{}; $x.Event.EventData.Data | ForEach-Object { $d[$_.Name]=$_.'#text' }; @{file=$d.NewProcessName; line=$d.CommandLine; by=$d.ParentProcessName} } | "
             f"Where-Object {{ $_.line -like '*{word}*' }}) | ConvertTo-Json -Compress", 90)
    rows = json.loads(raw) if raw else []; return rows if isinstance(rows, list) else [rows]
with limit(60, "the counter counts"):
    subprocess.run(["cmd", "/c", "rem", "counter-check-one"]); subprocess.run(["cmd", "/c", "rem", "counter-check-one"]); time.sleep(2)
    seen = sum(r["file"].lower().endswith("\\cmd.exe") for r in launches("counter-check-one"))
    if seen != 2: sys.exit(f"::error::NOT PROVEN: the start log showed {seen} of 2 known starts")
with limit(240, "Buy"), sync_playwright() as p:
    if not till_is_shut(): sys.exit("::error::NOT PROVEN: Buy was not pressed, this runner can still reach the till")
    subprocess.Popen([str(EXE)], cwd=str(FOLDER)); b, page = page_of(p, 90); print("build", health(page).get("build"), flush=True)
    pid, = shell_pids(); skip_welcome(page, pid, 8)
    press_on_page(page, "#license-pill", pid); page.locator("#license-buy-btn").wait_for(state="visible", timeout=15000); time.sleep(1); shot("1-before")
    press_on_page(page, "#license-buy-btn", pid, times=2); time.sleep(12); shot("2-after")
with limit(120, "the count"):
    rows = launches(TILL); (OUT / "launches.json").write_text(json.dumps(rows, indent=1))
    # A browser that hands its own link to its own child has still been asked once.
    asked = [r for r in rows if not (r["by"] or "").lower().endswith("msedge.exe") and re.search(r"https://\S+/buy/", r["line"])]
    for r in rows: print(json.dumps(r), flush=True)
    print(f"checkout links sent: {len(asked)}", flush=True)
want = os.environ["WANT"]; ok = len(asked) == 1 if want == "one" else len(asked) > 1
print("OK" if ok else f"::error::expected {want}, saw {len(asked)}"); sys.exit(0 if ok else 1)
