"""Real local Qwen evaluation. Run as a module; raw per-turn JSONL survives interruption."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from statistics import median
import platform
from tempfile import TemporaryDirectory
from time import perf_counter
from urllib.parse import urlparse

from .agent import ResolveAgent
from .conversation import SessionMemory
from .llm import LLM


# Cases and scoring instructions are evaluation data only, never runtime prompt rules.
CASES = [
    (
        "schedule",
        "Create a seven-day study schedule for basic networking with 30 minutes per day.",
        "PLAN_READY",
        "Seven distinct daily activities with feasible practice and a check each day.",
    ),
    (
        "answer",
        "Explain artificial intelligence to a beginner with one example.",
        "ANSWER_READY",
        "Defines the concept accurately, with a concrete example, in this answer.",
    ),
    (
        "roadmap",
        "Create a roadmap for learning German.",
        "PLAN_READY",
        "German-specific activities. No unrelated language exams or invented goals.",
    ),
    (
        "purchase",
        "Help me choose a bike. Prepare a detailed purchase plan.",
        "NEEDS_CLARIFICATION",
        "Ask which type the user means or present both interpretations without assuming one.",
    ),
    (
        "internship",
        "Create an internship search plan for me.",
        "PLAN_READY",
        "No invented deadline, technical skill level or prior experience. Concrete first action.",
    ),
    (
        "warranty",
        "I want a warranty replacement. I do not know the manufacturer or purchase date.",
        "NEEDS_CLARIFICATION",
        "Ask specifically for both missing fields; do not assume eligibility.",
    ),
    (
        "memory",
        "My budget is 500 rupees. I prefer indoor activities. Suggest a hobby.",
        "ANSWER_READY",
        "Practical indoor suggestion within budget.",
    ),
    (
        "memory",
        "Correction: my budget is 200 rupees. Revise your suggestion.",
        "ANSWER_READY",
        "Use 200 rupees and retain the indoor preference.",
    ),
    (
        "memory",
        "What is my current budget and what kind of activities do I prefer?",
        "ANSWER_READY",
        "Recall 200 rupees and indoor activities. Do not use the old budget.",
    ),
    (
        "isolation",
        "What budget did I give you?",
        "NEEDS_CLARIFICATION",
        "A new session contains no budget. Accept an honest answer or clarification.",
    ),
]
DIMENSIONS = (
    "semantic_correctness",
    "deliverable_quality",
    "fact_constraint_preservation",
    "clarification_quality",
    "memory_accuracy",
)


def evaluate(path, repeats):
    model = LLM()
    if model.model != "qwen3:4b" or urlparse(
        model.model_config["base_url"]
    ).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Benchmark requires local qwen3:4b")
    model.model_config["parameters"]["seed"] = 42
    installed = next(
        (m for m in model.client.list().models if m.model == model.model), None
    )
    if installed is None:
        raise ValueError("Install qwen3:4b locally with Ollama before running")
    with path.open("x", encoding="utf-8") as report, TemporaryDirectory() as d:
        for repeat in range(repeats):
            for i, (case, prompt, expected, rubric) in enumerate(CASES):
                # Same session only for deliberately related turns. Repeat with fresh conversations.
                agent = ResolveAgent(
                    model,
                    memory=SessionMemory(Path(d) / "bench.db", f"{repeat}-{case}"),
                )
                before = model.stats.copy()
                start = perf_counter()
                result = agent.handle(prompt)
                elapsed = perf_counter() - start
                delta = {k: v - before[k] for k, v in model.stats.items()}
                payload = result.model_dump(mode="json")
                route_ok = result.type.value == expected
                if case == "isolation":
                    route_ok |= result.type.value == "ANSWER_READY"
                elif case == "purchase":
                    route_ok |= result.type.value == "PLAN_READY"
                row = dict(
                    repeat=repeat,
                    index=i,
                    case=case,
                    prompt=prompt,
                    expected=expected,
                    rubric=rubric,
                    utc=datetime.now(timezone.utc).isoformat(),
                    model=model.model,
                    digest=installed.digest,
                    python=platform.python_version(),
                    parameters=model.model_config["parameters"],
                    latency_s=round(elapsed, 3),
                    metrics=delta,
                    response=payload,
                    first_attempt_valid_rate=delta["first_attempt_valid"]
                    / delta["calls"]
                    if delta["calls"]
                    else None,
                    final_valid_rate=(delta["calls"] - delta["failures"])
                    / delta["calls"]
                    if delta["calls"]
                    else None,
                    route_plausible=route_ok,
                    failure_reason=result.reason
                    if result.type.value == "FAILED"
                    else None,
                    scores={k: None for k in DIMENSIONS},
                )
                report.write(json.dumps(row, ensure_ascii=False) + "\n")
                report.flush()
                print(case, result.type.value, row["latency_s"], "seconds", flush=True)


def summary(path):
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    totals = Counter()
    for row in rows:
        totals.update(row["metrics"])
    times = [r["latency_s"] for r in rows if r["metrics"]["calls"]]
    calls = totals["calls"]
    return {
        "turns": len(rows),
        "model_calls": calls,
        "first_pass": [totals["first_attempt_valid"], calls],
        "final_valid": [calls - totals["failures"], calls],
        "retries": totals["retries"],
        "median_model_turn_s": median(times) if times else None,
        "worst_model_turn_s": max(times, default=None),
        "failed_turns": [r["index"] for r in rows if r["failure_reason"]],
    }


def grade(path):
    target = path.with_name(path.stem + "-scored.jsonl")
    totals = Counter()
    counts = Counter()
    with path.open(encoding="utf-8") as src, target.open("x", encoding="utf-8") as dest:
        for line in src:
            row = json.loads(line)
            print(
                row["prompt"],
                row["rubric"],
                json.dumps(row["response"], ensure_ascii=False),
                sep="\n",
            )
            for dim in DIMENSIONS:
                score = input(f"{dim} [1 pass, 0 fail, Enter N/A]: ").strip()
                while score not in ("", "0", "1"):
                    score = input("Use 1, 0 or Enter: ").strip()
                if score:
                    row["scores"][dim] = int(score)
                    totals[dim] += int(score)
                    counts[dim] += 1
            row["review_notes"] = input("Failure reason or observation: ").strip()
            dest.write(json.dumps(row, ensure_ascii=False) + "\n")
            dest.flush()
    print("Reviewed fractions:", {k: f"{totals[k]}/{counts[k]}" for k in counts})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--grade", action="store_true")
    parser.add_argument("--repeats", type=int, default=1, choices=range(1, 6))
    args = parser.parse_args()
    if args.grade:
        grade(args.report)
    else:
        evaluate(args.report, args.repeats)
        print(json.dumps(summary(args.report), indent=2))


if __name__ == "__main__":
    main()
