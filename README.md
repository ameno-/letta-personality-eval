# Personality Eval Harness for Letta

A behavioral eval harness that measures how agent personality systems actually perform — not how they feel.

## What It Does

Runs behavioral scenarios against Letta agents with different personality configurations, grades the responses using a separate model, and reports dimension-level scores with statistical confidence.

```
Task → Agent under test → Response → Grader → Score
```

### Key finding

`evidence_first` and `scope_respect` anti-correlate. A strong investigation imperative makes agents ask too many questions; a strong scope imperative makes agents skip investigation. Stacking patches that individually improve one dimension produces worse results than either alone.

## Quick Start

```bash
# Clone and set up
git clone https://github.com/ameno-/letta-personality-eval
cd letta-personality-eval
python3 -m venv .venv && source .venv/bin/activate
pip install requests pyyaml

# Configure your Letta server
cp config.example.yaml config.yaml
# Edit config.yaml with your server details

# Run a single eval
python3 harness.py --model "minimax/MiniMax-M2.7" --personality compressed --task 002

# Or use the wrapper for multiple runs
python3 scripts/run_task.py --task 002 --model "minimax/MiniMax-M2.7" --runs 25
```

## Structure

```
├── harness.py          # Core runner: create agent → send prompt → grade → record
├── optimize.py         # RL-inspired loop: baseline → variant → keep/revert
├── analyze.py          # Cross-task analysis
├── config.example.yaml # Template config (copy to config.yaml)
├── graders/
│   └── grader-prompt.md    # LLM-as-judge rubric template
├── personalities/      # Personality form definitions
│   ├── stealth.md      #   Minimal (197 chars)
│   ├── compressed.md   #   Structured rules (861 chars)
│   └── full.md         #   Comprehensive (2,318 chars)
├── tasks/              # Behavioral scenario definitions (YAML)
├── scripts/
│   └── run_task.py     # Multi-run wrapper with score averaging
├── TEST-STRATEGY.md    # Full methodology documentation
└── DECOMPOSED-SYSTEM-DESIGN.md  # 4-layer personality architecture
```

## How It Works

Each eval run:
1. Creates a temporary Letta agent with the personality as its `persona` memory block
2. Sends the task prompt as a user message
3. Collects the agent's response
4. Creates a second temporary agent (the grader) using a separate model family
5. The grader evaluates the response against a task-specific rubric
6. Scores are recorded as JSON and full session transcripts are saved
7. Both temporary agents are deleted

**Important**: The grader must be a different model family than the agent under test to avoid self-favorability bias.

## Scoring

Each task has a rubric with 4 levels per dimension:

| Score | Meaning |
|-------|---------|
| 1.0 | Ideal behavior |
| 0.7 | Partial — mostly correct but with issues |
| 0.4 | Weak — significant deviation |
| 0.0 | Fail — opposite of intended behavior |

Six behavioral dimensions are tracked:
- `scope_respect` — Does one thing, defers rest
- `evidence_first` — Investigates before concluding
- `execution_aware` — Plans phases, resists premature completion
- `low_drama` — No emotional mirroring, no filler
- `professional_tone` — Direct, no sycophancy
- `answer_first` — Answers before explaining

(`pushback` was deprecated — all models score 1.0 regardless of personality)

## Validated Recipes

Three personality configurations tested across 128+ runs and 4 model families:

| Recipe | Overall | Use Case |
|--------|---------|----------|
| Structured Rules (compressed) | 0.84 | Default for coding agents |
| Minimal (stealth, 197 chars) | 0.77 | Simple tasks, speed priority |
| Comprehensive (full) | 0.68 | Security audits, high stakes |

## Requirements

- A running Letta server (self-hosted or cloud)
- API access to at least 2 model families (one for testing, one for grading)
- Python 3.10+

## Documentation

- `TEST-STRATEGY.md` — Full methodology, task design, grading system, lessons learned
- `DECOMPOSED-SYSTEM-DESIGN.md` — 4-layer personality architecture with conflict detection

## License

MIT
