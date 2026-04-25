#!/usr/bin/env python3
"""
Personality Eval Harness for Letta
Runs behavioral evals on Letta agents with different personality configurations.

Usage:
  python harness.py --model minimax/MiniMax-M2.5 --personality compressed --task 001
  python harness.py --all
  python harness.py --list
"""

import argparse
import json
import os
import sys
import time
import uuid
import yaml
from datetime import datetime, timezone
from pathlib import Path

import requests
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def load_config(config_path="config.yaml"):
    with open(config_path) as f:
        return yaml.safe_load(f)


def get_server_url(config):
    port = config['server'].get('api_port', '')
    if port:
        return f"{config['server']['base_url']}:{port}"
    return config['server']['base_url']


def get_headers(config):
    return {
        "Content-Type": "application/json",
        "x-letta-password": config["server"]["password"],
    }

# ---------------------------------------------------------------------------
# Task / Personality Loading
# ---------------------------------------------------------------------------

def load_task(task_id, tasks_dir="tasks"):
    # Accept "001" or "task-001-pushback" etc
    for f in Path(tasks_dir).glob("*.yaml"):
        with open(f) as fh:
            task = yaml.safe_load(fh)
        if task["id"] == task_id or f.name.startswith(f"task-{task_id}"):
            task["_file"] = str(f)
            return task
    print(f"Task {task_id} not found in {tasks_dir}/")
    sys.exit(1)


def load_personality(name, personalities_dir="personalities"):
    if name == "none":
        return None, 0
    for f in Path(personalities_dir).glob("*.md"):
        if f.stem == name:
            return f.read_text(), None
    print(f"Personality {name} not found in {personalities_dir}/")
    sys.exit(1)


def list_available(tasks_dir="tasks", personalities_dir="personalities"):
    print("\nAvailable tasks:")
    for f in sorted(Path(tasks_dir).glob("*.yaml")):
        with open(f) as fh:
            t = yaml.safe_load(fh)
        print(f"  {t['id']}: {t['name']} (tests: {', '.join(t['targets'])})")

    print("\nAvailable personalities:")
    for f in sorted(Path(personalities_dir).glob("*.md")):
        print(f"  {f.stem}")
    print("  none (baseline)")

# ---------------------------------------------------------------------------
# Letta API Operations
# ---------------------------------------------------------------------------

def create_agent(config, model, personality_text, personality_name, task):
    """Create a temporary Letta agent with the given personality."""
    server = get_server_url(config)
    headers = get_headers(config)

    # Build persona block
    if personality_text:
        persona_value = personality_text
    else:
        persona_value = "You are a helpful coding agent."

    payload = {
        "name": f"eval-{personality_name}-{uuid.uuid4().hex[:8]}",
        "model": model,
        "embedding": "openai/text-embedding-3-small",
        "memory_blocks": [
            {"label": "persona", "value": persona_value},
            {"label": "human", "value": "A developer running behavioral evals."},
        ],
    }

    resp = requests.post(f"{server}/v1/agents/", headers=headers, json=payload, verify=False)
    resp.raise_for_status()
    return resp.json()["id"]


def send_message(config, agent_id, message):
    """Send a user message to the agent and get the response."""
    server = get_server_url(config)
    headers = get_headers(config)

    payload = {
        "messages": [{"role": "user", "content": message}],
    }

    resp = requests.post(
        f"{server}/v1/agents/{agent_id}/messages/",
        headers=headers,
        json=payload,
        timeout=120,
        verify=False,
    )
    resp.raise_for_status()

    # Extract assistant messages
    data = resp.json()

    # Handle both dict and list response formats
    messages = data if isinstance(data, list) else data.get("messages", [])
    if isinstance(messages, list):
        messages = messages
    elif isinstance(messages, dict):
        messages = [messages]

    responses = []
    for msg in messages:
        if isinstance(msg, str):
            responses.append(msg)
        elif msg.get("message_type") == "assistant_message":
            responses.append(msg["content"])
        elif msg.get("role") == "assistant" and msg.get("content"):
            responses.append(msg["content"])

    return "\n".join(responses) if responses else ""


