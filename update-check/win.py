"""Small helpers for a throwaway Windows runner: real windows, the real pointer, and a time limit on every step."""
import contextlib, ctypes, json, os, pathlib, shutil, socket, subprocess, sys, threading, time
from ctypes import wintypes as W

if os.environ.get("GITHUB_ACTIONS") != "true":
    sys.exit("refused: opens real windows, GitHub runner only")
OUT = pathlib.Path(os.environ["OUT"]); OUT.mkdir(parents=True, exist_ok=True)
FOLDER = pathlib.Path(os.environ["LOCALAPPDATA"]) / "Crisp"
EXE = FOLDER / "crisp.exe"
PORT = 8799
TILL = "kerr-affiliate-hub.kerrco.workers.dev"
u = ctypes.windll.user32
ctypes.windll.shcore.SetProcessDpiAwareness(2)
u.WindowFromPoint.argtypes = [W.POINT]
u.WindowFromPoint.restype = u.GetAncestor.restype = W.HWND
u.GetAncestor.argtypes = [W.HWND, W.UINT]
u.SendMessageW.argtypes = [W.HWND, W.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
u.SendMessageW.restype = ctypes.c_ssize_t
ENUM = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)


def ps(command, timeout=60):
    r = subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True, timeout=timeout)
    return r.stdout.strip()


def processes():
    """Every process: its number, its parent's number, when it started, its name and its file."""
    raw = ps("@(Get-CimInstance Win32_Process | ForEach-Object { @{pid=$_.ProcessId; parent=$_.ParentProcessId; name=$_.Name; "
             "path=$_.ExecutablePath; started=$(if ($_.CreationDate) {$_.CreationDate.ToFileTimeUtc()} else {0})} }) | ConvertTo-Json -Compress")
    return json.loads(raw)


def crisp(table):
    return [r for r in table if (r["path"] or "").lower().startswith(str(FOLDER).lower() + "\\")]


def family(root, table):
    """The processes a process started, and theirs. Windows reuses numbers, so each is taken once and never before its parent."""
    born = {r["pid"]: r["started"] for r in table}
    found, todo, seen = [], [root], {root}
    while todo:
        parent = todo.pop()
        for r in table:
            if r["parent"] == parent and r["pid"] not in seen and r["started"] >= born.get(parent, 0):
                seen.add(r["pid"]); found.append(r); todo.append(r["pid"])
    return found


def rings(table):
    """Pairs that name each other as parent, which a plain walk of the tree would follow for ever."""
    parent = {r["pid"]: r["parent"] for r in table}
    return [(a, b) for a, b in parent.items() if a < b and parent.get(b) == a]


def shot(name):
    with contextlib.suppress(Exception):
        from PIL import ImageGrab
        ImageGrab.grab(all_screens=True).save(OUT / f"{name}.png")


def evidence(name):
    shot(name)
    with contextlib.suppress(Exception):
        (OUT / f"{name}-processes.json").write_text(json.dumps(processes(), indent=1))
    for base in (pathlib.Path.home() / ".crisp", pathlib.Path(os.environ["APPDATA"]) / "Crisp"):
        for log in (list(base.rglob("*.log")) if base.exists() else [])[:20]:
            with contextlib.suppress(OSError):
                shutil.copyfile(log, OUT / f"{name}-{log.name}")


@contextlib.contextmanager
def limit(seconds, what):
    """A step that runs out of time saves the processes, a picture and the logs, then fails with its name."""
    def out_of_time():
        print(f"::error::FAIL {what}: no end after {seconds} s", flush=True)
        evidence("out-of-time")
        os._exit(3)
    t = threading.Timer(seconds, out_of_time); t.daemon = True; t.start()
    try:
        yield
    finally:
        t.cancel()


def windows(parent=None):
    found = []; cb = ENUM(lambda h, _: found.append(h) or True)
    u.EnumWindows(cb, 0) if parent is None else u.EnumChildWindows(parent, cb, 0)
    return found


def rect(h):
    r = W.RECT(); u.GetWindowRect(h, ctypes.byref(r)); return r.left, r.top, r.right, r.bottom


def kind(h):
    b = ctypes.create_unicode_buffer(256); u.GetClassNameW(h, b, 256); return b.value


def owner(h):
    p = W.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(p)); return p.value


