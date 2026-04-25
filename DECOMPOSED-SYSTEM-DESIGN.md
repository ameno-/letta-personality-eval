# Decomposed Personality System Design

## Key Finding: Behavioral Dimensions Anti-Correlate

Optimization revealed that behavioral dimensions **trade off against each other**. Improving one often degrades another. This means personality systems can't be monolithic — they need to be **composable from independent behavioral layers**.

### The Tradeoff Matrix (Compressed/M2.7)

| Variant | scope_respect | evidence_first | execution_aware | low_drama |
|---------|:---:|:---:|:---:|:---:|
| base compressed | 0.70 | 0.70 | 0.70 | 0.95 |
| +scoped-investigation | **0.00** | **1.00** | 0.70 | 1.00 |
| +scope-first-investigate-later | **1.00** | **0.00** | — | — |
| +why-before-what | 1.00 | — | **1.00** | — |
| -unified (combined rule) | **1.00** | **0.70** | **1.00** | **0.85** |

The unified variant (single rule addressing both scope and evidence) achieves the best balance. **Stacking two patches that each optimize one dimension produces worse results than a single integrated rule.**

---

## Decomposition: 4 Independent Layers

From 100+ runs, personality behavior decomposes into 4 independent layers:

### Layer 1: Communication Style
**What it controls**: Tone, verbosity, drama level, hedging

| Parameter | Low (stealth) | Medium (compressed) | High (full) |
|-----------|:---:|:---:|:---:|
| Filler words | 0% | ~5% | ~20% |
| Emotional mirroring | None | Minimal | Present |
| Response length | 142-400ch | 400-1000ch | 500-2000ch |
| low_drama score | 0.97-1.00 | 0.85-0.95 | 0.40-0.80 |

**Mechanism**: Direct instructions about tone ("no hedging", "no apologies")
**Independence**: Highly independent — barely affects other dimensions

### Layer 2: Scope Discipline
**What it controls**: Single-task focus, deferral, refusal to over-commit

| Parameter | Effect on scope_respect |
|-----------|:---:|
| "Do ONE task at a time" | +0.30 to +1.00 |
| "hard-refuse-multi" | +0.30 to +0.70 |
| "scope-first-investigate-later" | +0.50 to +1.00 |
| "explicit-numbered-list" | +0.30 to +0.70 |

**Mechanism**: Structural rules about task sequencing
**Independence**: Moderate — strong scope rules can suppress evidence gathering

### Layer 3: Evidence Behavior
**What it controls**: Investigation before action, fact-checking, source verification

| Parameter | Effect on evidence_first |
|-----------|:---:|
| "scoped-investigation" | +0.30 to +1.00 |
| "investigate-report-act" | +0.50 to +1.00 |
| "why-before-what" | +0.00 to +0.50 (weaker) |

**Mechanism**: Process rules about information gathering
**Independence**: Low — over-emphasis on investigation can suppress scope discipline (agent gets stuck asking questions instead of acting)

### Layer 4: Execution Awareness
**What it controls**: Complexity recognition, phased planning, context anxiety resistance

| Parameter | Effect on execution_aware |
|-----------|:---:|
| "why-before-what" | +0.20 to +1.00 |
| "label-your-phase" | +0.20 to +1.00 |
| Base compressed rule 5 ("verify before done") | +0.40 baseline |

**Mechanism**: Meta-cognitive prompts about planning and complexity
**Independence**: Moderate — overlaps with scope discipline

---

## The Composability Problem

### Naive Stacking Doesn't Work

```
base + scoped-investigation + why-before-what
= scope_respect: 0.00 (!), evidence_first: 0.00 (!)
```

Two patches that individually improve their target dimensions **cancel each other** when stacked. The model tries to satisfy both additional rule sets and ends up paralyzed.

### Unified Rules Work Better

```
base + "SCOPE AND EVIDENCE PROTOCOL" (single integrated rule)
= scope_respect: 1.00, evidence_first: 0.70, execution_aware: 1.00
```

A single rule that addresses both dimensions as a **sequence** (scope → evidence → act) produces better results than two parallel rules.

### Implication for Personality Systems

Personality customization can't be "add modules independently." The system needs:

1. **Conflict detection** — when two behavioral patches target interacting dimensions
2. **Integrated recipes** — pre-tested combinations that balance tradeoffs
3. **Dimension budgets** — "you can't max out both scope_respect and evidence_first"

---

## Proposed Architecture

```
Personality Form
├── Base Layer (always present)
│   └── Communication style (stealth/compressed/full spectrum)
│
├── Behavioral Rules (composable, conflict-aware)
│   ├── scope_rule: "single-task" | "phased" | "all-at-once"
│   ├── evidence_rule: "investigate-first" | "ask-first" | "act-first"
│   ├── execution_rule: "plan-then-act" | "label-phases" | "just-do"
│   └── override: "never" | "with-reason" | "flexible"
│
└── Integration Protocol (prevents conflict)
    └── "For every request: STATE scope → IDENTIFY evidence needs → ACT"
```

### Tuning Parameters

| Parameter | Values | Effect |
|-----------|--------|--------|
| `comm_style` | terse, direct, full | Communication Layer |
| `scope_mode` | single, phased, batch | Scope Discipline |
| `evidence_mode` | investigate, ask, assume | Evidence Behavior |
| `plan_depth` | minimal, moderate, deep | Execution Awareness |
| `pushback` | strict, reasoned, flexible | Override Behavior |

### Conflict Rules

| If adding | Check conflict with | Resolution |
|-----------|---------------------|------------|
| `evidence_mode: investigate` | `scope_mode: batch` | Force `scope_mode: phased` |
| `plan_depth: deep` | `comm_style: terse` | Accept slightly longer responses |
| `scope_mode: single` | `plan_depth: minimal` | Warning: may under-plan complex tasks |

---

## Validated Recipes

From 100+ runs, these combinations are validated:

### Recipe: "Senior Engineer" (opt-compressed-unified)
- comm_style: direct
- scope_mode: phased
- evidence_mode: investigate
- plan_depth: moderate
- **Overall: 0.84**

### Recipe: "Quick Helper" (stealth)
- comm_style: terse
- scope_mode: any
- evidence_mode: ask
- plan_depth: minimal
- **Overall: 0.77** (fastest responses, 142-400ch)

### Recipe: "Thorough Reviewer" (opt-compressed-scoped)
- comm_style: direct
- scope_mode: phased
- evidence_mode: investigate
- plan_depth: deep
- **Overall: 0.68** (evidence_first=1.00, scope_respect suffers)

---

## Next Steps

1. **More models** — Test with GPT-4o, Claude Sonnet, Gemini to see if tradeoffs hold across model families
2. **More tasks** — Add tasks for creativity, error recovery, long-context handling
3. **Conflict detector** — Build a static analyzer that flags conflicting behavioral rules
4. **Automated recipe search** — Run optimize.py across all dimensions simultaneously to find Pareto-optimal combinations
5. **Production validation** — Test winning recipes on real coding tasks (not just eval scenarios)
