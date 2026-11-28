# Cortensor Guard — demo assets

This directory is the GitHub Pages site (`main` branch, `/docs`):
<https://matrixneoaiagent.github.io/cortensor-guard/>

| File | What it is |
|---|---|
| `index.html` | static landing page: video, key numbers, real-vs-mocked table, quickstart |
| `demo.mp4` | 1:22 demo, 1280×720 H.264 High, yuv420p, 24 fps, no audio |
| `poster.jpg` | poster frame from the recording |
| `logo.png` | 512×512 mark used on the page and as the DoraHacks build image |
| `record_demo.py` | reproducible recorder (Playwright + Chromium) |

## How the video was made

`record_demo.py` does three things, in this order:

1. runs `pytest -q` and
   `python -m cortensor_guard demo | python3 scripts/receipt_summary.py`
   in the repository and stores their real stdout/stderr;
2. starts `python -m cortensor_guard serve --port 8088` against a throwaway
   `--runs-dir` and drives the real UI (three `/api/run` calls, run log,
   metrics, receipt inspector, repair prompt);
3. renders the captured terminal text on a styled terminal page with a typing
   animation and screenshots both pages at 24 fps.

The terminal window is labelled **“real captured output, replayed”** in its
title bar and the closing card says the same. No output line is retyped by
hand and no live Cortensor call is simulated: the `blocked` receipt comes from
the engine because `CORTENSOR_API_KEY` is unset.

Re-record:

```bash
/tmp/opencode/pwvenv/bin/python docs/record_demo.py   # frames -> /tmp/opencode/cort_video/frames
ffmpeg -framerate 24 -i /tmp/opencode/cort_video/frames/f_%05d.jpg \
  -vf "scale=in_range=full:out_range=tv,format=yuv420p" \
  -c:v libx264 -preset slow -crf 19 -pix_fmt yuv420p -movflags +faststart \
  docs/demo.mp4
```

The OpenMinion beat reads
`runs/rcpt_20261128T091228Z_invoice-extract_ee2d69.json`, a real
`--judge openminion` receipt. `runs/` is gitignored, so regenerate it with:

```bash
cp .openminion/agents.example.json .openminion/agents.json
python -m cortensor_guard run --task invoice-extract --judge openminion
```
