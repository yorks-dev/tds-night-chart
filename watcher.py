"""Night-chart watcher for TDS GA6 Q2.

Runs inside GitHub Actions. Polls the exam's chart status every 30 s. When a chart
opens it runs a Claude Code agent (headless, with Playwright) to extract the
values, commits report.json + extract.txt + README.md, submits the commit
permalink, and retries with feedback until full marks or the window closes.

Secrets come only from env vars (EXAM_EMAIL, QUIZ_SIGN, ANTHROPIC_API_KEY) and are
never written to the repo.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE = "https://exam.sanand.workers.dev"
QID = "q-night-chart-server"
EMAIL = os.environ.get("EXAM_EMAIL", "")
SIGN = os.environ.get("QUIZ_SIGN", "")
RUN_MINUTES = float(os.environ.get("RUN_MINUTES", "50"))
POLL_SECONDS = 30
MAX_ATTEMPTS = int(os.environ.get("MAX_ATTEMPTS", "4"))
AGENT_TIMEOUT = int(os.environ.get("AGENT_TIMEOUT", "1500"))  # seconds per agent run
SELFTEST = os.environ.get("SELFTEST", "") == "true"
REPO = os.environ.get("GITHUB_REPOSITORY", "")
ROOT = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(ROOT, "work")  # gitignored scratch space


def log(*a):
    print(datetime.now(timezone.utc).strftime("%H:%M:%S"), *a, flush=True)


def params():
    return urllib.parse.urlencode({"email": EMAIL, "quizSign": SIGN, "questionId": QID})


def http(url, data=None, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "night-chart-watcher", "Content-Type": "application/json"})
    body = json.dumps(data).encode() if data is not None else None
    try:
        with urllib.request.urlopen(req, body, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace"), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), ""


def status():
    code, text, _ = http(f"{BASE}/night-chart-status?{params()}")
    if code != 200:
        raise RuntimeError(f"status HTTP {code}: {text[:200]}")
    return json.loads(text)


def submit(permalink):
    code, text, _ = http(f"{BASE}/night-chart-submit", {"email": EMAIL, "quizSign": SIGN, "url": permalink})
    try:
        j = json.loads(text)
    except Exception:
        j = {"error": text[:300]}
    j["_http"] = code
    return j


def git(*args, check=True):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def no_secrets(text):
    for s in (EMAIL, SIGN):
        if s and s in text:
            return False
    # also catch any email address or quizSign-like token
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text):
        return False
    if re.search(r"v2\.\d{9,}\.", text):
        return False
    return True


def validate_report():
    path = os.path.join(ROOT, "report.json")
    rep = json.load(open(path, encoding="utf-8"))
    assert isinstance(rep.get("assignment"), str) and rep["assignment"], "missing assignment"
    vals = rep.get("values")
    assert isinstance(vals, dict) and vals, "missing values"
    for k, v in vals.items():
        assert isinstance(v, int) and not isinstance(v, bool), f"value for {k} is not an int"
    for f in ("report.json", "extract.txt", "README.md"):
        p = os.path.join(ROOT, f)
        assert os.path.exists(p), f"{f} missing"
        assert no_secrets(open(p, encoding="utf-8").read()), f"{f} contains an email or token"
    return rep


def run_agent(chart_url, feedback=""):
    os.makedirs(WORK, exist_ok=True)
    prompt = open(os.path.join(ROOT, "agent_prompt.md"), encoding="utf-8").read()
    if feedback:
        prompt += "\n\n## Feedback from the previous attempt\n" + feedback
    env = dict(os.environ, CHART_URL=chart_url)
    if os.environ.get("ANTHROPIC_API_KEY"):
        cmd = ["claude", "-p", prompt, "--model", os.environ.get("AGENT_MODEL", "opus"),
               "--dangerously-skip-permissions", "--max-turns", "80", "--output-format", "text"]
    else:  # AI Pipe: our own tool loop over OpenAI / Gemini models
        cmd = [sys.executable, os.path.join(ROOT, "agent.py"), os.path.join(ROOT, "agent_prompt.md"), feedback]
    log("starting agent:", cmd[0] if cmd[0] == "claude" else "agent.py (AI Pipe)")
    t = time.time()
    try:
        r = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=AGENT_TIMEOUT)
        out = (r.stdout or "")[-6000:] + (r.stderr or "")[-2000:]
        log(f"agent finished in {time.time()-t:.0f}s, exit {r.returncode}")
    except subprocess.TimeoutExpired:
        out = "agent timed out"
        log(out)
    for s in (EMAIL, SIGN):
        if s:
            out = out.replace(s, "***")
    print(out, flush=True)


def publish(attempt):
    git("add", "report.json", "extract.txt", "README.md")
    if git("status", "--porcelain", "report.json", "extract.txt", "README.md"):
        git("commit", "-m", f"Night chart report, attempt {attempt}")
    git("push", "origin", "HEAD")
    sha = git("rev-parse", "HEAD")
    return f"https://github.com/{REPO}/blob/{sha}/report.json"


def parse_deadline(d):
    """The API sends the deadline as epoch milliseconds (an int); also accept seconds or an ISO string."""
    try:
        if isinstance(d, (int, float)) and not isinstance(d, bool):
            return d / 1000 if d > 1e11 else float(d)
        if isinstance(d, str) and d.strip():
            s = d.strip()
            if s.replace(".", "", 1).isdigit():
                return parse_deadline(float(s))
            return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        pass
    return time.time() + 1800


def handle_open_chart(st):
    deadline = parse_deadline(st.get("deadline"))
    chart_url = f"{BASE}/questionData?{params()}"
    feedback = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        if time.time() > deadline - 60:
            log("window about to close; stopping attempts")
            return
        run_agent(chart_url, feedback)
        try:
            rep = validate_report()
        except Exception as e:
            feedback = f"Your output failed validation: {e}. Fix it."
            log("validation failed:", e)
            continue
        permalink = publish(attempt)
        log("submitting", permalink)
        res = submit(permalink)
        log("result:", {k: v for k, v in res.items() if k in ("correct", "total", "score", "error", "_http")})
        if res.get("correct") is not None and res.get("correct") == res.get("total"):
            log("full marks")
            return
        feedback = (f"The grader said: {json.dumps({k: v for k, v in res.items() if k != '_http'})}. "
                    f"Your report had {len(rep['values'])} dates for assignment {rep['assignment']}. "
                    "Some values or dates are wrong or missing. Re-check every date code and read the exact "
                    "values again (data source, tooltips, axis scale, rounding), then rewrite report.json and extract.txt.")


def selftest():
    """Run the agent on a local fake chart to prove Claude + Playwright work. No commit, no submit."""
    fake = os.path.join(ROOT, "selftest", "fake_chart.html")
    run_agent("file://" + fake)
    rep = validate_report()
    truth = json.load(open(os.path.join(ROOT, "selftest", "truth.json")))
    ok = sum(rep["values"].get(k) == v for k, v in truth["values"].items())
    log(f"selftest: {ok}/{len(truth['values'])} values correct, assignment {'ok' if rep['assignment']==truth['assignment'] else 'WRONG'}")
    git("checkout", "--", "report.json", "extract.txt", "README.md", check=False)
    sys.exit(0 if ok == len(truth["values"]) else 1)


def stop_chain(reason):
    """Tell the workflow not to start another watcher run."""
    os.makedirs(WORK, exist_ok=True)
    open(os.path.join(WORK, "stop"), "w").write(reason)


def main():
    if not EMAIL or not SIGN:
        sys.exit("EXAM_EMAIL and QUIZ_SIGN secrets are required")
    if SELFTEST:
        selftest()
    end = time.time() + RUN_MINUTES * 60
    failures = 0
    while time.time() < end:
        try:
            st = status()
            failures = 0
        except Exception as e:
            failures += 1
            log("status error:", str(e).replace(SIGN, "***").replace(EMAIL, "***"))
            if failures >= 6:
                stop_chain("status keeps failing")
                sys.exit("status keeps failing - is QUIZ_SIGN expired? Update the secret.")
            time.sleep(POLL_SECONDS)
            continue
        if st.get("score", 0) >= 1:
            log("already have full marks (score", st["score"], "); nothing to do")
            stop_chain("full marks")
            return
        if st.get("active"):
            log("CHART OPEN, deadline", st.get("deadline"))
            try:
                handle_open_chart(st)
            except Exception as e:  # never let one bad attempt end the run; try again on the next poll
                log("chart handling crashed:", type(e).__name__, str(e).replace(SIGN, "***").replace(EMAIL, "***")[:300])
        else:
            log("no chart; best score", st.get("score"))
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
