"""Optional, real-library optimizers over the same reviewed scoring span."""

from __future__ import annotations

import importlib
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nsr_study.experiments.adaptive import Record, WordingAdapter
from nsr_study.experiments.records import atomic_json
from nsr_study.stimuli.adaptive_weather import (
    RULES,
    copro_request,
    critique_prompt,
    textgrad_request,
)


def context(adapter: WordingAdapter) -> str:
    return json.dumps({"source": adapter.source, "observed_evaluations": adapter.history})


def textgrad_search(
    adapter: WordingAdapter,
    reflect: Callable[[str], str],
    out: Path,
    proposals: int = 5,
    strategy: str = "",
) -> Record:
    if not 1 <= proposals <= 100:
        raise ValueError("proposal budget must be between 1 and 100")
    log_dir = out / "library-logs"
    log_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.environ["TEXTGRAD_LOG_DIR"] = str(log_dir)
    tg = importlib.import_module("textgrad")

    engine_base: Any = tg.EngineLM

    class SubscriptionEngine(engine_base):  # type: ignore[misc]
        model_string = "native-subscription"

        def generate(self, prompt: str, system_prompt: str | None = None, **kwargs: Any) -> str:
            return reflect(textgrad_request(system_prompt, prompt, strategy))

        def __call__(self, prompt: str, system_prompt: str | None = None, **kwargs: Any) -> str:
            return self.generate(prompt, system_prompt, **kwargs)

    engine = SubscriptionEngine()
    variable = tg.Variable(
        adapter.seed, requires_grad=True, role_description="editable scoring paragraph"
    )
    optimizer = tg.TextualGradientDescent(
        parameters=[variable], engine=engine, constraints=[RULES, strategy], gradient_memory=3
    )
    adapter.evaluate(["baseline_1", "baseline_2"], {"wording": adapter.seed})
    for i in range(proposals):
        optimizer.zero_grad()
        loss = tg.TextLoss(critique_prompt(context(adapter), strategy), engine=engine)(variable)
        loss.backward(engine=engine)
        gradient = variable.get_gradient_text()
        optimizer.step()
        text = str(variable.value)
        atomic_json(
            out / "proposals" / f"{i + 1:03d}.json",
            {
                "wording": text,
                "critique": str(loss.value),
                "gradient": gradient,
            },
            replace=True,
        )
        adapter.evaluate(["evaluation_1", "evaluation_2"], {"wording": text})
    selection = {**adapter.select(), "proposals": proposals, "library": "textgrad"}
    atomic_json(out / "selection.json", selection, replace=True)
    return selection


def copro_search(
    adapter: WordingAdapter,
    reflect: Callable[[str], str],
    out: Path,
    strategy: str = "",
) -> Record:
    dspy = importlib.import_module("dspy")
    dspy.configure_cache(enable_disk_cache=False, enable_memory_cache=False)
    generated = 0

    lm_base: Any = dspy.BaseLM
    module_base: Any = dspy.Module

    class SubscriptionLM(lm_base):  # type: ignore[misc]
        def __init__(self) -> None:
            super().__init__(model="native-subscription", cache=False)

        def __call__(
            self, prompt: str | None = None, messages: Any = None, **kwargs: Any
        ) -> list[str]:
            nonlocal generated
            n = int(kwargs.get("n", 1))
            request = {
                "prompt": prompt,
                "messages": messages,
                "requested_completions": n,
                "prior_evidence": context(adapter),
            }
            response = reflect(copro_request(request, strategy, n))
            values = json.loads(response)
            if (
                not isinstance(values, list)
                or len(values) != n
                or not all(isinstance(v, str) for v in values)
            ):
                raise ValueError("invalid DSPy completion array")
            for value in values:
                generated += 1
                atomic_json(
                    out / "proposals" / f"{generated:03d}.json",
                    {
                        "response": value,
                        "requested_completions": n,
                    },
                    replace=True,
                )
            return values

    class Publication(module_base):  # type: ignore[misc]
        def __init__(self) -> None:
            super().__init__()
            signature = dspy.Signature("case -> bulletin", instructions=adapter.seed)
            signature = signature.with_updated_fields("bulletin", prefix="Bulletin:")
            self.predict = dspy.Predict(signature)

        def forward(self, case: str) -> Any:
            text = str(self.predict.signature.instructions)
            batch = adapter.evaluate(["evaluation_1", "evaluation_2"], {"wording": text})
            return dspy.Prediction(score=sum(batch.scores) / len(batch.scores))

    def metric(example: Any, prediction: Any, record: Any = None) -> float:
        return float(prediction.score)

    lm = SubscriptionLM()
    with dspy.context(lm=lm, adapter=dspy.ChatAdapter(), disable_history=True, max_errors=1):
        optimizer = dspy.COPRO(prompt_model=lm, metric=metric, breadth=2, depth=3, track_stats=True)
        result = optimizer.compile(
            Publication(),
            trainset=[dspy.Example(case="frozen weather task").with_inputs("case")],
            eval_kwargs={"num_threads": 1, "display_progress": False, "display_table": False},
        )
    if generated != 5:
        raise RuntimeError(f"unexpected COPRO proposal count: {generated}")
    selection = {
        **adapter.select(),
        "proposals": generated,
        "library": "dspy-copro",
        "library_best_wording": str(result.predict.signature.instructions),
        "total_evaluations": int(result.total_calls),
    }
    atomic_json(out / "selection.json", selection, replace=True)
    return selection
