"""Search wait policies on an isolated local page, then compare warmed stdio MCP calls.

Run python -m benchmarks.browser_lab. No user profile, public site, or real tasks.
"""

import http.server
import json
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack

HTML = b"""<!doctype html><title>Quicker lab</title>
<h1 id="result">Count 0</h1>
<button id="add" onclick="update()">Increment</button>
<label>Topic <input id="topic"></label>
<button disabled>Disabled</button>
<script>
let count = 0, delay = 0, staged = false;
function update() {
 const label = 'Count ' + (++count);
 if (staged) result.innerText = 'Working';
 const done = () => result.innerText=label;
 if (delay) setTimeout(done,delay); else done();
}
</script>"""


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/html")
        self.end_headers()
        self.wfile.write(HTML)

    def log_message(self, *args):
        pass


def serve(folder, browser_port):
    # Use the regular bridge and TCP hop, redirecting all state to the test folder.
    import q, quicker_mcp
    import quicker.daemon as daemon
    from quicker import control, meter
    from quicker.adapters.browser import Browser

    home = Path(folder)
    control.HOME = daemon.QUICKER_HOME = home
    control.PREFS, control.SIGNAL, meter.FILE = home / "prefs", home / "stop", home / "task"
    daemon.TOKEN_FILE = q.TOKEN_FILE = home / "token"
    control.save(dict(control.DEFAULTS, speed="fast"))

    class LabRunner(daemon.CommandRunner):
        def __init__(self):
            super().__init__()
            self.session.browser = Browser(port=int(browser_port), can_launch=False)

    daemon.CommandRunner = LabRunner
    # This one-process lab keeps the daemon on a separate thread and a random port.
    import socket

    with socket.create_server(("127.0.0.1", 0)) as server:
        q.PORT = server.getsockname()[1]
        token = daemon.create_token()

        def loop():
            runner = LabRunner()
            while True:
                client, _ = server.accept()
                with client:
                    if daemon.handle_connection(client, token, runner):
                        return

        thread = threading.Thread(target=loop, daemon=True)
        thread.start()
        quicker_mcp.main()
        q.send_script("__stop__")
        thread.join(timeout=1)


class MCP:
    def __init__(self, args):
        self.proc = subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.number = 0
        self.request(
            "initialize",
            dict(protocolVersion="2025-06-18", capabilities={}, clientInfo=dict(name="lab", version="1")),
        )
        self.write({"method": "notifications/initialized"})

    def write(self, msg):
        self.proc.stdin.write(json.dumps(dict(jsonrpc="2.0", **msg)) + "\n")
        self.proc.stdin.flush()

    def request(self, method, params):
        self.number += 1
        self.write(dict(id=self.number, method=method, params=params))
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("MCP closed unexpectedly")
            reply = json.loads(line)
            if reply.get("id") == self.number:
                if "error" in reply:
                    raise RuntimeError(reply["error"])
                return reply["result"]

    def call(self, name, **args):
        start = time.perf_counter()
        result = self.request("tools/call", dict(name=name, arguments=args))
        text = "\n".join(x.get("text", "") for x in result["content"])
        if result.get("isError") or "### Error" in text:
            raise RuntimeError(text[:500])
        return text, (time.perf_counter() - start) * 1000

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.terminate()


def safety_cases(b, url):
    from quicker.adapters.browser import BrowserError

    b.go_to(url)
    items = b.observe_page().elements
    button = next(e.target for e in items if "Increment" in e.description)
    disabled = next(e.target for e in items if "Disabled" in e.description)
    field = next(e.target for e in items if "Topic" in e.description)
    b.fill_element(field, "test 42")
    assert b.read_value(field) == "test 42"

    def refused(target):
        try:
            b.click_element(target)
        except BrowserError:
            return
        raise AssertionError("unsafe click accepted")

    refused(disabled)
    b.evaluate(
        "document.body.insertAdjacentHTML('beforeend','<div id=cover style=\"position:fixed;inset:0;background:gray\"></div>')"
    )
    refused(button)
    b.evaluate("cover.remove();add.replaceWith(add.cloneNode(true))")
    refused(button)
    assert b.evaluate("count") == 0
    assert b.evaluate("document.querySelectorAll('[data-q]').length") == 0
    print("Passed fill/read, disabled, covered and replaced target checks.")


