#!/usr/bin/env python3
"""
Analyze eval results from runs.jsonl
Produces comparison tables across personality forms and models.

Usage:
  python analyze.py                    # Full comparison
  python analyze.py --task 001         # Filter by task
  python analyze.py --model M2.5       # Filter by model label
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path


def load_runs(path="results/runs.jsonl"):
    runs = []
    if not Path(path).exists():
        print(f"No results found at {path}")
        sys.exit(1)
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                runs.append(json.loads(line))
    return [r for r in runs if "error" not in r]


def analyze(runs, filter_task=None, filter_model=None):
    # Apply filters
    if filter_task:
        runs = [r for r in runs if r.get("task_id") == filter_task]
    if filter_model:
        runs = [r for r in runs if r.get("model_label") == filter_model]

    if not runs:
        print("No matching runs found.")
        return

    # Group by task
    by_task = defaultdict(list)
    for r in runs:
        by_task[r["task_id"]].append(r)

    print(f"\n{'='*70}")
    print(f"EVAL RESULTS: {len(runs)} runs across {len(by_task)} tasks")
    print(f"{'='*70}")

    # Collect all dimensions
    all_dims = set()
    for r in runs:
        all_dims.update(r.get("scores", {}).keys())
    all_dims = sorted(all_dims)

    for task_id, task_runs in sorted(by_task.items()):
        task_name = task_runs[0].get("task_name", "Unknown")
        print(f"\n## Task {task_id}: {task_name}")
        print(f"{'Personality':<15} {'Model':<8} {'Response':>8}", end="")
        for dim in all_dims:
            print(f" {dim[:12]:>12}", end="")
        print(f"  {'Avg':>5}")
        print("-" * (40 + 13 * len(all_dims) + 7))

        for r in sorted(task_runs, key=lambda x: (x["personality"], x["model_label"])):
            scores = r.get("scores", {})
            # Filter out N/A and None values
            numeric_scores = {k: v for k, v in scores.items() if v is not None and not (isinstance(v, str))}
            avg = sum(numeric_scores.values()) / max(len(numeric_scores), 1) if numeric_scores else 0

            print(f"{r['personality']:<15} {r.get('model_label','?'):<8} {r.get('response_length',0):>7}ch", end="")
            for dim in all_dims:
                val = scores.get(dim)
                if val is not None and not isinstance(val, str):
                    color = "\033[92m" if val >= 0.7 else "\033[93m" if val >= 0.4 else "\033[91m"
                    print(f" {color}{val:>12.2f}\033[0m", end="")
                else:
                    print(f" {'N/A':>12}", end="")
            print(f"  {avg:>5.2f}")

    # Cross-task averages
    print(f"\n{'='*70}")
    print("CROSS-TASK AVERAGES")
    print(f"{'='*70}")

    by_combo = defaultdict(lambda: {"scores": defaultdict(list), "count": 0})
    for r in runs:
        key = f"{r['personality']} / {r.get('model_label', '?')}"
        for dim, val in r.get("scores", {}).items():
            if val is not None and not (isinstance(val, str)):
                by_combo[key]["scores"][dim].append(val)
        by_combo[key]["count"] += 1

    print(f"\n{'Combo':<25}", end="")
    for dim in all_dims:
        print(f" {dim[:12]:>12}", end="")
    print(f"  {'Overall':>8}")

    for combo, data in sorted(by_combo.items()):
        print(f"{combo:<25}", end="")
        all_avgs = []
        for dim in all_dims:
            vals = data["scores"].get(dim, [])
            if vals:
                avg = sum(vals) / len(vals)
                all_avgs.append(avg)
                color = "\033[92m" if avg >= 0.7 else "\033[93m" if avg >= 0.4 else "\033[91m"
                print(f" {color}{avg:>12.2f}\033[0m", end="")
            else:
                print(f" {'N/A':>12}", end="")
        overall = sum(all_avgs) / max(len(all_avgs), 1)
        print(f"  {overall:>8.2f}")


def main():
    parser = argparse.ArgumentParser(description="Analyze personality eval results")
    parser.add_argument("--task", help="Filter by task ID (e.g. 001)")
    parser.add_argument("--model", help="Filter by model label (e.g. M2.5)")
    parser.add_argument("--results", default="results/runs.jsonl", help="Results file")
    args = parser.parse_args()

    runs = load_runs(args.results)
    analyze(runs, filter_task=args.task, filter_model=args.model)


if __name__ == "__main__":
    main()
