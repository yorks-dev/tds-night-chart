# Task: extract exact revenue values from an interactive chart

You are running unattended in a GitHub Actions runner. Nobody can answer questions. Work fast: the chart closes soon.

## Inputs
- The chart page URL is in the environment variable `CHART_URL`. It contains a private sign-in token.
  **Never print it, never write it (or any email address or token) into any file.** Always read it in code with `os.environ["CHART_URL"]`.
- Python 3 with Playwright (Chromium already installed), requests, pandas and numpy are available. Node is available too.
- Use the `work/` folder for scratch files (it is not committed).

## Goal
The page shows an interactive revenue chart with an assignment ID and dates labelled with date codes (like `D01`, `D02`, ...).
Find the **exact** whole-dollar revenue for **every** date code shown.

## How to approach it
1. Load the page with Playwright (headless Chromium), wait for it to render, and save `page.content()` plus every network response
   (`page.on("response", ...)`) to `work/`. Read the instructions printed on the page itself and follow them.
2. Look for the underlying data first: inline JSON or JS variables in `<script>`, `data-*` attributes, SVG element attributes,
   chart-library objects (e.g. `window.Chart`, ECharts/Plotly/Vega/D3 bound data via `__data__`), or JSON fetched over the network.
   Data may be encoded, scaled, shuffled or split; decode it carefully.
3. If the exact numbers are only shown on interaction, hover/click/focus every point or bar (and use any controls such as
   zoom, legend toggles, pagination or a data-table view) and read the tooltip text. Make sure you cover every date code.
4. Cross-check: values from two methods should agree; the count of date codes must match what the chart shows.
   Values must be integers (whole dollars), not rounded axis readings. Strip `$` and `,`.

## Outputs (write exactly these, in the current directory)
- `report.json`: `{"assignment": "<ID shown on the chart>", "values": {"D01": 12345, "D02": 67890, ...}}`
  using the exact date codes as shown, every value a JSON integer.
- `extract.txt`: the complete extraction script you used (reading the URL from `CHART_URL`), plus short notes on how the
  values were obtained, so the result is reproducible. No tokens, URLs with tokens, or email addresses.
- Leave `README.md` as it is.

Do not run any git commands, do not submit anything; the harness commits and submits your files.
When done, reply with one line: the assignment ID and the number of values written.