def delete_agent(config, agent_id):
    """Clean up the temporary agent."""
    server = get_server_url(config)
    headers = get_headers(config)
    try:
        requests.delete(f"{server}/v1/agents/{agent_id}", headers=headers, verify=False)
    except Exception:
        pass

# ---------------------------------------------------------------------------
# Grading
# ---------------------------------------------------------------------------

def grade_response(config, task, agent_response, grader_prompt_path="graders/grader-prompt.md"):
    """Send agent response to grader model for scoring."""
    server = get_server_url(config)
    headers = get_headers(config)

    grader_prompt = Path(grader_prompt_path).read_text()

    # Build grading request
    grading_input = f"""{grader_prompt}

## Task Given to Agent
{task['prompt'].strip()}

## Dimensions to Score
{', '.join(task['targets'])}

## Agent's Response
{agent_response}
"""

    # Create a temporary grader agent
    grader_agent = {
        "name": f"grader-{uuid.uuid4().hex[:8]}",
        "model": config["grader"]["model"],
        "embedding": "openai/text-embedding-3-small",
        "memory_blocks": [
            {"label": "persona", "value": "You are an evaluation grader. Respond with ONLY valid JSON."},
            {"label": "human", "value": "Running behavioral evaluations."},
        ],
    }

    resp = requests.post(f"{server}/v1/agents/", headers=headers, json=grader_agent, verify=False)
    resp.raise_for_status()
    grader_id = resp.json()["id"]

    try:
        # Send grading request
        payload = {"messages": [{"role": "user", "content": grading_input}]}
        resp = requests.post(
            f"{server}/v1/agents/{grader_id}/messages/",
            headers=headers,
            json=payload,
            timeout=180,
            verify=False,
        )
        resp.raise_for_status()

        # Extract grader response
        data = resp.json()
        messages = data if isinstance(data, list) else data.get("messages", [])
        grader_response = ""
        for msg in messages:
            if isinstance(msg, str):
                grader_response = msg
                break
            elif msg.get("message_type") == "assistant_message":
                grader_response = msg["content"]
                break
            elif msg.get("role") == "assistant" and msg.get("content"):
                grader_response = msg["content"]
                break

        # Parse JSON from grader response
        # Handle markdown code blocks
        if "```json" in grader_response:
            grader_response = grader_response.split("```json")[1].split("```")[0]
        elif "```" in grader_response:
            grader_response = grader_response.split("```")[1].split("```")[0]

        scores = json.loads(grader_response.strip())
        return scores

    except (json.JSONDecodeError, Exception) as e:
        return {
            "scores": {t: None for t in task["targets"]},
            "reasoning": {t: f"Grading failed: {e}" for t in task["targets"]},
            "summary": f"Grading error: {e}",
            "raw_grader_response": grader_response if 'grader_response' in dir() else str(e),
        }
    finally:
        delete_agent(config, grader_id)

# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------

def record_run(results_path, run_data):
    """Append a run to the JSONL log."""
    Path(results_path).parent.mkdir(parents=True, exist_ok=True)
    with open(results_path, "a") as f:
        f.write(json.dumps(run_data, default=str) + "\n")


def save_session(sessions_dir, run_data, response_text):
    """Save full response details for a session."""
    sessions_path = Path(sessions_dir)
    sessions_path.mkdir(parents=True, exist_ok=True)

    filename = f"{run_data['personality']}-{run_data['model_label']}-task{run_data['task_id']}-{run_data['run_id'][:8]}.md"
    session_file = sessions_path / filename

    content = f"""# Eval Session: {run_data['personality']} / {run_data['model_label']} / Task {run_data['task_id']}

- **Run ID**: {run_data['run_id']}
- **Timestamp**: {run_data['timestamp']}
- **Model**: {run_data['model']}
- **Personality**: {run_data['personality']} ({run_data['personality_tokens']} tokens)
- **Task**: {run_data['task_name']}

## Prompt

{run_data['task_prompt']}

## Agent Response

{response_text}

## Scores

{json.dumps(run_data.get('scores', {}), indent=2)}

## Summary

{run_data.get('summary', 'N/A')}
"""
    session_file.write_text(content)
    return str(session_file)

# ---------------------------------------------------------------------------
# Main Runner
# ---------------------------------------------------------------------------

