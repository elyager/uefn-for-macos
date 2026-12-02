# MetalSharp Observatory

A local dashboard for UEFN launch status, decision options, run history, live editor CPU/memory, and searchable logs. Uses Python's standard library and buildless HTML, CSS, and JavaScript; no installation or external services are required.

From the checkout root, with Python 3.10 or later:

```sh
python3 -m scripts.dashboard
```

Open [the dashboard](http://127.0.0.1:8765/) in Chrome. The server listens only on loopback and provides read-only access. Stop it with Ctrl+C. Use `--port 8766` to choose another port. For a launcher installed with a custom state folder:

```sh
python3 -m scripts.dashboard --state-dir "/path/to/launcher-state"
```

The dashboard reads `logs/`, `.runtime/metalsharp/`, and the standard `UEFN Apple Silicon` and `UEFN MetalSharp` folders under `~/Library/Application Support`. It shows up to 60 recent runs. Run history and resource graphs use available evidence; missing values stay empty. The resource history is held in server memory for the latest 120 samples and starts when the dashboard starts. It does not measure FPS or prove UI responsiveness.

The native launcher writes `decisions.jsonl` in each new run folder. The MetalSharp launcher writes `launch-<timestamp>.decisions.jsonl` next to its launch log. Receipts contain the applied choice, declared alternatives, the branch reason, a UTC timestamp, and elapsed time from the start of the receipt. That elapsed time is not a measurement of how long the decision took. Failed telemetry writes produce a warning without interrupting the launch. Checks, dry runs, and prepare-only operations do not create decision receipts.

Earlier runs show settings reconstructed from their metadata or log location, with the choice time marked unavailable. A missing result is labeled unfinished, rather than assumed to be running or successful. Editor process metrics are detected by the editor executable name; Wine processes that have not yet adopted that name are not counted. An active process is associated with a native run only when its recorded PID matches. Portable launcher receipts do not record a child PID, so their per-run outcome remains unfinished until a result arrives, even when global editor metrics are active.

Large log files are sampled from their beginning and end, up to 256 KiB each. Error/warning counts describe the sampled text, and the viewer retains up to 600 recent sampled lines. Common credential fields and authorization headers are redacted before they reach the browser. The dashboard does not read Epic account files, launch editors, change runtimes, or verify editing/saving/reopening. Export snapshot downloads the sanitized dashboard data as JSON.

The recorder is included in the launchers in this checkout. Existing installed apps need to be rebuilt with these sources to emit receipts. No runtime download or app rebuild is needed to inspect historical logs.

Targeted checks:

```sh
python3 -m unittest discover -s tests -p 'test_dashboard.py'
python3 -m unittest discover -s tests -p 'test_native_uefn.py'
python3 -m unittest discover -s tests -p 'test_mullion_distribution.py'
node --check tools/runtime-dashboard/app.mjs
```
