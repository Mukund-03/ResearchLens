# Figure loading validation

The application changes are covered by the existing standard-library backend tests and Node frontend tests. These tools keep inspection, image exports and performance results outside the application data stores.

From the project root:

```powershell
.venv/Scripts/python.exe -B -m unittest tests.test_figure_images
.venv/Scripts/python.exe -B -m unittest discover tests
npm --prefix frontend test
npm --prefix frontend run build
```

The SQL tests create a disposable loopback PostgreSQL cluster. They never apply migrations to the configured Supabase database. Some Windows sandbox environments need permission to create test subprocesses/temporary directories. There is no new dependency.

## Reproduce HTTP admission and queue measurements

Start the isolated fixture in one terminal:

```powershell
.venv/Scripts/python.exe -B -m benchmarks.figure_loading.serve_fixture
```

In another terminal:

```powershell
node benchmarks/figure_loading/run_queue.mjs --output benchmarks/figure_loading/queue_rerun.json
.venv/Scripts/python.exe -B -m benchmarks.figure_loading.reproduce_capacity --output benchmarks/figure_loading/admission_rerun.json --concurrency 3
```

Outputs use exclusive creation; choose a fresh filename each time. Preserve `before.json`, `after.json` and `queue_measurements.json`. The original pre-change admission results cannot be reproduced by the modified application without using an old checkout.

The queue test uses the production frontend `ImageLoader`, production figure endpoint/admission, real exported PNG bytes, and HTTP over loopback. Authentication/ownership and a 150ms upstream delay are fixtures. Four cards become eligible at a time through **simulated** viewport events. Two consumers request each card to verify inflight deduplication, then a complete remount checks caching. The 40 case uses the actual RSA paper's elements; the 100 case repeats those images with distinct fixture element IDs. It measures first received blob, not browser paint or live Supabase end-to-end latency.

## Browser fixture

```powershell
npm --prefix frontend run dev -- --host 127.0.0.1
```

Open the port printed by Vite followed by `/tests/fixtures/figure-loading.html`. Use **Reset 40**, **Stress 100**, **Scroll through all**, **Inject one 429**, **Toggle gallery**, **Switch revision** and **Read measurements**. This renders the real `PrivateImage` component under React StrictMode with real stored image bytes and a mocked authenticated API. The fixture is not part of the production build entry point. Its filesystem URL assumes this checkout at `E:/Projects/ReasearchLens`.

Live browser acceptance was blocked in this task: the browser connector was unavailable, then native browser automation stopped because the current URL could not be determined with sufficient confidence. The fixture exists for follow-up verification; no browser-paint measurements are claimed.

## Existing read-only exports

`inspect_assets.py` used the existing restricted database role/RLS to inspect READY active revisions, then downloaded three Storage samples using the configured operator credential. `download_figures.py` exported the selected active revision's 40 figures. Both only perform SELECT/Storage GET operations. Do not run these again against the saved results directory: inspection artifacts intentionally describe this run, and measurement files refuse overwrite. No embedding, generation, upload or ingestion call is made by these utilities.

The private PNGs and corpus identifiers are excluded by the local `.gitignore`. Keep them available locally for the fixture. `file_inventory.json` lists every source/report/export file created for this task, including the ignored files. `REPORT.md` separates repository facts, live Storage measurements, isolated measurements and unavailable validation.
