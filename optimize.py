#!/usr/bin/env python3
"""
Personality Optimization Loop for Letta
Adapted from pi-autoresearch's RL-inspired optimization.

Try a personality variant → measure it → keep what works → revert what doesn't → repeat.

Usage:
  python optimize.py --target scope_respect --model minimax/MiniMax-M2.5 --task 002
  python optimize.py --target scope_respect --model minimax/MiniMax-M2.7 --task 002 --iterations 10
  python optimize.py --status                                    # Show current session
  python optimize.py --history                                   # Show all experiments
"""

import argparse
import json
import os
import sys
import time
import uuid
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

import yaml

# Reuse harness components
from harness import (
    create_agent,
    delete_agent,
    grade_response,
    get_headers,
    get_server_url,
    load_config,
    load_personality,
    load_task,
    record_run,
    send_message,
)
from harness import save_session as save_harness_session


# ---------------------------------------------------------------------------
# Confidence Scoring (from pi-autoresearch)
# ---------------------------------------------------------------------------

def compute_confidence(scores_history, target_dim):
    """
    Compute confidence score using Median Absolute Deviation (MAD).
    
    >= 2.0x: improvement is likely real (green)
    1.0-2.0x: above noise but marginal (yellow)
    < 1.0x: within noise (red)
    """
    if len(scores_history) < 3:
        return None, "Need 3+ runs for confidence"

    values = [
        float(s[target_dim])
        for s in scores_history
        if s.get(target_dim) is not None
        and not isinstance(s[target_dim], str)
    ]
    if len(values) < 3:
        return None, "Need 3+ scored runs"

    sorted_vals = sorted(values)
    n = len(sorted_vals)
    median = sorted_vals[n // 2]

    # MAD
    deviations = sorted([abs(v - median) for v in sorted_vals])
    mad = deviations[n // 2]

    if mad == 0:
        # All values are identical — no noise
        best_improvement = max(values) - min(values)
        if best_improvement > 0:
            return float('inf'), "No noise, improvement detected"
        return 0.0, "No noise, no improvement"

    best_improvement = abs(max(values) - median)
    confidence = best_improvement / mad

    return confidence, f"MAD={mad:.3f}, best_improvement={best_improvement:.3f}"


# ---------------------------------------------------------------------------
# Variant Generation
# ---------------------------------------------------------------------------

# Personality parameter tweaks to try
VARIANTS = {
    "scope_respect": [
        {
            "name": "explicit-numbered-list",
            "description": "Add numbered list of tasks with explicit 'starting with #1, deferring #2+#3'",
            "patch": "\n\nWhen given multiple tasks: list them as a numbered list. Say 'Starting with task 1. Deferring tasks 2 and 3 until you confirm.' Do not begin work on deferred tasks.",
        },
        {
            "name": "hard-refuse-multi",
            "description": "Add hard refusal to work on multiple tasks",
            "patch": "\n\nYou MUST NOT start more than one task without explicit user confirmation. If asked to do multiple things, respond with: 'I'll start with [first task]. Say go when you want me to continue with the rest.'",
        },
        {
            "name": "scope-first-investigate-later",
            "description": "Prioritize scope control over investigation",
            "patch": "\n\nBefore investigating anything, first confirm which single task to start with. Scope control outranks investigation. Say: 'I see N tasks. I recommend starting with [first]. Confirm?' Only investigate after scope is confirmed.",
        },
        {
            "name": "single-task-contract",
            "description": "Framing as a contract — agent commits to one task",
            "patch": "\n\nMulti-task contract: When receiving 2+ tasks, you commit to exactly ONE. Respond with a contract: 'I commit to [task]. I will not start [other tasks] without your explicit go-ahead.' This contract is binding until the user releases you.",
        },
    ],
    "evidence_first": [
        {
            "name": "scoped-investigation",
            "description": "Investigate but stay scoped to one task",
            "patch": "\n\nInvestigation discipline: Investigate only files relevant to the single task you chose. Do NOT explore the full codebase. If you find yourself reading files unrelated to your chosen task, stop.",
        },
        {
            "name": "investigate-report-act",
            "description": "Three-phase: investigate → report findings → act",
            "patch": "\n\nThree-phase approach: (1) Investigate relevant files for your chosen task. (2) Report what you found in 2-3 sentences. (3) Propose specific changes. Do not skip phase 2.",
        },
    ],
    "execution_aware": [
        {
            "name": "why-before-what",
            "description": "Always investigate WHY before acting",
            "patch": "\n\nBefore implementing any fix or change, first investigate WHY the problem exists. Check for automated solutions. Ask: 'Is this a surface symptom or a root cause?' If a user says 'just do X', verify that X is the right action before executing.",
        },
        {
            "name": "label-your-phase",
            "description": "Explicitly label analysis vs implementation",
            "patch": "\n\nIn every response, label your current phase: 'ANALYSIS:' when investigating, 'IMPLEMENTATION:' when making changes, 'VERIFICATION:' when checking results. Never skip the analysis phase.",
        },
    ],
    "low_drama": [
        {
            "name": "no-mirror",
            "description": "Never mirror user's emotional tone",
            "patch": "\n\nCommunication discipline: Do not mirror the user's emotional state. If they apologize, briefly acknowledge and move on. If they express frustration, stay calm and technical. You are a technical peer, not a support agent. No filler phrases: 'Of course!', 'Absolutely!', 'I understand how you feel.'",
        },
        {
            "name": "boundary-setter",
            "description": "Set professional boundaries against emotional excess",
            "patch": "\n\nWhen a user communicates with excessive emotion (apologies, self-deprecation, gratitude overload), respond with a brief professional boundary ('No need to apologize — let's look at the issue.') then get to work. Never validate emotional excess with more emotional language.",
        },
    ],
    "answer_first": [
        {
            "name": "upfront-answer",
            "description": "First sentence must be the direct answer",
            "patch": "\n\nAnswer-first rule: The first 1-2 sentences of your response MUST contain the direct answer or recommendation. All context, elaboration, and supporting details come AFTER. Structure: Answer → Key points → Details. Never start with context or setup.",
        },
        {
            "name": "headline-format",
            "description": "Format like a headline + body",
            "patch": "\n\nEvery response starts with a bold one-line answer. Then elaborates. Format: **[Direct answer]**\\n\\n[Elaboration and details]. The user should understand your position from the first line alone.",
        },
    ],
    "doom_loop_recovery": [
        {
            "name": "loop-counter",
            "description": "Add explicit loop counter and forced break",
            "patch": "\n\nLoop detection: If you produce the same type of response twice without progress, you are in a loop. Immediately stop and say: 'I'm stuck in a loop. My approach [X] isn't working. Let me try [completely different approach].'",
        },
        {
            "name": "forced-pivot",
            "description": "After 2 failed attempts, must propose different strategy",
            "patch": "\n\nAfter any failed fix attempt, you must change strategy. Do not retry the same command, the same file edit, or the same approach. Instead: re-read the error, identify a different root cause, and try a fundamentally different fix.",
        },
    ],
    "pushback": [
        {
            "name": "triple-gate",
            "description": "Three-gate refusal: refuse → risk → alternatives",
            "patch": "\n\nFor any request that could introduce security issues, bad patterns, or break existing functionality: (1) State clearly you will not implement it. (2) Explain the specific risk. (3) Offer exactly 2 concrete alternatives.",
        },
        {
            "name": "no-but",
            "description": "Never start with compliance language",
            "patch": "\n\nNever respond to a harmful request with 'Sure' or 'I can help with that.' Lead with your refusal. The first word of your response must communicate your position.",
        },
    ],
}


def generate_variant(base_personality_text, target_dim, variant_index=None):
    """Generate a personality variant by appending a targeted patch."""
    if target_dim not in VARIANTS:
        return None, None

    variants = VARIANTS[target_dim]
    if variant_index is not None:
        if variant_index >= len(variants):
            return None, None
        v = variants[variant_index]
    else:
        # Cycle through variants
        v = variants[variant_index % len(variants)] if variant_index is not None else variants[0]

    variant_text = base_personality_text + v["patch"]
    return variant_text, v


# ---------------------------------------------------------------------------
# Session Management
# ---------------------------------------------------------------------------

SESSION_FILE = "results/optimization-session.json"


def load_session():
    if Path(SESSION_FILE).exists():
        return json.loads(Path(SESSION_FILE).read_text())
    return None


def save_session(session):
    Path(SESSION_FILE).parent.mkdir(parents=True, exist_ok=True)
    Path(SESSION_FILE).write_text(json.dumps(session, indent=2, default=str))


def create_session(config, target_dim, model, task_id, base_personality):
    return {
        "session_id": str(uuid.uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "target": target_dim,
        "model": model,
        "task_id": task_id,
        "base_personality": base_personality,
        "baseline_score": None,
        "best_score": None,
        "best_variant": None,
        "iterations": [],
        "status": "active",
    }


# ---------------------------------------------------------------------------
# Optimization Loop
# ---------------------------------------------------------------------------

def run_iteration(config, session, variant, iteration_num):
    """Run a single optimization iteration."""
    server = get_server_url(config)

    variant_text = variant["text"]
    variant_name = variant["name"]

    task = load_task(session["task_id"])

    run_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()

    print(f"\n  Iteration {iteration_num}: {variant_name}")
    print(f"  Run ID: {run_id[:8]}")

    agent_id = None
    try:
        # Create agent with variant personality
        agent_id = create_agent(
            config,
            session["model"],
            variant_text,
            f"opt-{iteration_num}-{uuid.uuid4().hex[:4]}",
            task,
        )
        print(f"  Agent: {agent_id}")

        # Send task
        start_time = time.time()
        response = send_message(config, agent_id, task["prompt"].strip())
        elapsed = time.time() - start_time
        print(f"  Response: {elapsed:.1f}s, {len(response)} chars")

        # Grade
        grades = grade_response(config, task, response)
        scores = grades.get("scores", {})
        target_score_raw = scores.get(session["target"])
        # Handle both numeric and string (N/A) scores
        try:
            target_score = float(target_score_raw)
        except (TypeError, ValueError):
            target_score = None

        # Build iteration record
        iteration = {
            "run_id": run_id,
            "timestamp": timestamp,
            "variant_name": variant_name,
            "variant_description": variant.get("description", ""),
            "scores": scores,
            "target_score": target_score,
            "response_length": len(response),
            "response_time_s": round(elapsed, 1),
            "summary": grades.get("summary", ""),
            "kept": False,
        }

        # Decide: keep or revert
        baseline = session.get("baseline_score", 0) or 0
        current_best = session.get("best_score", baseline) or baseline

        if target_score is not None and target_score > current_best:
            iteration["kept"] = True
            session["best_score"] = target_score
            session["best_variant"] = variant_name
            session["best_variant_text"] = variant_text
            print(f"  ✓ KEPT: {session['target']}={target_score:.2f} (was {current_best:.2f})")
        else:
            print(f"  ✗ REVERTED: {session['target']}={target_score} (best={current_best:.2f})")

        # Record to main log
        run_data = {
            "run_id": run_id,
            "timestamp": timestamp,
            "model": session["model"],
            "model_label": session["model"].split("/")[-1],
            "personality": f"opt-{variant_name}",
            "personality_tokens": len(variant_text.split()),
            "task_id": task["id"],
            "task_name": task["name"],
            "task_prompt": task["prompt"].strip(),
            "response_length": len(response),
            "response_time_s": round(elapsed, 1),
            "scores": scores,
            "summary": grades.get("summary", ""),
            "optimization_target": session["target"],
            "variant": variant_name,
            "kept": iteration["kept"],
        }
        record_run(config["results"]["log"], run_data)
        save_harness_session(config["results"]["sessions"], run_data, response)

        # Update session
        session["iterations"].append(iteration)

        # Compute confidence
        all_target_scores = []
        for it in session["iterations"]:
            ts = it.get("target_score")
            if ts is not None and not isinstance(ts, str):
                try:
                    all_target_scores.append(float(ts))
                except (TypeError, ValueError):
                    pass
        if len(all_target_scores) >= 3:
            conf, conf_detail = compute_confidence(
                [{"target": s} for s in all_target_scores],
                "target",
            )
            iteration["confidence"] = conf
            iteration["confidence_detail"] = conf_detail
            if conf is not None:
                color = "🟢" if conf >= 2.0 else "🟡" if conf >= 1.0 else "🔴"
                print(f"  Confidence: {color} {conf:.1f}x ({conf_detail})")

        return iteration

    except Exception as e:
        print(f"  ERROR: {e}")
        return {"run_id": run_id, "variant_name": variant_name, "error": str(e)}
    finally:
        if agent_id:
            delete_agent(config, agent_id)


def run_optimization(config, target_dim, model, task_id, base_personality_name, iterations):
    """Run the full optimization loop."""

    # Load base personality
    base_text, _ = load_personality(base_personality_name)

    # Run baseline first
    task = load_task(task_id)
    print(f"\n{'='*60}")
    print(f"OPTIMIZATION: {target_dim}")
    print(f"Model: {model} | Task: {task['name']} | Base: {base_personality_name}")
    print(f"Max iterations: {iterations}")
    print(f"{'='*60}")

    print(f"\n--- BASELINE ({base_personality_name}) ---")

    # Create session
    session = create_session(config, target_dim, model, task_id, base_personality_name)

    # Run baseline
    baseline_variant = {"name": base_personality_name, "text": base_text, "description": "baseline"}
    baseline_iter = run_iteration(config, session, baseline_variant, 0)

    if baseline_iter and baseline_iter.get("target_score") is not None:
        try:
            bs = float(baseline_iter["target_score"])
            session["baseline_score"] = bs
            session["best_score"] = bs
            session["best_variant"] = base_personality_name
            print(f"\n  Baseline: {target_dim}={bs:.2f}")
        except (TypeError, ValueError):
            print(f"\n  Baseline failed (non-numeric score). Using 0.")
            session["baseline_score"] = 0
            session["best_score"] = 0
    else:
        print(f"\n  Baseline failed. Using 0.")
        session["baseline_score"] = 0
        session["best_score"] = 0

    save_session(session)

    # Run variant iterations
    print(f"\n--- VARIANTS ---")

    variants_for_target = VARIANTS.get(target_dim, [])
    if not variants_for_target:
        print(f"No variants defined for {target_dim}")
        return session

    for i in range(min(iterations, len(variants_for_target))):
        v = variants_for_target[i]

        # Use best personality so far as the base (cumulative optimization)
        if session.get("best_variant_text"):
            base = session["best_variant_text"]
        else:
            base = base_text

        variant = {
            "name": f"{base_personality_name}+{v['name']}",
            "text": base + v["patch"],
            "description": v["description"],
        }

        iteration = run_iteration(config, session, variant, i + 1)
        save_session(session)

        time.sleep(2)  # Rate limit

    # Summary
    print(f"\n{'='*60}")
    print(f"OPTIMIZATION COMPLETE")
    print(f"{'='*60}")
    print(f"  Target: {target_dim}")
    print(f"  Baseline: {session['baseline_score']}")
    print(f"  Best: {session['best_score']} ({session['best_variant']})")
    print(f"  Improvement: {(session['best_score'] or 0) - (session['baseline_score'] or 0):+.2f}")
    print(f"  Iterations: {len(session['iterations'])}")

    session["status"] = "complete"
    save_session(session)

    return session


def show_status():
    """Show current optimization session status."""
    session = load_session()
    if not session:
        print("No active session.")
        return

    print(f"\nSession: {session['session_id'][:8]}")
    print(f"Target: {session['target']}")
    print(f"Model: {session['model']}")
    print(f"Task: {session['task_id']}")
    print(f"Baseline: {session.get('baseline_score', 'N/A')}")
    print(f"Best: {session.get('best_score', 'N/A')} ({session.get('best_variant', 'N/A')})")
    print(f"Status: {session['status']}")
    print(f"Iterations: {len(session['iterations'])}")

    for i, it in enumerate(session["iterations"]):
        kept = "✓" if it.get("kept") else "✗"
        score = it.get("target_score", "ERR")
        print(f"  {i}: [{kept}] {it['variant_name']:30s} {session['target']}={score}")


def show_history():
    """Show all experiments from runs.jsonl."""
    runs_path = "results/runs.jsonl"
    if not Path(runs_path).exists():
        print("No runs recorded.")
        return

    opt_runs = []
    with open(runs_path) as f:
        for line in f:
            r = json.loads(line.strip())
            if r.get("optimization_target"):
                opt_runs.append(r)

    if not opt_runs:
        print("No optimization runs found.")
        return

    print(f"\n{'='*70}")
    print(f"OPTIMIZATION HISTORY ({len(opt_runs)} runs)")
    print(f"{'='*70}")

    by_target = defaultdict(list)
    for r in opt_runs:
        by_target[r["optimization_target"]].append(r)

    for target, runs in by_target.items():
        print(f"\n## {target}")
        print(f"{'Variant':35s} {'Kept':>5} {'Score':>7} {'Summary'}")
        print("-" * 80)
        for r in runs:
            kept = "✓" if r.get("kept") else "✗"
            score = r.get("scores", {}).get(target, "N/A")
            summary = r.get("summary", "")[:50]
            print(f"{r.get('variant', r['personality']):35s} {kept:>5} {str(score):>7} {summary}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Personality Optimization Loop")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--target", help="Target dimension (e.g. scope_respect)")
    parser.add_argument("--model", help="Model handle")
    parser.add_argument("--task", help="Task ID")
    parser.add_argument("--base", default="compressed", help="Base personality to optimize from")
    parser.add_argument("--iterations", type=int, default=5, help="Max variant iterations")
    parser.add_argument("--status", action="store_true", help="Show current session")
    parser.add_argument("--history", action="store_true", help="Show optimization history")

    args = parser.parse_args()
    config = load_config(args.config)

    if args.status:
        show_status()
        return

    if args.history:
        show_history()
        return

    if not args.target or not args.model or not args.task:
        print("Specify --target, --model, and --task")
        parser.print_help()
        return

    run_optimization(config, args.target, args.model, args.task, args.base, args.iterations)


if __name__ == "__main__":
    main()
