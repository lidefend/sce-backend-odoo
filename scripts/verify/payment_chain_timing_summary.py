#!/usr/bin/env python3
"""Validate the exact fixture timing evidence and summarize without adding nested spans."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import statistics

REQUESTS = ("contract", "defaults", "onchange")
STAGE_KEYS = ("calls", "total_ms", "self_ms", "sql", "sql_self")


def number(value):
    return type(value) in (int, float) and value >= 0 and math.isfinite(value)


def median(values):
    return round(statistics.median(values), 3) if values else None


def kind_of(row):
    intent = row.get("intent")
    if intent == "ui.contract.v2":
        return "contract"
    if intent == "api.data" and row.get("op") == "default_get":
        return "defaults"
    if intent == "api.onchange":
        return "onchange"
    return None


def summarize(evidence):
    issues = []
    requests = {name: [] for name in REQUESTS}
    browser = defaultdict(list)
    trace_ids = set()
    samples = evidence.get("samples", [])
    if len(samples) < 5:
        issues.append(f"expected at least five measured samples; got {len(samples)}")

    for index, sample in enumerate(samples, start=1):
        rows = sample.get("requests", [])
        labeled = defaultdict(list)
        for row in rows:
            label = kind_of(row)
            if label:
                labeled[label].append(row)
        if [kind_of(row) for row in rows if kind_of(row)] != list(REQUESTS):
            issues.append(f"sample {index}: expected contract, defaults, onchange in order")
        if all(len(labeled[label]) == 1 for label in REQUESTS):
            driver = sample.get("driver") or {}
            marks = sample.get("browser") or {}
            contract, defaults, onchange = [labeled[label][0] for label in REQUESTS]
            points = [
                ("sample_start", driver.get("sample_start_ms")),
                ("click_call", driver.get("click_call_ms")),
                ("click", marks.get("click_ms")),
                ("contract_request", contract.get("network_started_at_ms")),
                ("contract_response", contract.get("network_finished_at_ms")),
                ("defaults_request", defaults.get("network_started_at_ms")),
                ("defaults_response", defaults.get("network_finished_at_ms")),
                ("onchange_request", onchange.get("network_started_at_ms")),
                ("onchange_response", onchange.get("network_finished_at_ms")),
                ("vue_next_tick", marks.get("vue_ready_next_tick_ms")),
                ("amount_confirmed", driver.get("amount_confirmed_ms")),
                ("sample_end", driver.get("sample_end_ms")),
            ]
            for (before, start), (after, end) in zip(points, points[1:]):
                if number(start) and number(end):
                    browser[f"{before}_to_{after}"].append(end - start)
                else:
                    issues.append(f"sample {index}: missing browser boundary {before} or {after}")
            for key, value in {**marks, **driver}.items():
                if number(value) and number(driver.get("sample_start_ms")):
                    browser[f"milestone_{key}_from_sample_start"].append(value - driver["sample_start_ms"])
        for label in REQUESTS:
            if len(labeled[label]) != 1:
                continue
            row = labeled[label][0]
            trace_id = row.get("trace_id")
            if not isinstance(trace_id, str) or not trace_id or trace_id in trace_ids:
                issues.append(f"sample {index} {label}: missing or nonunique trace ID")
            else:
                trace_ids.add(trace_id)
            trace = row.get("server") or {}
            if not number(trace.get("total_ms")) or not number(trace.get("sql")):
                issues.append(f"sample {index} {label}: server duration or SQL count unavailable")
            if not trace.get("stages"):
                issues.append(f"sample {index} {label}: no server stages")
            started, finished = row.get("network_started_at_ms"), row.get("network_finished_at_ms")
            if number(started) and number(finished) and finished >= started:
                row = {**row, "duration_ms": finished - started}
            else:
                issues.append(f"sample {index} {label}: missing browser-observed request duration")
            if row.get("status") not in ((200, 304) if label == "contract" else (200,)):
                issues.append(f"sample {index} {label}: unexpected HTTP status")
            for key, stage in trace.get("stages", {}).items():
                if any(not number(stage.get(metric)) for metric in STAGE_KEYS):
                    issues.append(f"sample {index} {label}: incomplete stage {key}")
                elif stage["self_ms"] > stage["total_ms"] or stage["sql_self"] > stage["sql"]:
                    issues.append(f"sample {index} {label}: own work exceeds inclusive work in {key}")
            requests[label].append(row)

    stages_by_request = {}
    for label, rows in requests.items():
        stages = defaultdict(list)
        transport = defaultdict(list)
        default_get_calls = []
        for row in rows:
            trace = row.get("server") or {}
            for name, measurements in trace.get("stages", {}).items():
                stages[name].append(measurements)
            for phase in trace.get("transport", {}).get("phases", []):
                transport[phase["name"]].append(phase)
            calls = trace.get("default_get") or []
            default_get_calls.append(calls)
        stages_by_request[label] = {
            "samples": len(rows),
            "statuses": [row.get("status") for row in rows],
            "browser_request_median_ms": median([
                row["duration_ms"] for row in rows if number(row.get("duration_ms"))
            ]),
            "server_dispatch_median_ms": median([
                row["server"]["total_ms"] for row in rows
                if number((row.get("server") or {}).get("total_ms"))
            ]),
            "server_dispatch_sql_median": median([
                row["server"]["sql"] for row in rows
                if number((row.get("server") or {}).get("sql"))
            ]),
            "stages": {
                name: {
                    "present_samples": len(values),
                    **{
                        f"{metric}_median": median([
                            value[metric] for value in values if number(value.get(metric))
                        ])
                        for metric in STAGE_KEYS
                    },
                }
                for name, values in stages.items()
            },
            "nonoverlapping_controller_phases": {
                name: {
                    "present_samples": len(values),
                    "ms_median": median([value["ms"] for value in values if number(value.get("ms"))]),
                    "sql_median": median([value["sql"] for value in values if number(value.get("sql"))]),
                }
                for name, values in transport.items()
            },
            "native_defaults": {
                "observed_calls_per_sample": [len(calls) for calls in default_get_calls],
                "calls_per_sample": default_get_calls,
            },
        }

    return {
        "result": "PASS" if not issues else "INCOMPLETE",
        "product_sha": evidence.get("git_sha"),
        "samples": len(samples),
        "trace_count": len(trace_ids),
        "issues": issues,
        "interpretation": (
            "Stage totals and medians overlap nested spans. Self time and own SQL exclude the immediate "
            "instrumented child spans. Uninstrumented work stays in its recorded parent's self time. "
            "Browser milestones share the epoch clock and are not subtracted from server clocks. Negative gaps indicate overlapped observations. "
            "Profiler overhead makes this a diagnostic measurement."
        ),
        "browser": {name: {"samples": len(values), "median_ms": median(values)}
                    for name, values in browser.items()},
        "requests": stages_by_request,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = summarize(json.loads(args.evidence.read_text()))
    args.output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(f"payment chain diagnostics {summary['result']}: {summary['samples']} samples, {summary['trace_count']} unique traces")
    return 0 if summary["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
