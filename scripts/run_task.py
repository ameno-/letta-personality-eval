#!/usr/bin/env python3
"""
Quick-run wrapper for the personality eval harness.

Usage:
  python scripts/run_task.py --task multi_task_scope --model minimax/MiniMax-M2.7 --runs 25
  python scripts/run_task.py --task 002 --model zai/glm-4.7 --personality compressed --runs 5
"""

import argparse
import sys
import time
from pathlib import Path

# Add parent dir to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from harness import load_config, run_eval


def main():
    parser = argparse.ArgumentParser(description="Run personality eval tasks")
    parser.add_argument("--task", required=True, help="Task ID (e.g. 002, 007)")
    parser.add_argument("--model", required=True, help="Model handle (e.g. minimax/MiniMax-M2.7)")
    parser.add_argument("--personality", default="compressed", help="Personality form (default: compressed)")
    parser.add_argument("--runs", type=int, default=1, help="Number of runs (default: 1)")
    parser.add_argument("--delay", type=int, default=8, help="Delay between runs in seconds (default: 8)")
    parser.add_argument("--config", default="config.yaml", help="Config file path")

    args = parser.parse_args()
    config = load_config(args.config)

    results = []
    for i in range(args.runs):
        print(f"\n{'='*40} Run {i+1}/{args.runs} {'='*40}")
        result = run_eval(config, args.model, args.personality, args.task)
        results.append(result)
        if i < args.runs - 1:
            print(f"  Waiting {args.delay}s before next run...")
            time.sleep(args.delay)

    # Summary
    successful = [r for r in results if "error" not in r]
    failed = [r for r in results if "error" in r]

    print(f"\n{'='*60}")
    print(f"Complete: {len(successful)} successful, {len(failed)} failed")

    if successful:
        # Average scores across runs
        from collections import defaultdict
        dim_scores = defaultdict(list)
        for r in successful:
            for dim, score in r.get("scores", {}).items():
                if score is not None:
                    dim_scores[dim].append(score)

        print("\nAverage scores across runs:")
        for dim, scores in sorted(dim_scores.items()):
            avg = sum(scores) / len(scores)
            bar = "█" * int(avg * 20) + "░" * (20 - int(avg * 20))
            print(f"  {dim:25s} [{bar}] {avg:.2f} (n={len(scores)})")


if __name__ == "__main__":
    main()
