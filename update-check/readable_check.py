"""Fresh start of the released Crisp.app: is its window readable before, during and after the sample's result? GitHub Mac only."""
import json, os, pathlib, re, subprocess, sys, time
if os.environ.get("GITHUB_ACTIONS") != "true": sys.exit("refused: opens real windows, GitHub Mac runner only")
OUT = pathlib.Path(os.environ["OUT"]); AX = os.environ["RUNNER_TEMP"] + "/ax"; APP = "host.crisp.desktop"
def sh(*a, timeout=120):
    try: return subprocess.run(a, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e: return subprocess.CompletedProcess(a, 99, "", f"over {timeout} s")
out = {"looks": []}; T0 = time.time()
def look(when):
    n = len(out["looks"]); t = sh(AX, "dump", APP).stdout; (OUT / f"{n:02d}.txt").write_text(t); sh("screencapture", "-x", str(OUT / f"{n:02d}.png"))
    title = re.search(r"^AXWindow\t([^\t\n]*)", t, re.M)
    row = dict(n=n, when=when, s=round(time.time() - T0), lines=len(t.splitlines()), web=bool(re.search(r"^AXWebArea", t, re.M)), title=title and title[1],
               close=bool(re.search(r"^AXButton\tClose preview", t, re.M)), unlock="\tUnlock Pro" in t)
    row["unreadable"] = row["web"] and row["lines"] < 20; out["looks"].append(row); print(row, flush=True); return row
sh("launchctl", "setenv", "CRISP_NO_COUNTS", "1"); sh("open", "-a", "/Applications/Crisp.app")
end = time.time() + 240
while time.time() < end and not re.search(r"^AXButton\tSkip|\tUnlock Pro", sh(AX, "dump", APP).stdout, re.M): time.sleep(3)
look("open"); print(sh(AX, "click", APP, "Skip").stdout)
end = time.time() + 700; worked = False; idle = 0
while time.time() < end and idle < 12:
    r = look("sample"); worked = worked or "Working" in (r["title"] or ""); idle = idle + 1 if worked and r["title"] == "Crisp" else 0; time.sleep(5)
print(sh(AX, "escape", APP).stdout); time.sleep(3); look("after Escape"); time.sleep(5); look("after Escape")
after = [r for r in out["looks"] if r["when"] == "sample"][-12:]
out["sample_finished"] = worked and idle >= 12; out["unreadable_with_result_open"] = sum(r["unreadable"] for r in after); out["of"] = len(after)
(OUT / "summary.json").write_text(json.dumps(out, indent=1)); print(json.dumps({k: v for k, v in out.items() if k != "looks"}, indent=1))
