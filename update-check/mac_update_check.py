"""The released Crisp.app finds a newer build, installs it and opens again, by its own Install button. GitHub Mac only."""
import hashlib, json, os, pathlib, re, subprocess, sys, time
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
def cdhash(app):
    m = re.search(r"^CDHash=(\w+)", sh("codesign", "-dvvv", app).stderr, re.M); return m and m[1]
def paid():
    r = sh("curl", "-sS", "-m", "5", "-H", "Origin: tauri://localhost", "http://127.0.0.1:8799/entitlement")
    try: return json.loads(r.stdout).get("paid")
    except ValueError: return "unread: " + (r.stdout + r.stderr)[:200]
def saved():
    """What the window has saved for itself (sizes only for long values), read while it is open."""
    got = {}
    for f in (pathlib.Path.home() / "Library/WebKit").rglob("localstorage.sqlite3"):
        if APP not in str(f): continue
        for l in sh("sqlite3", "-readonly", str(f), "select key || char(9) || hex(value) from ItemTable").stdout.splitlines():
            k, _, v = l.partition("\t"); got[k] = bytes.fromhex(v).decode("utf-16-le", "replace")
    return got
MARK = pathlib.Path.home() / "Library/Application Support/Crisp/update-check-marker.txt"
# Crisp's .crisp folder, whole: names, permissions and contents, compared before and after. Only names are printed, never contents.
DOT = pathlib.Path.home() / ".crisp"; MARK2 = DOT / "update-check-marker.txt"; MADE_UP = "made-up text for this test, kept by the update\n"
OWN = ("temps.txt", "logs", "logs/")   # written by the app at every start: its list of temporary files, and its logs
def folder():
    return {str(f.relative_to(DOT)): (oct(f.lstat().st_mode & 0o7777), "folder" if f.is_dir() else hashlib.sha256(f.read_bytes()).hexdigest()) for f in sorted(DOT.rglob("*"))} | {".": (oct(DOT.stat().st_mode & 0o7777), "folder")}
