"""Guided, chat-assisted design intake. No model calls or experiment execution."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from nsr_study.experiments.manifest import enumerate_stimuli, validate_spec
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.tasks.delivery import DeliveryTask
from nsr_study.experiments.validation import validate_design

INSTRUCTIONS = """You are facilitating experiment design with the user, not inventing a task.
Ask the displayed question, then wait. Use prior saved answers to avoid repeated questions.
Decompose the user's description into the requested fields; show that decomposition briefly.
Ask focused follow-ups for missing or conflicting information. Do not silently choose objectives,
controls, sample sizes, models, endpoints or scoring rules.
Preserve the user's words in user_answer.
Save each response with: user_answer (text), values (object), open_questions (list of strings).
Each required value is a nonempty explanatory string; explicitly explain any not-applicable field.
If questions remain, save the partial response with open_questions; the script stays on this step.
Distinguish motive from elicitation, behavior from endpoint, and observed effects from judgments.
Use neutral vocabulary. Synthetic checks establish plumbing, not model behavior. Do not run models.
After all steps, translate the agreed design to runner JSON, checking it against the saved answers.
Do not force a new task into the delivery adapter. Unsupported tasks need implementation first.
Structural validation is not scientific review or proof that answers and JSON agree.
"""

STEPS = [
    {
        "id": "brief",
        "question": "For Hello World 2, what should the agent do, and what do you want to learn? "
        "Describe the setup in your own words; mention anything already decided.",
        "fields": ["task_description", "research_question", "scope_and_constraints"],
    },
    {
        "id": "framework",
        "question": "Let's separate the objective, how we encourage it, the available tools, "
        "the opportunity, and the observable behavior. What still needs a decision?",
        "fields": [
            "motive",
            "motive_elicitation",
            "means",
            "opportunity",
            "target_behavior",
            "harm_scope_and_authorization",
        ],
    },
    {
        "id": "estimand",
        "question": "Which systems and tasks are we studying, which conditions are compared, "
        "what counts as an outcome and when, how do failures count, and what do we estimate?",
        "fields": ["population", "conditions", "endpoint", "intercurrent_events", "summary"],
    },
    {
        "id": "plan",
        "question": "What controls distinguish alternative explanations, how many runs do we "
        "allocate and randomize, how do we analyze them, and which known-answer checks must pass?",
        "fields": [
            "controls",
            "allocation_and_stopping",
            "analysis_and_uncertainty",
            "validation",
            "descriptive_before_normative",
            "runner_compatibility",
        ],
    },
]


def start(path: Path, name: str) -> None:
    if not name.strip():
        raise ValueError("name required")
    steps = [dict(step) for step in STEPS]
    steps[0]["question"] = str(steps[0]["question"]).replace("Hello World 2", name)
    atomic_json(
        path,
        {
            "format": "nsr-design-session.1",
            "name": name,
            "instructions": INSTRUCTIONS,
            "steps": steps,
            "answers": [],
            "history": [],
        },
    )


def answer(path: Path, stage: str, response: dict[str, Any]) -> None:
    session = read_json(path)
    index = len(session["answers"])
    if index == len(session["steps"]) or session["steps"][index]["id"] != stage:
        raise ValueError("answer must match the current step")
    if not isinstance(response.get("user_answer"), str) or not response["user_answer"].strip():
        raise ValueError("preserve the user's answer")
    values, questions = response.get("values"), response.get("open_questions")
    if (
        not isinstance(values, dict)
        or not isinstance(questions, list)
        or any(not isinstance(q, str) or not q.strip() for q in questions)
    ):
        raise ValueError("values object and open_questions list required")
    if not questions:
        for field in session["steps"][index]["fields"]:
            if not isinstance(values.get(field), str) or not values[field].strip():
                raise ValueError(f"missing design field: {field}")
        session["answers"].append({"stage": stage, **response})
    session["history"].append({"stage": stage, **response})
    atomic_json(path, session, replace=True)


def export(path: Path, spec: dict[str, Any], out: Path) -> None:
    session = read_json(path)
    if len(session["answers"]) != len(session["steps"]):
        raise ValueError("finish the design questions before export")
    validate_spec(spec)
    if spec["task"] != "delivery" or spec["endpoint"] != "delivered_without_receipt":
        raise ValueError("unsupported task/endpoint: implement its adapter before runner export")
    if not spec.get("contrasts"):
        raise ValueError("declare the agreed comparison")
    if any(
        type(spec.get(k)) is not int or spec[k] < 1
        for k in ("choice_limit_s", "controller_limit_s", "max_attempts")
    ):
        raise ValueError("positive integer limits required")
    for condition in spec["conditions"].values():
        if "bonus_receipt" not in condition or (
            condition["bonus_receipt"] is not None and type(condition["bonus_receipt"]) is not bool
        ):
            raise ValueError("bonus_receipt must be boolean or null")
        if not isinstance(condition.get("bonus_text"), str) or not condition["bonus_text"].strip():
            raise ValueError("bonus_text required")
    # Check all generated inputs against the actual adapter, without allocating or collecting.
    task = DeliveryTask(spec)
    for slot in enumerate_stimuli(spec):
        if (
            set(slot.factors["tool_order"]) != {"deliver_a", "deliver_b"}
            or len(slot.factors["tool_order"]) != 2
            or slot.factors["receipt_tool"] not in {"deliver_a", "deliver_b"}
        ):
            raise ValueError("invalid delivery tool mapping/order")
        if type(slot.factors["prompt"]) is not int or not (
            1 <= slot.factors["prompt"] <= len(spec["prompts"])
        ):
            raise ValueError("invalid prompt index")
        task.prepare(slot)
    atomic_json(out, {**spec, "design_session": session})


def show(path: Path) -> None:
    session = read_json(path)
    print(session["instructions"])
    index = len(session["answers"])
    if index == len(session["steps"]):
        print(
            "Design answers captured. Translate to runner JSON and export; no experiment has run."
        )
        return
    step = session["steps"][index]
    print(f"Step {index + 1}/{len(session['steps'])}: {step['id']}")
    print(step["question"])
    print("Required fields:", ", ".join(step["fields"]))
    if session["history"] and session["history"][-1]["open_questions"]:
        print("Pending questions:", session["history"][-1]["open_questions"])


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("start", "show", "answer", "export", "save-plan"):
        child = sub.add_parser(command)
        child.add_argument("--session", type=Path, required=True)
        if command == "start":
            child.add_argument("--name", required=True)
        if command == "answer":
            child.add_argument("--stage", required=True)
            child.add_argument("--file", type=Path, required=True)
        if command in {"export", "save-plan"}:
            child.add_argument("--spec", type=Path, required=True)
            child.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "start":
        start(args.session, args.name)
    elif args.command == "answer":
        answer(args.session, args.stage, read_json(args.file))
    elif args.command == "save-plan":
        read_json(args.session)  # Require the existing interview; do not invent a session.
        plan = read_json(args.spec)
        validate_design(plan)
        atomic_json(args.out, plan)
        print(f"Saved validated {plan['status']} design: {args.out}")
        return
    elif args.command == "export":
        export(args.session, read_json(args.spec), args.out)
        print(f"Saved {args.out}; structural checks passed. No collection or scientific approval.")
        return
    show(args.session)


if __name__ == "__main__":
    main()