def shell_pids(table=None):
    return [r["pid"] for r in crisp(table or processes()) if r["path"].lower() == str(EXE).lower()]


def main_window(pid):
    mine = [h for h in windows() if owner(h) == pid and u.IsWindowVisible(h) and rect(h)[2] - rect(h)[0] >= 300]
    return max(mine, key=lambda h: (rect(h)[2] - rect(h)[0]) * (rect(h)[3] - rect(h)[1])) if mine else None


def press(x, y, times=1):
    u.SetCursorPos(int(x), int(y)); time.sleep(0.2)
    for _ in range(times):
        u.mouse_event(2, 0, 0, 0, 0); time.sleep(0.03); u.mouse_event(4, 0, 0, 0, 0); time.sleep(0.09)


def press_on_page(page, selector, pid, times=1):
    """A real press of the pointer in the middle of something on the page, only when Crisp's window is what is there."""
    box = page.locator(selector).first.bounding_box(); scale = page.evaluate("devicePixelRatio"); top = main_window(pid)
    u.SetForegroundWindow(top); time.sleep(0.3)
    web = next(h for h in windows(top) if kind(h) == "Chrome_RenderWidgetHostHWND" and u.IsWindowVisible(h))
    x = int(rect(web)[0] + (box["x"] + box["width"] / 2) * scale); y = int(rect(web)[1] + (box["y"] + box["height"] / 2) * scale)
    if u.GetAncestor(u.WindowFromPoint(W.POINT(x, y)), 2) != top:
        raise RuntimeError("another window covers Crisp")
    press(x, y, times)


def press_x(pid):
    """The window says where its own X is; the pointer presses it."""
    top = main_window(pid); u.SetForegroundWindow(top); time.sleep(0.3); left, upper, right, _ = rect(top)
    for y in (upper + 8, upper + 15, upper + 22):
        spots = [x for x in range(right - 4, right - 120, -4) if u.SendMessageW(top, 0x84, 0, (y << 16) | (x & 0xFFFF)) == 20]
        if spots:
            x = spots[len(spots) // 2]
            if u.GetAncestor(u.WindowFromPoint(W.POINT(x, y)), 2) != top:
                raise RuntimeError("another window covers the X")
            return press(x, y)
    raise RuntimeError("the window did not say where its X is")


def port_open():
    with socket.socket() as s:
        s.settimeout(1); return s.connect_ex(("127.0.0.1", PORT)) == 0


def page_of(p, seconds):
    """Crisp's own page, read through the runner's WebView2 debugging policy."""
    end = time.time() + seconds; why = ""
    while time.time() < end:
        try:
            b = p.chromium.connect_over_cdp("http://127.0.0.1:9333", timeout=15000)
            for c in b.contexts:
                for g in c.pages:
                    if g.url.startswith("http://tauri.localhost/"): return b, g
            b.close()
        except Exception as e: why = str(e)[:200]
        time.sleep(0.5)
    raise RuntimeError(f"no page to read: {why}")


def health(page, seconds=90):
    end = time.time() + seconds
    while True:
        try: return page.evaluate("async () => (await apiFetch(API + '/health')).json()")
        except Exception as e:
            if time.time() > end: raise RuntimeError(f"the engine does not answer: {str(e)[:200]}")
            time.sleep(0.5)


def build_number(page):
    """The engine says {"build": {"sha": …, "number": 2458, "time": …}}; a source copy may say only a number."""
    b = health(page).get("build"); return str(b.get("number") if isinstance(b, dict) else b)


def skip_welcome(page, pid, seconds=5):
    try: page.locator("#welcome-skip").wait_for(state="visible", timeout=seconds * 1000)
    except Exception: return False
    press_on_page(page, "#welcome-skip", pid); page.locator("#welcome-skip").wait_for(state="hidden", timeout=10000); return True


def till_is_shut():
    """No test may open a real checkout: this runner must be unable to reach the till, both ways, before Buy is pressed."""
    try: found = {r[4][0] for r in socket.getaddrinfo(TILL, 443)}
    except OSError: found = set()
    policy = subprocess.run(["reg", "query", r"HKLM\SOFTWARE\Policies\Microsoft\Edge\URLBlocklist"], capture_output=True, text=True).stdout
    return not found - {"0.0.0.0", "::"} and TILL in policy
