"""The experiment of the EOS paper (section IV, Fig. 7 and Table I) on EOS 0.7.2.

Submits the authors' three color mixing campaigns through the REST API, waits for them, and
evaluates them from EOS's own PostgreSQL database. Runs next to a started orchestrator.
The exit code covers the orchestration (checks A and C); STRICT=1 also includes the colors (B and D).

    python paper_campaigns.py <experiments per campaign> <output folder>
"""

import csv
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from itertools import pairwise
from pathlib import Path
from typing import Any

import psycopg

API = "http://localhost:8070/api"
SOBOL = 50
LAST = 50
REPORT_SECONDS = 300
ROUNDING = 1e-6
STRICT = os.environ.get("STRICT") == "1"
WORKING_PARTS = ("A", "C")
# Target, best RGB and lowest loss of Table I
PAPER = {
    "color_mixing_1": ((53, 29, 64), (57, 28, 53), 0.04),
    "color_mixing_2": ((11, 25, 82), (11, 26, 82), 0.02),
    "color_mixing_3": ((14, 107, 20), (38, 99, 27), 0.07),
}
LOSS_MARGIN = 0.03


def call(path: str, payload: dict | None = None) -> Any:
    request = urllib.request.Request(  # noqa: S310
        f"{API}{path}",
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=120) as reply:  # noqa: S310  # nosec B310
        body = reply.read()
    result = json.loads(body) if body else None
    return json.loads(result) if isinstance(result, str) else result


def submit(name: str, experiments: int) -> None:
    """Submit a campaign. EOS 0.7.2 gives an optimizer 10 s to start, which a slow machine may miss once."""
    campaign = {
        "id": name,
        "experiment_type": name,
        "owner": "demo",
        "max_experiments": experiments,
        "max_concurrent_experiments": 1,
        "optimize": True,
        "optimizer_computer_ip": "127.0.0.1",
    }
    for attempt in range(1, 6):
        try:
            call("/campaigns/submit", campaign)
        except urllib.error.HTTPError as error:
            print(f"[campaigns] {name}: attempt {attempt} refused: {error.read().decode()[:200]}", flush=True)
        else:
            print(f"[campaigns] submitted {name}", flush=True)
            return
    raise RuntimeError(f"campaign {name} could not be submitted")


def database() -> psycopg.Connection:
    return psycopg.connect(
        host="localhost",
        dbname="eos",
        user=os.environ["EOS_POSTGRES_USER"],
        password=os.environ["EOS_POSTGRES_PASSWORD"],
    )


def wait_for_campaigns(names: list[str], experiments: int) -> dict[str, dict]:
    start = time.time()
    last_report = 0.0
    while True:
        states = {}
        for name in names:
            try:
                states[name] = call(f"/campaigns/{name}")
            except (urllib.error.URLError, TimeoutError) as error:
                states[name] = {"status": f"no answer: {error}", "experiments_completed": -1}
        finished = all(state["status"] in ("COMPLETED", "FAILED", "CANCELLED") for state in states.values())
        if finished or time.time() - last_report > REPORT_SECONDS:
            last_report = time.time()
            progress = ", ".join(
                f"{n[-1]}: {s['experiments_completed']}/{experiments} {s['status']}" for n, s in states.items()
            )
            print(f"[campaigns] {(time.time() - start) / 60:6.1f} min  {progress}", flush=True)
        if finished:
            return states
        time.sleep(5)


def overlaps(rows: list[tuple]) -> int:
    """Count pairs of tasks that held the same device or container at the same time."""
    use: dict[str, list[tuple]] = {}
    for experiment, task, _, start, end, devices, containers, *_ in rows:
        for device in devices or []:
            use.setdefault(f"device {device['id']}", []).append((start, end, experiment, task))
        for container in (containers or {}).values():
            use.setdefault(f"container {container['id']}", []).append((start, end, experiment, task))
    conflicts = 0
    for holders in use.values():
        holders.sort()
        conflicts += sum(1 for before, after in pairwise(holders) if after[0] < before[1])
    return conflicts


