"""
The daily tender run: collect, read, extract, rebuild silver and the graph, then ask the LLM about tenders near a major project.

Each step is one of the existing commands, run in order as its own process. A step that fails does not stop the others, except that
the graph is only loaded from a silver layer that was just rebuilt. Portal steps are tried again after a pause: the portal is often
slow or closed (it opens 07:30-midnight), and a list that shifts while it is read comes back incomplete.

Every step is recorded in pipeline_runs with the end of its output, shown on the monitor page, and written to logs/. A run with a failed
step ends with exit code 1 and, on Windows, a notification.

Usage:
    cd Pipelines
    uv run python -m tenders.daily               # the whole chain
    uv run python -m tenders.daily --no-collect  # skip the portal: only process what is stored
Scheduled on Windows by scripts/schedule_daily.ps1.
"""

import argparse
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from db import pg

ROOT = Path(__file__).parents[1]
LOGS = ROOT / "logs"
COMPOSE = ROOT.parent / "services" / "docker-compose.yml"
KEEP_LOGS = 30
RETRY_MINUTES = (20, 60)        # pauses before a portal step is tried again
LOCK = 7_216_004                # any fixed number: one daily run at a time
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _results_listed(conn, since) -> str | None:
    row = conn.execute("""SELECT on_display, finished_at FROM tender_collect_runs WHERE started_at >= %s
                          ORDER BY id DESC LIMIT 1""", (since,)).fetchone()
    if not row:
        return "the results were not listed"
    if not row[0]:
        return "the portal showed no results at all"
    return None if row[1] else "stopped before every new result was fetched"


def _open_listed(conn, since) -> str | None:
    seen = conn.execute("SELECT count(*) FROM tender_open_seen WHERE last_seen >= %s", (since,)).fetchone()[0]
    return None if seen else "no complete list of open notices"


# name, module and arguments, uses the portal, time limit in hours, check made after it
STEPS = [
    ("open notices", ["tenders.upcoming"], True, 3, _open_listed),
    ("results", ["tenders.pipeline", "--limit", "0"], True, 6, _results_listed),
    ("plans", ["tenders.upcoming", "--plans"], True, 6, None),
    ("read results", ["tenders.ocr"], False, 6, None),
    ("extract results", ["tenders.extract"], False, 8, None),
    ("read plans", ["tenders.plan_tables"], False, 8, None),
    ("plan lines", ["tenders.plan_items"], False, 1, None),
    ("silver", ["silver.build"], False, 1, None),
    ("graph", ["silver.graph"], False, 1, None),
    # Last: it reads silver, only feeds the review list, and leaves most of the 1,000 free requests a day to the extraction.
    ("judge projects", ["tenders.project_judge", "--max-calls", "300"], False, 3, None),
]


def _start_databases(minutes: int = 10) -> None:
    """Docker may still be starting after a reboot, and the containers do not start by themselves."""
    deadline = time.monotonic() + minutes * 60
    while True:
        try:
            with pg.connect() as conn:
                pg.ensure_schema(conn)
            from db.db import get_graph
            get_graph().query("RETURN 1")
            return
        except Exception as e:
            if time.monotonic() > deadline:
                raise SystemExit(f"[STOP] the databases did not answer within {minutes} minutes: {str(e).splitlines()[0]}")
            if COMPOSE.exists():
                subprocess.run(["docker", "compose", "-f", str(COMPOSE), "up", "-d", "postgres", "falkordb"],
                               capture_output=True, creationflags=NO_WINDOW, check=False)
            time.sleep(15)


def _run(args: list[str], hours: float) -> tuple[int | None, str]:
    """Exit code (None = over its time limit) and output of one command."""
    python = Path(sys.executable).with_name("python.exe" if os.name == "nt" else "python")
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "TQDM_DISABLE": "1"}
    try:
        p = subprocess.run([str(python), "-m", *args], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           stdin=subprocess.DEVNULL, timeout=hours * 3600, creationflags=NO_WINDOW)
        return p.returncode, p.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
    except subprocess.TimeoutExpired as e:
        return None, (e.stdout or b"").decode("utf-8", "replace")