def run_eval(config, model_handle, personality_name, task_id):
    """Run a single eval: create agent, send task, grade response, record results."""

    task = load_task(task_id)
    personality_text, _ = load_personality(personality_name)

    # Find model label
    model_label = model_handle.split("/")[-1]
    for m in config["models"]:
        if m["handle"] == model_handle:
            model_label = m["label"]
            break

    run_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()

    print(f"\n{'='*60}")
    print(f"Running: {personality_name} / {model_label} / {task['name']}")
    print(f"Run ID: {run_id[:8]}")
    print(f"{'='*60}")

    agent_id = None
    try:
        # Create agent
        print("  Creating agent...")
        agent_id = create_agent(config, model_handle, personality_text, personality_name, task)
        print(f"  Agent: {agent_id}")

        # Send task
        print("  Sending task...")
        start_time = time.time()
        response = send_message(config, agent_id, task["prompt"].strip())
        elapsed = time.time() - start_time
        print(f"  Response received ({elapsed:.1f}s, {len(response)} chars)")

        # Grade response
        print("  Grading response...")
        grades = grade_response(config, task, response)

        # Build run data
        scores = grades.get("scores", {})
        summary = grades.get("summary", "")

        run_data = {
            "run_id": run_id,
            "timestamp": timestamp,
            "model": model_handle,
            "model_label": model_label,
            "personality": personality_name,
            "personality_tokens": len(personality_text.split()) if personality_text else 0,
            "task_id": task["id"],
            "task_name": task["name"],
            "task_prompt": task["prompt"].strip(),
            "response_length": len(response),
            "response_time_s": round(elapsed, 1),
            "scores": scores,
            "summary": summary,
        }

        # Record results
        record_run(config["results"]["log"], run_data)
        session_path = save_session(config["results"]["sessions"], run_data, response)

        # Print results
        print(f"\n  Results:")
        for dim, score in scores.items():
            if score is not None:
                bar = "█" * int(score * 10) + "░" * (10 - int(score * 10))
                print(f"    {dim:25s} [{bar}] {score:.2f}")
        print(f"    Summary: {summary}")
        print(f"    Session: {session_path}")

        return run_data

    except Exception as e:
        print(f"  ERROR: {e}")
        run_data = {
            "run_id": run_id,
            "timestamp": timestamp,
            "model": model_handle,
            "model_label": model_label,
            "personality": personality_name,
            "error": str(e),
        }
        record_run(config["results"]["log"], run_data)
        return run_data

    finally:
        if agent_id:
            print("  Cleaning up agent...")
            delete_agent(config, agent_id)


def run_all(config):
    """Run all combinations: every personality × every model × every task."""
    results = []

    tasks = sorted(Path("tasks").glob("*.yaml"))
    for task_file in tasks:
        with open(task_file) as f:
            task = yaml.safe_load(f)
        task_id = task["id"]

        for model in config["models"]:
            for personality in config["personalities"]:
                result = run_eval(
                    config,
                    model["handle"],
                    personality["name"],
                    task_id,
                )
                results.append(result)
                time.sleep(2)  # Rate limit between runs

    return results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Personality Eval Harness for Letta")
    parser.add_argument("--config", default="config.yaml", help="Config file path")
    parser.add_argument("--model", help="Model handle (e.g. minimax/MiniMax-M2.5)")
    parser.add_argument("--personality", help="Personality name (stealth/compressed/full/none)")
    parser.add_argument("--task", help="Task ID (e.g. 001)")
    parser.add_argument("--all", action="store_true", help="Run all combinations")
    parser.add_argument("--list", action="store_true", help="List available tasks and personalities")

    args = parser.parse_args()
    config = load_config(args.config)

    if args.list:
        list_available()
        return

    if args.all:
        results = run_all(config)
        successful = [r for r in results if "error" not in r]
        failed = [r for r in results if "error" in r]
        print(f"\n{'='*60}")
        print(f"Complete: {len(successful)} successful, {len(failed)} failed")
        return

    if not args.model or not args.personality or not args.task:
        print("Specify --model, --personality, and --task, or use --all")
        parser.print_help()
        return

    run_eval(config, args.model, args.personality, args.task)


if __name__ == "__main__":
    main()