def moved(a, b): return {n: "new" if n not in a else "gone" if n not in b else "permissions" if a[n][1] == b[n][1] else "contents" for n in sorted(set(a) | set(b)) if a.get(n) != b.get(n)}
out = {"before": version(), "steps": []}
def done(result, why):
    shot("9-end"); out.update(result=result, why=why, after=version()); (OUT / "summary.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1)); sys.exit(result != "OK")
if out["before"] != OLD: done("NOT PROVEN", "the old version is not installed")
sh("launchctl", "setenv", "CRISP_NO_COUNTS", "1"); sh("open", "-a", "/Applications/Crisp.app")
if not until(r"^AXButton\tSkip|\tUnlock Pro", 240, "1-open"): done("NOT PROVEN", "the window never showed")
shot("1-open"); out["old_pids"] = pids(); out["old_health"] = health()
if re.search(r"^AXButton\tSkip", dump("1-open"), re.M): print(sh(AX, "click", APP, "Skip", timeout=120).stdout)
if not until(r"^AXButton\tInstall", 120, "2-banner"): done("FAIL", "the released app did not offer the update")
shot("2-banner"); MARK.parent.mkdir(parents=True, exist_ok=True); MARK.write_text("kept by the update\n")
DOT.mkdir(exist_ok=True); MARK2.write_text(MADE_UP); MARK2.chmod(0o600)
# On a first start Crisp restores its sample, and rightly asks before an update stops it. Let it finish, as a person would.
if not until(r"^AXWindow\tCrisp\t", 600, "2-idle"): done("NOT PROVEN", "the first-start sample never finished")
time.sleep(5)
# The sample's result opens by itself, and while it opens the window reads as almost empty (run 51764595224). So go on only when the
# update's own button is in view twice in a row with nothing over it; a result that is open is closed first, as a person would.
# It can also stay unreadable for as long as the result is open (run 51782411455): after four such looks, press Escape once, which closes it.
seen, blank, end = 0, 0, time.time() + 120
while seen < 2:
    if time.time() > end: done("NOT PROVEN", "the Install button did not come back into view after the first-start sample")
    t = dump("2-idle")
    if re.search(r"^AXButton\tClose preview", t, re.M):
        seen = 0; print(sh(AX, "click", APP, "Close preview", timeout=120).stdout); out["steps"].append("closed the sample's result")
    else:
        seen = seen + 1 if re.search(r"^AXButton\tInstall", t, re.M) else 0
        blank = blank + 1 if re.search(r"^AXWebArea", t, re.M) and len(t.splitlines()) < 20 else 0
        if blank == 4:
            shot("2-blank"); print(sh(AX, "escape", APP, timeout=120).stdout); out["steps"].append("window unreadable with the sample's result open: pressed Escape"); blank = 0
    time.sleep(3)
shot("2-idle"); out["old_paid"] = paid(); kept = saved(); out["old_saved"] = {k: v[:200] for k, v in kept.items()}; dot = folder(); out["dot_crisp"] = sorted(dot); r = sh(AX, "click", APP, "Install", timeout=120); print(r.stdout, r.stderr)
if r.returncode: done("NOT PROVEN", "Install could not be pressed: " + r.stderr[-200:])
out["steps"].append("pressed Install"); time.sleep(2); shot("3-installing")
if re.search("render is still running", dump("3-installing")):
    print(sh(AX, "click", APP, "Install anyway", timeout=120).stdout); out["steps"].append("Crisp asked about a running render; pressed Install anyway")
end = time.time() + 300
while time.time() < end and not (version() == NEW and pids() and not set(pids()) & set(out["old_pids"])): time.sleep(2)
time.sleep(5); out["new_pids"] = pids()
if version() != NEW: done("FAIL", "the app on disk did not become the new version")
if not pids() or set(pids()) & set(out["old_pids"]): done("FAIL", "the app did not open again by itself")
if not until(r"\tUnlock Pro", 240, "4-new"): done("FAIL", "the new version opened no usable window")
shot("4-new"); out["new_health"] = health()
time.sleep(5); out["new_paid"] = paid(); now = saved(); out["new_saved"] = {k: v[:200] for k, v in now.items()}; out["lost"] = sorted(set(kept) - set(now))
if (out["old_paid"], out["new_paid"]) != (False, False): done("FAIL", "a free copy is not free before and after")
if not kept: done("NOT PROVEN", "nothing saved could be read before the update")
if out["lost"]: done("FAIL", "something the window had saved is gone: " + ", ".join(out["lost"]))
v = sh("codesign", "--verify", "--deep", "--strict", "/Applications/Crisp.app"); g = sh("spctl", "-a", "-t", "exec", "-vv", "/Applications/Crisp.app")
out["signature"] = [v.returncode, g.returncode, (g.stdout + g.stderr)[-200:]]
if v.returncode or g.returncode: done("FAIL", "the updated app's signature is not accepted")
out["cdhash"] = [cdhash("/Applications/Crisp.app"), cdhash(os.environ["RUNNER_TEMP"] + "/approved/Crisp.app")]
if not out["cdhash"][0] or out["cdhash"][0] != out["cdhash"][1]: done("FAIL", "the updated app is not the approved one")
if not MARK.is_file() or MARK.read_text() != "kept by the update\n": done("FAIL", "a file in Crisp's data folder was lost or changed")
time.sleep(20); out["dot_crisp_changed"] = moved(dot, folder())
odd = [n for n in out["dot_crisp_changed"] if n not in OWN[:2] and not n.startswith(OWN[2])]
if odd or not MARK2.is_file() or MARK2.read_text() != MADE_UP: done("FAIL", "changed in the .crisp folder: " + ", ".join(odd or ["the marker"]))
if NEW.split(".")[-1] not in out["new_health"]: done("NOT PROVEN", "the engine's build number could not be read")
done("OK", f"{OLD} offered the update, installed it from its own button and opened again as {NEW}")