def _problem(code: int | None, output: str, check, since) -> str | None:
    if code is None:
        return "stopped: over its time limit"
    if stop := re.search(r"^.*\[STOP\] *(.*)$", output, re.M):
        return stop[1][:300]
    if code:
        lines = output.strip().splitlines()
        return (lines[-1] if lines else f"exit code {code}")[:300]
    if check:
        with pg.connect() as conn:
            return check(conn, since)
    return None


def _record(run_at, step: str, started, attempts: int, status: str, problem: str | None, output: str) -> None:
    with pg.connect() as conn:
        conn.execute("""INSERT INTO pipeline_runs (run_at, step, started_at, finished_at, attempts, status, problem, output)
                        VALUES (%s, %s, %s, now(), %s, %s, %s, %s)""",
                     (run_at, step, started, attempts, status, problem, output[-4000:].replace("\x00", "")))


def _notify(text: str) -> None:
    """Windows notification; anything that goes wrong here must not hide the run's own result."""
    if os.name != "nt":
        return
    script = ("$t=[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime];"
              "$x=$t::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
              "$n=$x.GetElementsByTagName('text');"
              "$n.Item(0).AppendChild($x.CreateTextNode('Daily tender run: problem'))|Out-Null;"
              "$n.Item(1).AppendChild($x.CreateTextNode($env:KG_NOTE))|Out-Null;"
              "$t::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe')"
              ".Show([Windows.UI.Notifications.ToastNotification]::new($x))")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], env={**os.environ, "KG_NOTE": text[:200]},
                       capture_output=True, timeout=60, creationflags=NO_WINDOW, check=False)
    except Exception as e:
        print(f"[WARN] notification not shown: {e}")


def main(collect: bool) -> int:
    _start_databases()
    lock = pg.connect()
    if not lock.execute("SELECT pg_try_advisory_lock(%s)", (LOCK,)).fetchone()[0]:
        raise SystemExit("[STOP] a daily run is already going")
    run_at = datetime.now().astimezone()
    failed: dict[str, str] = {}
    for name, args, portal, hours, check in STEPS:
        if portal and not collect:
            continue
        started = datetime.now().astimezone()
        if name == "graph" and "silver" in failed:
            _record(run_at, name, started, 0, "skipped", "silver was not rebuilt", "")
            continue
        # Once one portal step has used up its retries the portal is down: ask the others only once.
        pauses = RETRY_MINUTES if portal and not any(n in failed for n, _, p, _, _ in STEPS if p) else ()
        for attempt in range(1, len(pauses) + 2):
            print(f"{datetime.now():%H:%M} {name}" + (f", attempt {attempt}" if attempt > 1 else ""), flush=True)
            since = datetime.now().astimezone()
            code, output = _run(args, hours)
            print(output, flush=True)
            problem = _problem(code, output, check, since)
            if not problem or attempt > len(pauses):
                break
            print(f"  {problem}; again in {pauses[attempt - 1]} minutes", flush=True)
            time.sleep(pauses[attempt - 1] * 60)
        _record(run_at, name, started, attempt, "failed" if problem else "ok", problem, output)
        if problem:
            failed[name] = problem
    lock.close()
    print(f"{datetime.now():%H:%M} finished: " + ("; ".join(f"{k}: {v}" for k, v in failed.items()) or "all steps ok"))
    if failed:
        _notify("; ".join(f"{k}: {v}" for k, v in failed.items()))
    return 1 if failed else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-collect", action="store_true", help="skip the portal: only process what is stored")
    opts = ap.parse_args()
    LOGS.mkdir(exist_ok=True)
    if sys.stdout is None:      # pythonw, as scheduled: no console
        sys.stdout = sys.stderr = (LOGS / f"daily-{datetime.now():%Y-%m-%d-%H%M}.log").open("w", encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
    for old in sorted(LOGS.glob("daily-*.log"))[:-KEEP_LOGS]:
        old.unlink()
    try:
        code = main(not opts.no_collect)
    except SystemExit as e:
        print(e)
        _notify(str(e))
        code = 1
    except Exception:
        import traceback
        traceback.print_exc()
        _notify("the run stopped with an error; see Pipelines/logs")
        code = 1
    sys.stdout.flush()
    sys.exit(code)
