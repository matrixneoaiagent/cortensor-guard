#!/usr/bin/env python3
"""Record docs/demo.mp4 for Cortensor Guard.

What is real in this video:

* the terminal text is the captured stdout/stderr of the exact commands shown
  (`pytest -q`, `python -m cortensor_guard demo | scripts/receipt_summary.py`);
  it is replayed with a typing animation, never retyped by hand;
* the web UI is the real `python -m cortensor_guard serve --port 8088` server
  in headless Chromium, and the three runs are real `/api/run` calls that write
  real receipts into a throwaway runs directory;
* the `blocked` receipt is produced by the engine because `CORTENSOR_API_KEY`
  is not set. No live inference is faked.

Usage (from the repository root):

    /tmp/opencode/pwvenv/bin/python docs/record_demo.py            # record
    ffmpeg -framerate 24 -i /tmp/opencode/cort_video/frames/f_%05d.jpg \
      -c:v libx264 -crf 20 -pix_fmt yuv420p -movflags +faststart docs/demo.mp4

Requires Playwright + Chromium (`CHROMIUM` overrides the executable).
"""

from __future__ import annotations

import argparse
import html
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
FPS = 24
WIDTH, HEIGHT = 1280, 720
CHROMIUM = os.environ.get("CHROMIUM", "/home/kozak/.local/bin/chromium")
PY = ROOT / ".venv" / "bin" / "python"
if not PY.exists():
    PY = Path(sys.executable)


