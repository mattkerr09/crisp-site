"""The released Crisp.app finds a newer build, installs it and opens again, by its own Install button. GitHub Mac only."""
import json, os, pathlib, re, subprocess, sys, time
if os.environ.get("GITHUB_ACTIONS") != "true": sys.exit("refused: opens real windows, GitHub Mac runner only")
OUT = pathlib.Path(os.environ["OUT"]); OUT.mkdir(parents=True, exist_ok=True)
AX = os.environ["RUNNER_TEMP"] + "/ax"; APP = "host.crisp.desktop"; OLD, NEW = os.environ["OLD"], os.environ["NEW"]
def sh(*a, timeout=60):
    try: return subprocess.run(a, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e: return subprocess.CompletedProcess(a, 99, "", f"over {timeout} s")
def shot(n): sh("screencapture", "-x", str(OUT / f"{n}.png"))
def dump(n):
    r = sh(AX, "dump", APP, timeout=120); (OUT / f"{n}.txt").write_text(r.stdout + r.stderr); return r.stdout
def until(words, seconds, n):
    end = time.time() + seconds
    while True:
        t = dump(n)
        if re.search(words, t, re.M): return True
        if time.time() > end: return False
        time.sleep(3)
def version(): return sh("defaults", "read", "/Applications/Crisp.app/Contents/Info.plist", "CFBundleVersion").stdout.strip()
def pids(): return sh("pgrep", "-f", "/Applications/Crisp.app/Contents/MacOS/").stdout.split()
def health():
    r = sh("curl", "-sS", "-m", "5", "-H", "Origin: tauri://localhost", "http://127.0.0.1:8799/health"); return r.stdout[:600]
out = {"before": version(), "steps": []}
def done(result, why):
    shot("9-end"); out.update(result=result, why=why, after=version()); (OUT / "summary.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1)); sys.exit(result != "OK")
if out["before"] != OLD: done("NOT PROVEN", "the old version is not installed")
sh("launchctl", "setenv", "CRISP_NO_COUNTS", "1"); sh("open", "-a", "/Applications/Crisp.app")
if not until(r"^AXButton\tSkip|\tUnlock Pro", 240, "1-open"): done("NOT PROVEN", "the window never showed")
shot("1-open"); out["old_pids"] = pids(); out["old_health"] = health()
if re.search(r"^AXButton\tSkip", dump("1-open"), re.M): print(sh(AX, "click", APP, "Skip", timeout=120).stdout)
if not until(r"^AXButton\tInstall", 120, "2-banner"): done("FAIL", "the released app did not offer the update")
shot("2-banner"); r = sh(AX, "click", APP, "Install", timeout=120); print(r.stdout, r.stderr)
if r.returncode: done("NOT PROVEN", "Install could not be pressed: " + r.stderr[-200:])
time.sleep(2); shot("3-installing"); end = time.time() + 300
while time.time() < end and not (version() == NEW and pids() and not set(pids()) & set(out["old_pids"])): time.sleep(2)
time.sleep(5); out["new_pids"] = pids()
if version() != NEW: done("FAIL", "the app on disk did not become the new version")
if not pids() or set(pids()) & set(out["old_pids"]): done("FAIL", "the app did not open again by itself")
if not until(r"\tUnlock Pro", 240, "4-new"): done("FAIL", "the new version opened no usable window")
shot("4-new"); out["new_health"] = health()
v = sh("codesign", "--verify", "--deep", "--strict", "/Applications/Crisp.app"); g = sh("spctl", "-a", "-t", "exec", "-vv", "/Applications/Crisp.app")
out["signature"] = [v.returncode, g.returncode, (g.stdout + g.stderr)[-200:]]
if v.returncode or g.returncode: done("FAIL", "the updated app's signature is not accepted")
if NEW.split(".")[-1] not in out["new_health"]: done("NOT PROVEN", "the engine's build number could not be read")
done("OK", f"{OLD} offered the update, installed it from its own button and opened again as {NEW}")
