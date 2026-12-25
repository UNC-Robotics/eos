"""A campaign on the current EOS version through its REST API.

    python current_campaign.py multiplication <runs>
    python current_campaign.py color <runs>

multiplication: the bundled example package, optimized with Beacon's Bayesian part (as shipped, p_ai = 0).
color: color_mixing_sim of eos-examples with three runs at a time. The package asks a paid language model
for 80% of the samples; here all samples come from the Bayesian part (p_ai = 0).

The exit code tells whether the campaign completed. Whether the random optimizer also met the loss limit of
the multiplication example is only printed; STRICT=1 includes it in the exit code.
"""

import json
import os
import sys
import time
import urllib.request
from typing import Any

import psycopg

MULTIPLICATION_LOSS_LIMIT = 10  # chosen before the first run; met in 4 of our first 6 runs
API = "http://localhost:8070/api"
TARGET = json.loads(os.environ.get("TARGET_RGB", "[53, 29, 64]"))


def call(path: str, payload: dict | None = None, method: str | None = None) -> Any:
    request = urllib.request.Request(  # noqa: S310
        f"{API}{path}",
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method=method,
    )
    with urllib.request.urlopen(request, timeout=120) as reply:  # noqa: S310  # nosec B310
        return json.loads(reply.read())


def main() -> int:
    kind, runs = sys.argv[1], int(sys.argv[2])
    campaign = {"name": kind, "owner": "demo", "max_protocol_runs": runs, "optimize": True, "optimizer_ip": "127.0.0.1"}
    if kind == "multiplication":
        campaign |= {"protocol": "optimize_multiplication", "max_concurrent_protocol_runs": 1}
        loss_task, tasks_per_run = "score_multiplication", 3
    else:
        campaign |= {
            "protocol": "color_mixing_sim",
            "max_concurrent_protocol_runs": 3,
            "global_parameters": {"score_color": {"target_color": TARGET}},
            "meta": {"optimizer_overrides": {"p_bayesian": 1.0, "p_ai": 0.0}},
        }
        loss_task, tasks_per_run = "score_color", 7
    call("/campaigns/", campaign)
    start = time.time()
    while (state := call(f"/campaigns/{kind}"))["status"] not in ("COMPLETED", "FAILED", "CANCELLED"):
        time.sleep(2)
    with psycopg.connect(
        host="localhost",
        dbname=os.environ.get("EOS_POSTGRES_DB", "eos"),
        user=os.environ["EOS_POSTGRES_USER"],
        password=os.environ["EOS_POSTGRES_PASSWORD"],
    ) as db:
        rows = db.execute(
            "SELECT protocol_run_name, name, status::text, start_time, end_time, input_parameters, output_parameters"
            " FROM tasks WHERE protocol_run_name LIKE %s ORDER BY start_time",
            (f"{kind}%",),
        ).fetchall()
    losses = [row[6]["loss"] for row in rows if row[1] == loss_task and row[2] == "COMPLETED"]
    completed = sum(row[2] == "COMPLETED" for row in rows)
    busy = sum((row[4] - row[3]).total_seconds() for row in rows if row[3] and row[4])
    span = (max(row[4] for row in rows if row[4]) - min(row[3] for row in rows if row[3])).total_seconds()
    print(
        f"[{kind}] {state['status']}, {len(losses)}/{runs} runs, {completed}/{runs * tasks_per_run} tasks, "
        f"{time.time() - start:.0f} s, average tasks in parallel {busy / span:.2f}"
    )
    best = min(range(len(losses)), key=losses.__getitem__)
    print(
        f"[{kind}] first loss {losses[0]:.4g}, best loss {losses[best]:.4g} at run {best + 1}; losses "
        + " ".join(f"{loss:.3g}" for loss in losses)
    )
    if kind == "color":
        scores = [row[5] for row in rows if row[1] == loss_task and row[2] == "COMPLETED"]
        print(f"[color] target {TARGET}, best RGB {[scores[best][name] for name in ('red', 'green', 'blue')]}")
    passed = state["status"] == "COMPLETED" and completed == runs * tasks_per_run
    print(f"[check] {kind} campaign completes: {'ok' if passed else 'NOT MET'}")
    if kind == "multiplication":
        met = losses[best] <= MULTIPLICATION_LOSS_LIMIT
        print(
            f"[check] best loss at most {MULTIPLICATION_LOSS_LIMIT} (random; in the exit code only with STRICT=1): "
            f"{'ok' if met else 'NOT MET'}"
        )
        passed = passed and (met or os.environ.get("STRICT") != "1")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
