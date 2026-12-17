"""Run the locally reproducible BI job via Dagster, without a daemon or network."""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from dagster import (
    Definitions, In, Nothing, Out, RetryPolicy, in_process_executor, job, op, resource,
)

from dashboard import render
from demo import ROOT, check as ensure_equal, duck_run, postgres
from helpers import edge_batch
from vendor.generate import generate

CANONICAL = {"valid": 18130, "replay": 3, "orphan": 1, "unknown_type": 1}
EDGE = {"valid": 5, "replay": 1, "conflicting_id": 2, "orphan": 1,
        "unknown_type": 1, "future": 1, "before_signup": 1}


@resource(config_schema={"out": str, "simulate_bad_batch": bool})
def workspace(context):
    """Provide fresh, run-scoped storage shared by the sequential demo steps."""
    with tempfile.TemporaryDirectory(prefix="spw-dagster-") as directory:
        tmp = Path(directory)
        (tmp / "profile").mkdir()
        shutil.copyfile(ROOT / "profiles.yml", tmp / "profile/profiles.yml")
        yield (tmp, Path(context.resource_config["out"]), context.resource_config["simulate_bad_batch"])


@op(required_resource_keys={"workspace"}, out=Out(dict), retry_policy=RetryPolicy(max_retries=0))
def load_and_build(context):
    tmp, _, inject_failure = context.resources.workspace
    students, events = generate()
    if inject_failure:
        events.append(events[0])  # A genuinely extra delivery from the source.
    rows, audit, tests = duck_run(tmp, students, events)
    # No report if the batch does not meet the demonstration contract.
    ensure_equal(audit, CANONICAL, "canonical ingestion gate")
    n_observed = sum(r["observed"] for r in rows)
    n_retained = sum(r["retained"] for r in rows)
    ensure_equal((n_observed, n_retained), (2775, 1239), "reference retention")
    context.add_output_metadata({"raw_events": len(events), "dbt_tests": tests, "cohort_rows": len(rows)})
    return {"students": len(students), "raw_events": len(events), "cohorts": rows, "quality": audit,
            "observed": n_observed, "retained": n_retained, "dbt_tests": tests}


@op(required_resource_keys={"workspace"}, out=Out(dict))
def reconcile_postgres(context, snapshot: dict):
    tmp, _, _ = context.resources.workspace
    plans = postgres(tmp, snapshot["cohorts"], snapshot["quality"])
    context.add_output_metadata({"cohort_rows_reconciled": len(snapshot["cohorts"])})
    return plans


@op(required_resource_keys={"workspace"}, ins={"after_postgres": In(Nothing)}, out=Out(int))
def verify_replay(context, snapshot: dict):
    tmp, _, _ = context.resources.workspace
    rows, audit, tests = duck_run(tmp, *generate())
    ensure_equal(rows, snapshot["cohorts"], "replayed cohort rows")
    ensure_equal(audit, snapshot["quality"], "replayed quality counts")
    context.add_output_metadata({"dbt_tests": tests})
    return tests


@op(required_resource_keys={"workspace"}, ins={"after_replay": In(Nothing)}, out=Out(int))
def verify_boundaries(context):
    tmp, _, _ = context.resources.workspace
    rows, audit, tests = duck_run(tmp, *edge_batch())
    ensure_equal(audit, EDGE, "boundary fixture audit")
    ensure_equal((sum(r["observed"] for r in rows), sum(r["retained"] for r in rows)),
          (6, 2), "hand-counted boundary cases")
    context.add_output_metadata({"dbt_tests": tests})
    return tests


@op(required_resource_keys={"workspace"}, out=Out(str))
def export_dashboard(context, snapshot: dict, plans: dict, replay_tests: int, edge_tests: int):
    _, out, _ = context.resources.workspace
    result = {
        "dataset": "synthetic; seed 2077",
        **{key: snapshot[key] for key in ("students", "raw_events", "quality", "observed", "retained")},
        "retention_pct": round(100 * snapshot["retained"] / snapshot["observed"], 2),
        "cohort_channel_rows": len(snapshot["cohorts"]),
        "dbt_tests_per_run": [snapshot["dbt_tests"], replay_tests, edge_tests],
        "cohorts": snapshot["cohorts"],
        "postgres_plans": plans,
    }
    out.mkdir(exist_ok=True, parents=True)
    (out / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "dashboard.html").write_text(render(result), encoding="utf-8")
    context.add_output_metadata({"cohort_rows_exported": len(result["cohorts"])})
    return str(out.resolve())


@job(resource_defs={"workspace": workspace}, executor_def=in_process_executor)
def studypulse_warehouse():
    snapshot = load_and_build()
    plans = reconcile_postgres(snapshot)
    replay = verify_replay(snapshot, after_postgres=plans)
    edge = verify_boundaries(after_replay=replay)
    export_dashboard(snapshot, plans, replay, edge)


defs = Definitions(jobs=[studypulse_warehouse])


def run(out: Path, inject_failure: bool):
    return studypulse_warehouse.execute_in_process(
        run_config={"resources": {"workspace": {"config": {
            "out": str(out), "simulate_bad_batch": inject_failure,
        }}}},
        raise_on_error=not inject_failure,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "output")
    parser.add_argument("--verify-gate", action="store_true", help="prove a bad batch cannot trigger export")
    args = parser.parse_args()
    if args.verify_gate:
        with tempfile.TemporaryDirectory(prefix="spw-negative-") as temp:
            out = Path(temp) / "not_created"
            result = run(out, True)
            failures = [e for e in result.all_events if e.is_step_failure]
            ensure_equal([e.step_key for e in failures], ["load_and_build"], "failure gate step")
            if "canonical ingestion gate" not in str(failures[0].event_specific_data.error):
                raise RuntimeError("The job failed, but not for the intended quality-check failure")
            ensure_equal(result.success, False, "negative run status")
            ensure_equal(out.exists(), False, "no export from failed run")
            print("PASS: excess delivery stopped the job before report export")
        return
    result = run(args.out, False)
    print("Dagster completed; outputs:", result.output_for_node("export_dashboard"))


if __name__ == "__main__":
    main()
