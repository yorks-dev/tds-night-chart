# Night chart agent

An unattended agent for "The chart without a CSV" question in TDS GA6.

- `.github/workflows/night-chart.yml` runs every 15 minutes on GitHub Actions; each run watches for about 50 minutes, so the watcher is almost always on.
- `watcher.py` checks the chart status every 30 seconds. When a chart opens it runs Claude Code (headless, with a Playwright browser) using `agent_prompt.md`.
- The agent writes `report.json` (assignment ID and exact whole-dollar values per date code) and `extract.txt` (the extraction script and notes).
- The watcher checks the files contain no tokens or emails, commits them, and submits the commit permalink. If some values are wrong it retries with the grader's feedback while the chart is open.

Credentials are GitHub Actions secrets and are never committed.