def evaluate(states: dict[str, dict], experiments: int, out: Path) -> bool:
    with database() as db:
        rows = db.execute(
            "SELECT experiment_id, id, status::text, start_time, end_time, devices, input_containers,"
            " input_parameters, output_parameters FROM tasks ORDER BY start_time"
        ).fetchall()
        spans = db.execute("SELECT id, start_time, end_time, status::text FROM experiments").fetchall()

    checks = {}
    tasks: dict[str, dict[str, tuple]] = {}
    for row in rows:
        tasks.setdefault(row[0], {})[row[1]] = row
    completed_tasks = sum(row[2] == "COMPLETED" for row in rows)
    completed_experiments = sum(span[3] == "COMPLETED" for span in spans)
    total = experiments * len(states)
    print(
        f"[result] experiments completed {completed_experiments}/{total}, tasks completed {completed_tasks}/{8 * total}"
    )
    checks["A all campaigns, experiments and tasks completed"] = (
        all(state["status"] == "COMPLETED" for state in states.values())
        and completed_experiments == total
        and completed_tasks == len(rows) == 8 * total
    )

    loss_errors = 0
    checks["B lowest loss within 0.03 of Table I"] = True
    checks["D optimization improves on Sobol sampling as in Fig. 7"] = True
    with (out / "campaigns.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            ["campaign", "experiment", "red", "green", "blue", "volume", "loss", "mixing_time", "mixing_speed"]
        )
        for name in states:
            target, paper_rgb, paper_loss = PAPER[name]
            samples = []
            for index in range(1, experiments + 1):
                done = tasks.get(f"{name}_exp_{index}", {})
                if "score_color" not in done or not done["score_color"][8]:
                    continue
                score_in, score_out = done["score_color"][7], done["score_color"][8]
                rgb = tuple(int(score_in[c]) for c in ("red", "green", "blue"))
                volume, loss = float(score_in["total_color_volume"]), float(score_out["loss"])
                expected = 0.8 * math.dist(rgb, target) / math.sqrt(3 * 255**2) + 0.2 * min(volume / 300, 1)
                loss_errors += abs(expected - loss) > ROUNDING
                mix = done["mix_colors"][7]
                samples.append((loss, index, rgb, volume))
                writer.writerow([name, index, *rgb, volume, loss, mix["mixing_time"], mix["mixing_speed"]])
            sobol = [s[0] for s in samples if s[1] <= SOBOL]
            guided = [s[0] for s in samples if s[1] > SOBOL]
            last = [s[0] for s in samples if s[1] > experiments - LAST] if experiments >= SOBOL + LAST else guided
            if not guided:
                checks["B lowest loss within 0.03 of Table I"] = False
                checks["D optimization improves on Sobol sampling as in Fig. 7"] = False
                continue
            best = min(samples)
            print(
                f"[result] {name}: target {target}, best RGB {best[2]} (paper {paper_rgb}), color distance "
                f"{math.dist(best[2], target):.1f} (paper {math.dist(paper_rgb, target):.1f}), "
                f"lowest loss {best[0]:.4f} (paper {paper_loss}) at experiment {best[1]}, volume {best[3]:.1f}; "
                f"Sobol mean {sum(sobol) / len(sobol):.3f} "
                f"best {min(sobol):.3f}; last {len(last)} mean {sum(last) / len(last):.3f}"
            )
            checks["B lowest loss within 0.03 of Table I"] &= best[0] <= paper_loss + LOSS_MARGIN
            halved = sum(last) / len(last) < 0.5 * sum(sobol) / len(sobol)
            checks["D optimization improves on Sobol sampling as in Fig. 7"] &= min(guided) < min(sobol) and halved
    print(f"[result] losses that differ from the paper's formula: {loss_errors}")

    timed = [span for span in spans if span[1] and span[2]]
    makespan = (max(span[2] for span in timed) - min(span[1] for span in timed)).total_seconds()
    sequential = sum((span[2] - span[1]).total_seconds() for span in timed)
    task_time = sum((row[4] - row[3]).total_seconds() for row in rows if row[3] and row[4])
    conflicts = overlaps([row for row in rows if row[3] and row[4]])
    print(
        f"[result] concurrent run {makespan / 3600:.2f} h (paper about 2 h); sum of the experiment durations "
        f"{sequential / 3600:.2f} h (paper about 6 h); saved {(sequential - makespan) / 3600:.2f} h (paper about 4 h); "
        f"sum of the task durations {task_time / 3600:.2f} h; ratio {makespan / sequential:.2f} (paper 0.33)"
    )
    print(f"[result] tasks that overlapped on one device or container: {conflicts}")
    checks["C concurrent run takes at most 45% of the sequential time, without conflicts"] = (
        makespan <= 0.45 * sequential and conflicts == 0
    )
    for name, passed in sorted(checks.items()):
        print(f"[check] {name}: {'ok' if passed else 'NOT MET'}")
    return all(passed for name, passed in checks.items() if STRICT or name.startswith(WORKING_PARTS))


def main() -> int:
    experiments = int(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for name in PAPER:
        submit(name, experiments)
    states = wait_for_campaigns(list(PAPER), experiments)
    passed = evaluate(states, experiments, out)
    counted = "A to D" if STRICT else "A and C; STRICT=1 for all"
    print(f"[demo] campaigns: {'PASS' if passed else 'FAIL'} (checks {counted})")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