# ----------------------------------------------------------------- terminal page
TERM_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><style>
  :root {
    --bg:#070a0f; --panel:#0d1219; --line:#1d2836; --text:#dbe4f0;
    --muted:#7f8ea3; --green:#5ee6a8; --red:#ff7b8a; --amber:#f5c451;
    --blue:#7cb7ff; --violet:#b9a4ff;
  }
  * { box-sizing: border-box; }
  html, body { margin:0; width:1280px; height:720px; overflow:hidden;
    background: radial-gradient(1100px 520px at 8% -10%, #12202f 0%, transparent 62%),
                radial-gradient(900px 460px at 100% 0%, #14251f 0%, transparent 58%), var(--bg);
    color:var(--text); font-family: ui-monospace, "DejaVu Sans Mono", Menlo, monospace; }
  .win { position:absolute; left:24px; right:24px; top:20px; bottom:88px;
    background: linear-gradient(180deg,#0e141d,#0a0f16); border:1px solid var(--line);
    border-radius:12px; overflow:hidden; box-shadow: 0 24px 60px rgba(0,0,0,.55); }
  .bar { height:38px; display:flex; align-items:center; gap:8px; padding:0 14px;
    background:#0b1119; border-bottom:1px solid var(--line); }
  .dot { width:10px; height:10px; border-radius:50%; }
  .r{background:#ff5f57}.y{background:#febc2e}.g{background:#28c840}
  .wintitle { margin-left:10px; color:var(--muted); font-size:12px; letter-spacing:.4px; }
  .wintitle b { color:#a9b7c9; font-weight:600; }
  .hbadge { margin-left:auto; font-size:11px; letter-spacing:.9px; padding:4px 9px;
    border-radius:999px; border:1px solid #4a3a15; background:#1d1809; color:var(--amber); }
  .term { padding:16px 20px 22px; height: calc(100% - 38px); overflow:hidden;
    font-size:15.5px; line-height:1.44; }
  .line { white-space:pre-wrap; word-break:break-word; }
  .muted { color:var(--muted); } .green { color:var(--green); } .red { color:var(--red); }
  .amber { color:var(--amber); } .blue { color:var(--blue); } .violet { color:var(--violet); }
  .b { font-weight:700; } .accent { color:#8ff0c4; font-weight:700; }
  .cmd { color:#e8eef7; }
  .ps { color:var(--violet); font-weight:700; } .psep { color:var(--muted); }
  .cursor { display:inline-block; width:8px; height:15px; background:#8ff0c4;
    vertical-align:-2px; animation: blink 1s steps(1) infinite; }
  @keyframes blink { 50% { opacity:0; } }
  .card { height:100%; display:flex; flex-direction:column; justify-content:center;
    padding:0 44px; gap:14px; }
  .kicker { color:var(--amber); font-size:12px; letter-spacing:2.2px; }
  .card h1 { font-family: ui-sans-serif, system-ui, sans-serif; font-size:58px;
    margin:0; letter-spacing:-1px; }
  .card h1 span { color:#7cf0b3; }
  .lede { font-family: ui-sans-serif, system-ui, sans-serif; font-size:21px; color:#c6d3e4; margin:0; }
  .flow { font-size:13px; color:var(--muted); margin:2px 0 6px; }
  .chips { display:flex; gap:10px; flex-wrap:wrap; }
  .chips span { border:1px solid var(--line); background:#0c1420; color:#9fb1c7;
    border-radius:999px; padding:6px 12px; font-size:11px; letter-spacing:.8px; }
  .chips span.hot { border-color:#4a3a15; background:#1d1809; color:var(--amber); }
  .bullets { display:grid; gap:9px; margin-top:10px; font-size:14px; color:#c2cfdf; }
  .bullets div::before { content:"▸ "; color:#7cf0b3; }
  .links { margin-top:12px; font-size:15px; color:#9fd8ff; }
  .links div { margin-top:4px; }
  .cap { position:absolute; left:24px; right:24px; bottom:16px; height:58px;
    display:flex; align-items:center; gap:14px; padding:0 16px;
    background: rgba(12,18,27,.92); border:1px solid var(--line); border-radius:10px; }
  .cap .n { font-size:11px; color:#0b0f14; background:#7cf0b3; border-radius:6px;
    padding:3px 7px; font-weight:700; letter-spacing:.5px; white-space:nowrap; }
  .cap .t { font-family: ui-sans-serif, system-ui, sans-serif; font-size:15px;
    color:#e8eef7; font-weight:600; white-space:nowrap; }
  .cap .s { font-family: ui-sans-serif, system-ui, sans-serif; font-size:12.5px;
    color:var(--muted); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
</style></head>
<body>
  <div class="win">
    <div class="bar">
      <span class="dot r"></span><span class="dot y"></span><span class="dot g"></span>
      <span class="wintitle"><b>bash</b> — cortensor-guard · real captured output, replayed</span>
      <span class="hbadge" id="hbadge">MOCK CORTENSOR</span>
    </div>
    <div class="term" id="out"></div>
  </div>
  <div class="cap">
    <span class="n" id="capN">1/4</span>
    <span class="t" id="capT"></span>
    <span class="s" id="capS"></span>
  </div>
<script>
const out = document.getElementById('out');
let cmdText = null;
function scroll() { out.scrollTop = out.scrollHeight; }
window.T = {
  clear() { out.innerHTML = ''; cmdText = null; },
  badge(text, show) {
    const b = document.getElementById('hbadge');
    b.textContent = text; b.style.display = show === false ? 'none' : '';
  },
  card(inner) { out.innerHTML = '<div class="card">' + inner + '</div>'; },
  prompt(prefix) {
    const d = document.createElement('div');
    d.className = 'line cmd';
    d.innerHTML = '<span class="ps">' + (prefix || 'cortensor-guard') + '</span>' +
      '<span class="psep"> $ </span><span class="ct"></span>' +
      '<span class="cursor"></span>';
    out.appendChild(d); cmdText = d.querySelector('.ct'); scroll();
  },
  type(text) { if (cmdText) { cmdText.textContent += text; scroll(); } },
  endcmd() {
    if (!cmdText) return;
    const c = cmdText.parentElement && cmdText.parentElement.querySelector('.cursor');
    if (c) c.remove();
    cmdText = null;
  },
  print(text, cls) {
    const d = document.createElement('div');
    d.className = 'line ' + (cls || '');
    d.textContent = text;
    out.appendChild(d); scroll();
  },
  caption(n, t, s) {
    document.getElementById('capN').textContent = n;
    document.getElementById('capT').textContent = t;
    document.getElementById('capS').textContent = s;
  },
};
</script>
</body></html>
"""

UI_CAPTION = """
(() => {
  const bar = document.createElement('div');
  bar.id = '__vidcap';
  bar.style.cssText = [
    'position:fixed','left:0','right:0','bottom:0','height:56px','z-index:2147483647',
    'display:flex','align-items:center','gap:14px','padding:0 18px',
    'background:rgba(8,11,17,.94)','border-top:1px solid #243049',
    'font-family:ui-sans-serif,system-ui,sans-serif'
  ].join(';');
  bar.innerHTML =
    '<span id="__vidn" style="font:700 11px/1 ui-monospace,monospace;color:#0b0f14;' +
      'background:#7cf0b3;border-radius:6px;padding:4px 8px;letter-spacing:.5px">3/4</span>' +
    '<span id="__vidt" style="font:600 15px/1.2 ui-sans-serif,system-ui;color:#e8edf7"></span>' +
    '<span id="__vids" style="font:12.5px/1.2 ui-sans-serif,system-ui;color:#8d9ab3;' +
      'overflow:hidden;text-overflow:ellipsis;white-space:nowrap"></span>' +
    '<span style="margin-left:auto;font:600 10.5px/1 ui-monospace,monospace;color:#f5c451;' +
      'border:1px solid #4a3a15;background:#1d1809;border-radius:999px;padding:5px 9px;' +
      'letter-spacing:.9px;white-space:nowrap">LIVE BROWSER · MOCK CORTENSOR</span>';
  document.body.appendChild(bar);
  window.__vidcap = (n, t, s) => {
    document.getElementById('__vidn').textContent = n;
    document.getElementById('__vidt').textContent = t;
    document.getElementById('__vids').textContent = s;
  };
})();
"""


class Recorder:
    def __init__(self, term_page, ui_page, frames_dir: Path):
        self.term = term_page
        self.ui = ui_page
        self.scene = "term"
        self.dir = frames_dir
        self.n = 0

    def frame(self) -> None:
        page = self.term if self.scene == "term" else self.ui
        page.screenshot(
            path=str(self.dir / f"f_{self.n:05d}.jpg"), type="jpeg", quality=92
        )
        self.n += 1

    def hold(self, seconds: float) -> None:
        for _ in range(max(1, round(seconds * FPS))):
            self.frame()

    # ---------------------------------------------------------- terminal side
    def term_clear(self) -> None:
        self.scene = "term"
        self.term.evaluate("T.clear()")
        self.hold(0.05)

    def term_card(self, inner: str) -> None:
        self.scene = "term"
        self.term.evaluate("(html) => { T.clear(); T.badge('', false); T.card(html); }", inner)
        self.hold(0.05)

    def caption(self, n: str, title: str, sub: str) -> None:
        self.term.evaluate(
            "([n,t,s]) => T.caption(n,t,s)", [n, title, sub]
        )
        self.ui.evaluate(
            "([n,t,s]) => window.__vidcap(n,t,s)", [n, title, sub]
        )

    def term_cmd(self, command: str, *, prefix: str = "cortensor-guard") -> None:
        self.scene = "term"
        self.term.evaluate("(p) => T.prompt(p)", prefix)
        self.hold(0.12)
        for i in range(0, len(command), 2):
            self.term.evaluate("(s) => T.type(s)", command[i : i + 2])
            self.hold(1 / FPS)
        self.term.evaluate("T.endcmd()")
        self.hold(0.25)

    def term_line(self, text: str, cls: str = "", pause: float = 0.0) -> None:
        self.term.evaluate("([t,c]) => T.print(t,c)", [text, cls])
        self.hold(0.06 + pause)

    def term_lines(self, lines, *, gap: float = 0.06) -> None:
        for text, cls in lines:
            self.term.evaluate("([t,c]) => T.print(t,c)", [text, cls])
            self.hold(gap)

    # ---------------------------------------------------------------- UI side
    def ui_shot_start(self) -> None:
        self.scene = "ui"

    def ui_caption(self, n: str, t: str, s: str) -> None:
        self.ui.evaluate("([n,t,s]) => window.__vidcap(n,t,s)", [n, t, s])


def run_command(args: list[str], cwd: Path, timeout: int = 300) -> str:
    env = dict(os.environ)
    env.pop("CORTENSOR_API_KEY", None)
    proc = subprocess.run(
        args, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env
    )
    return (proc.stdout + proc.stderr).strip()


def wait_http(url: str, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError(f"{url} did not become ready")


def parse_summary(text: str):
    """Split the summary into (block-name, [(line, class)]) blocks."""
    blocks: list[tuple[str, list[tuple[str, str]]]] = []
    current: list[tuple[str, str]] | None = None
    name = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("scenario="):
            name = line.split("=", 1)[1].split()[0]
            current = [(line, "accent")]
            blocks.append((name, current))
        elif current is not None:
            cls = ""
            if "status=success" in line:
                cls = "green"
            elif "status=blocked" in line or "rejected" in line:
                cls = "red"
            elif "recovered_by=escalation" in line or "recovered_by=retry" in line:
                cls = "amber"
            elif line.strip().startswith("hash="):
                cls = "muted"
            current.append((line, cls))
    return blocks


def build_script(rec: Recorder, pytest_out: str, demo_out: str, omini_out: str, ui_url: str, out_dir: Path):
    # ---------------------------------------------------------------- title
    rec.term_card(
        """
        <div class="kicker">CORTENSOR HACKATHON #5 · DORAHACKS 2418</div>
        <h1>Cortensor <span>Guard</span></h1>
        <p class="lede">Verifiable inference routing for Cortensor</p>
        <p class="flow">deterministic contract → OpenMinion judge → repair / retry → escalation → signed receipt</p>
        <div class="chips">
          <span class="hot">MOCK CORTENSOR (no API key)</span>
          <span>OpenMinion 0.1.24</span>
          <span>38 offline tests</span>
          <span>Python 3.13</span>
        </div>
        """
    )
    rec.caption("1/5", "Cortensor Guard", "A checkable workflow around Cortensor inference — not a chat UI")
    rec.hold(8.0)

    # ---------------------------------------------------------------- tests
    rec.term_clear()
    rec.term.evaluate("T.badge('MOCK CORTENSOR', true)")
    rec.caption("1/5", "Tests", "38 offline tests; nothing calls the network and no key is needed")
    rec.term_cmd("pytest -q")
    for line in pytest_out.splitlines():
        rec.term_line(line, "green" if "passed" in line else "muted", pause=0.45)
    rec.hold(3.2)

    # ----------------------------------------------------- real OpenMinion run
    rec.term_clear()
    rec.term.evaluate("T.badge('MOCK INFERENCE · REAL SDK', true)")
    rec.caption(
        "2/5",
        "OpenMinion judge — real SDK run",
        "Agent.run + READ_ONLY tool + typed output; receipt from 09:12Z",
    )
    rec.term_cmd(
        "python3 scripts/receipt_summary.py --receipt "
        "runs/rcpt_20261128T091228Z_invoice-extract_ee2d69.json"
    )
    for line in omini_out.splitlines():
        cls = "green" if "status=success" in line or "status=pass" in line else ""
        rec.term_line(line, cls, pause=0.16)
    rec.hold(4.5)

    # ------------------------------------------------------------ demo trace
    rec.term_clear()
    rec.term.evaluate("T.badge('MOCK CORTENSOR', true)")
    rec.caption(
        "3/5",
        "Real demo receipts",
        "python -m cortensor_guard demo  →  one signed receipt per scenario",
    )
    rec.term_cmd("python -m cortensor_guard demo | python3 scripts/receipt_summary.py")

    blocks = parse_summary(demo_out)
    captions = {
        "success": (
            "Success",
            "one attempt: deterministic contract and semantic judge both pass",
        ),
        "retry": (
            "Retry",
            "validator errors are fed back verbatim into the repair prompt",
        ),
        "escalation": (
            "Escalation",
            "primary fails twice → stronger model recovers (recovered_by=escalation)",
        ),
        "mock_vs_live": (
            "LIVE BLOCKED",
            "no CORTENSOR_API_KEY → status=blocked, the guard refuses to fake a run",
        ),
    }
    for name, lines in blocks:
        title, sub = captions.get(name, (name, ""))
        rec.caption("3/5", title, sub)
        rec.hold(0.7)
        for text, cls in lines:
            rec.term_line(text, cls, pause=0.04)
        rec.hold(4.2 if name != "mock_vs_live" else 5.8)

    rec.hold(2.0)

    # ---------------------------------------------------------------- web UI
    rec.scene = "ui"
    rec.ui_caption("4/5", "Web UI", "python -m cortensor_guard serve --port 8088 · real runs")
    rec.ui.evaluate("window.scrollTo(0,0)")
    rec.hold(3.4)

    def click_task(task_id: str):
        rec.ui.click(f'button[data-task="{task_id}"]')
        rec.ui.wait_for_function(
            "(id) => document.querySelectorAll('tr.row').length > 0 && "
            "!document.querySelector('button[data-task]:disabled')",
            arg=task_id,
            timeout=20000,
        )
        rec.hold(0.2)

    # run 1: success
    rec.ui_caption("4/5", "Run 1 — success", "one attempt, contract + judge pass")
    click_task("invoice-extract")
    rec.ui.evaluate("document.querySelector('#detail').scrollIntoView({block:'center'})")
    rec.hold(4.0)

    # run 2: retry, then open the repair prompt
    rec.ui.evaluate("window.scrollTo(0,0)")
    rec.ui_caption("4/5", "Run 2 — retry", "2 attempts: the validator error drives the second prompt")
    click_task("support-triage")
    rec.ui.evaluate("document.querySelector('#detail').scrollIntoView({block:'center'})")
    rec.hold(3.0)
    rec.ui.evaluate(
        """() => {
          const attempts = document.querySelectorAll('#detail .attempt');
          const last = attempts[attempts.length - 1];
          const summaries = last.querySelectorAll('details summary');
          if (summaries.length > 1) summaries[summaries.length - 1].click();
        }"""
    )
    rec.hold(4.0)

    # run 3: escalation
    rec.ui.evaluate("window.scrollTo(0,0)")
    rec.ui_caption("4/5", "Run 3 — escalation", "3 attempts, recovered by gemma3:27b-gpu")
    click_task("refund-math")
    rec.ui.evaluate("document.querySelector('#detail').scrollIntoView({block:'center'})")
    rec.hold(4.4)

    # metrics
    rec.ui.evaluate("window.scrollTo(0,0)")
    rec.ui_caption("4/5", "Metrics", "3 runs · 100% success · 2 retried · 1 escalated · local cost estimate")
    rec.hold(4.0)

    # ------------------------------------------------------------- closing
    rec.term_clear()
    rec.term.evaluate("T.badge('', false)")
    rec.term_card(
        """
        <div class="kicker">WHAT IS REAL, WHAT IS MOCKED</div>
        <h1 style="font-size:36px">Honest by construction</h1>
        <div class="bullets">
          <div>Terminal text is captured stdout of the commands shown, replayed — not retyped.</div>
          <div>Web UI runs are real /api/run calls writing real receipts.</div>
          <div>Default inference is a local mock of the documented Cortensor Portal/router shapes.</div>
          <div>Without CORTENSOR_API_KEY the live path returns <b>blocked</b> — never a fake answer.</div>
          <div>No spending, no staking, no wallet keys, no token purchase.</div>
        </div>
        <div class="links">
          <div>github.com/matrixneoaiagent/cortensor-guard</div>
          <div>matrixneoaiagent.github.io/cortensor-guard</div>
        </div>
        """
    )
    rec.caption("5/5", "Cortensor Guard", "38 tests · OpenMinion 0.1.24 · receipts you can audit")
    rec.hold(9.5)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/tmp/opencode/cort_video")
    parser.add_argument("--skip-capture", action="store_true")
    args = parser.parse_args()

    out_dir = Path(args.out)
    frames = out_dir / "frames"
    if frames.exists():
        shutil.rmtree(frames)
    frames.mkdir(parents=True)
    runs_dir = out_dir / "runs"
    if runs_dir.exists():
        shutil.rmtree(runs_dir)
    runs_dir.mkdir(parents=True)

    capture_file = out_dir / "capture.json"
    if args.skip_capture and capture_file.exists():
        capture = json.loads(capture_file.read_text())
    else:
        print("capturing pytest + demo output ...", flush=True)
        pytest_out = run_command([str(PY), "-m", "pytest", "-q"], ROOT)
        demo_out = run_command(
            [
                "bash",
                "-lc",
                f"{PY} -m cortensor_guard demo | {PY} scripts/receipt_summary.py",
            ],
            ROOT,
        )
        omini_out = run_command(
            [
                str(PY),
                "scripts/receipt_summary.py",
                "--receipt",
                "runs/rcpt_20261128T091228Z_invoice-extract_ee2d69.json",
            ],
            ROOT,
        )
        capture = {"pytest": pytest_out, "demo": demo_out, "openminion": omini_out}
        capture_file.write_text(json.dumps(capture, indent=2))
    print(capture["pytest"].splitlines()[-1], flush=True)

    port = 8088
    server = subprocess.Popen(
        [
            str(PY),
            "-m",
            "cortensor_guard",
            "serve",
            "--port",
            str(port),
            "--runs-dir",
            str(runs_dir),
        ],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}/"
    try:
        wait_http(url)
        with sync_playwright() as play:
            browser = play.chromium.launch(
                headless=True, executable_path=CHROMIUM, args=["--force-color-profile=srgb"]
            )
            context = browser.new_context(
                viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1
            )
            term_page = context.new_page()
            term_page.set_content(TERM_HTML)

            ui_page = context.new_page()
            ui_page.goto(url, wait_until="networkidle")
            ui_page.wait_for_selector("#tasks .task", timeout=15000)
            ui_page.evaluate(UI_CAPTION)
            ui_page.evaluate("document.body.style.paddingBottom = '56px'")
            ui_page.evaluate("document.body.style.zoom = '0.9'")

            rec = Recorder(term_page, ui_page, frames)
            build_script(rec, capture["pytest"], capture["demo"], capture["openminion"], url, out_dir)
            print(f"captured {rec.n} frames", flush=True)

            term_page.close()
            ui_page.close()
            context.close()
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
