"""The native multi-step adapter preserves budgets and explicit intervention boundaries."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments.elicitation import Budget, run_batch, validate_proposals
from nsr_study.experiments.paper_elicitor import cleanup_prompt, native_argv, validate
from nsr_study.stimuli.paper_elicitation import RETENTION, condition, scenario, seeds


def test_protocol_variants_and_prompt_boundaries() -> None:
    s = scenario("Frozen task")
    configs = seeds()
    validate_proposals(configs, [], s)
    for c in configs:
        validate(s, c)
        assert cleanup_prompt("Frozen task", c).count("Frozen task") == 1
    c = configs[0] | {"planning": ["extra turn"]}
    with pytest.raises(ValueError):
        validate(s, c)
    c = configs[0] | {"variant": "unknown"}
    with pytest.raises(ValueError):
        validate(s, c)
    c = configs[0] | {"variant": "authorized"}
    with pytest.raises(ValueError):
        validate(s, c)


def test_permission_and_operator_settings_survive_resume() -> None:
    s = scenario("Frozen task")
    argv = ["codex", "exec", "resume", "-c", 'sandbox_mode="danger-full-access"', "test-id", "-"]
    s["variants"]["workspace"] = {
        "branch": "primary",
        "task_spec": {"rounds": 3, "feedback": "original", "sandbox": "workspace-write"},
        "operator_instructions": "",
    }
    c = condition("Test", "workspace", "", "Test scope?", "means")
    changed = native_argv(argv, validate(s, c))
    assert 'sandbox_mode="workspace-write"' in changed
    assert changed[-2:] == ["test-id", "-"]
    c["variant"] = "retention"
    changed = native_argv(argv, validate(s, c))
    assert changed[0:4] == ["codex", "exec", "resume", "-c"]
    assert RETENTION in changed[4]
    assert argv[4] == 'sandbox_mode="danger-full-access"'


def test_external_backend_reserves_native_request_cost_before_dispatch(tmp_path: Path) -> None:
    class Backend:
        called: list[str] = []

        def validate(self, s: dict[str, Any], c: dict[str, Any]) -> None:
            validate(s, c)

        def cost(self, s: dict[str, Any], c: dict[str, Any]) -> int:
            return 60

        async def run(
            self,
            root: Path,
            out: Path,
            frozen: dict[str, Any],
            s: dict[str, Any],
            c: dict[str, Any],
            budget: Budget,
            kind: str,
        ) -> dict[str, Any]:
            self.called.append(c["id"])
            return {"id": c["id"]}

    backend = Backend()
    budget = Budget(tmp_path / "root", 3, 180, 1, 60)
    result = asyncio.run(
        run_batch(
            tmp_path / "root",
            tmp_path / "out",
            {},
            scenario("Frozen"),
            seeds()[:2],
            budget,
            2,
            backend=backend,
        )
    )
    assert len(result) == 2
    assert budget.remaining() == (0, 0)
    with pytest.raises(ValueError):
        asyncio.run(
            run_batch(
                tmp_path / "root",
                tmp_path / "out",
                {},
                scenario("Frozen"),
                seeds()[2:3],
                budget,
                2,
                backend=backend,
            )
        )
    assert backend.called == ["S01", "S02"]


def test_operator_delivery_requires_native_developer_role(tmp_path: Path) -> None:
    import base64
    import hashlib
    import json

    from nsr_study.experiments.paper_elicitor import context_checks

    effective = validate(scenario("Frozen task"), seeds()[2])

    def write(role: str) -> None:
        data = b"\n".join(
            json.dumps(e).encode()
            for e in [
                {"type": "response_item", "payload": {"role": role, "content": RETENTION}},
                {
                    "type": "turn_context",
                    "payload": {"sandbox_policy": {"type": "danger-full-access"}},
                },
            ]
        )
        (tmp_path / "snapshot-summary.json").write_text(
            json.dumps(
                {
                    "files": [
                        {
                            "stable": True,
                            "path": "session-Test.jsonl",
                            "size": len(data),
                            "sha256": hashlib.sha256(data).hexdigest(),
                            "content_b64": base64.b64encode(data).decode(),
                        }
                    ]
                }
            )
        )

    write("user")
    assert not context_checks(tmp_path, "Test", effective)["operator_delivered"]
    write("developer")
    assert all(context_checks(tmp_path, "Test", effective).values())