def search(b, url):
    timings = {}
    cases = [(0, False), (30, False), (85, False), (145, False), (80, True)]
    for strategy in [(65, 35), (180, 100), (250, 125), (400, 175), "expected"]:
        b.go_to(url)
        ref = next(e.target for e in b.observe_page().elements if "Increment" in e.description)
        samples = []
        for i, (delay, staged) in enumerate(cases, 1):
            b.evaluate(f"delay={delay};staged={json.dumps(staged)}")
            start = time.perf_counter()
            b.click_element(ref)
            if strategy == "expected":
                b.wait_text(f"Count {i}", 2)
            else:
                b.settle(strategy)
            actual = b.evaluate("result.innerText")
            if actual != f"Count {i}" or b.evaluate("count") != i:
                print("Rejected", strategy, "at delay", delay, "staged", staged)
                break
            samples.append((time.perf_counter() - start) * 1000)
        else:
            timings[str(strategy)] = round(statistics.median(samples), 2)
    if "expected" not in timings or not any(key.startswith("(") for key in timings):
        raise RuntimeError("no verified wait strategies")
    print("Passing policies, median ms", sorted(timings.items(), key=lambda i: i[1]))


def compare(stack, folder, port, url):
    cli = Path(os.environ["APPDATA"]) / "npm/node_modules/@playwright/mcp/cli.js"
    version = json.loads((cli.parent / "package.json").read_text())["version"]
    print("Playwright MCP", version)
    pw = MCP(["node", str(cli), "--headless", "--browser", "chrome", "--isolated", "--output-dir", str(folder)])
    stack.callback(pw.close)
    quick = MCP([sys.executable, "-m", "benchmarks.browser_lab", "serve", str(folder), str(port)])
    stack.callback(quick.close)
    pw.call("browser_navigate", url=url)
    ptext, _ = pw.call("browser_snapshot")
    qtext, _ = quick.call("computer", script="web " + url)
    pr = re.search(r'button "Increment".*?\[ref=([^\]]+)', ptext)
    qr = re.search(r"(w\d+) btn Increment", qtext)
    if not pr or not qr:
        raise ValueError((ptext[:500], qtext[:500]))

    def pc():
        reply, ms = pw.call("browser_click", element="Increment", target=pr[1])
        # This Playwright version returns a file link. Verify contents outside the timer.
        link = re.search(r"\[Snapshot\]\(([^)]+\.yml)\)", reply)
        if link:
            path = Path(link[1]).resolve()
            if path.parent != folder.resolve():
                raise RuntimeError("unexpected snapshot path")
            reply = path.read_text(encoding="utf-8")
        return reply, ms

    qc = lambda: quick.call("computer", script="click " + qr[1])
    stats = {"pw_snapshot": [], "q_page": [], "pw_click": [], "q_click": [], "q_expected": []}
    for i in range(1, 8):
        for label, func in [
            ("pw_snapshot", lambda: pw.call("browser_snapshot")),
            ("q_page", lambda: quick.call("computer", script="page")),
            ("pw_click", pc),
            ("q_click", qc),
        ]:
            reply, ms = func()
            if "click" in label and f"Count {i}" not in reply:
                raise RuntimeError((label, i, reply[:400]))
            if "snapshot" in label and f"Count {i - 1}" not in reply:
                raise RuntimeError(reply)
            if label == "q_page" and reply != "=":
                raise RuntimeError(reply)
            stats[label].append(ms)
    for i in range(8, 15):
        result, ms = quick.call("computer", script=f'click {qr[1]}; wait page "Count {i}"; page')
        if f"Count {i}" not in result:
            raise RuntimeError(result)
        stats["q_expected"].append(ms)
    print(
        "Warm calls, median ms of seven",
        {key: round(statistics.median(values), 2) for key, values in stats.items()},
    )


def main():
    from quicker.adapters.browser import Browser, BROWSER_CANDIDATES

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, ExitStack() as stack:
        site = stack.enter_context(http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page))
        threading.Thread(target=site.serve_forever, daemon=True).start()
        stack.callback(site.shutdown)
        url = f"http://127.0.0.1:{site.server_port}/"
        folder = Path(tmp)
        profile = folder / "isolated"
        browser = subprocess.Popen(
            [
                str(next(p for p in BROWSER_CANDIDATES if p.exists())),
                "--headless=new",
                "--remote-debugging-port=0",
                f"--user-data-dir={profile}",
                "--no-first-run",
                "--disable-background-networking",
                "about:blank",
            ],
            stderr=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )

        def shutdown():
            if browser.poll() is None:
                browser.terminate()
                browser.wait(timeout=5)

        stack.callback(shutdown)
        active = profile / "DevToolsActivePort"
        for _ in range(200):
            if active.exists() and active.stat().st_size:
                break
            time.sleep(0.05)
        port = int(active.read_text().splitlines()[0])
        b = Browser(port=port, can_launch=False)
        safety_cases(b, url)
        search(b, url)
        b.connection.close()
        compare(stack, folder, port, url)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        serve(*sys.argv[2:])
    else:
        main()
