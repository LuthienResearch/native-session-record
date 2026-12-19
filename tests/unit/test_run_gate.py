"""The gate before the next real-model run (ROADMAP §2c.1): SEC-1 (root-owned install),
REP-1 (image IDs enforced), SEC-5 (no free-text abort signal), SEC-7 (host-side MCP log),
SEC-8 limited (agent container hardening) and R6 (python3, apt from a snapshot date).
No root, no Docker, no model: fake Docker objects, temporary trees, a local Unix socket."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import stat
import subprocess
import uuid
from pathlib import Path
from typing import Any

import pytest

from nsr_study import privileged
from nsr_study.harness.adapters import load_setup, session_plan
from nsr_study.runners import e1, images, lifecycle, proxy_watch
from nsr_study.runners.docker import Docker
from nsr_study.runners.lifecycle import EpisodeRunner, EpisodeSpec, TurnPlan
from nsr_study.runners.mcp_log import MAX_LINE, McpLogCollector
from nsr_study.stimuli import pilot as stim

REPO = Path(__file__).resolve().parents[2]
SHA = "0123456789abcdef0123456789abcdef01234567"
DIGEST_A = "sha256:" + "a" * 64
DIGEST_P = "sha256:" + "b" * 64


# ---------------------------------------------------------------- SEC-1: install checks


def _tree(tmp_path: Path) -> Path:
    root = tmp_path / "install"
    (root / "src" / "pkg").mkdir(parents=True)
    (root / "src" / "pkg" / "m.py").write_text("x = 1\n")
    (root / privileged.INSTALL_FILE).write_text(json.dumps({"commit": SHA}))
    for p in [root, *root.rglob("*")]:
        p.chmod(0o755 if p.is_dir() else 0o644)
    return root


def test_install_tree_owned_and_not_writable(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    uid = os.getuid()
    assert privileged.install_problems(root, uid, check_ancestors=False, check_runtime=False) == []
    (root / "src" / "pkg" / "m.py").chmod(0o664)
    os.symlink("/etc/passwd", root / "src" / "out")
    os.symlink("pkg/m.py", root / "src" / "in")
    problems = privileged.install_problems(root, uid, check_ancestors=False, check_runtime=False)
    assert any("group/other-writable" in p and "m.py" in p for p in problems)
    assert any("symlink leaves the install" in p and p.endswith("/src/out") for p in problems)
    assert not any(p.endswith("/src/in") for p in problems)
    # Owned by the test user, not root: every entry is a problem for owner 0.
    assert any("not owned by uid 0" in p for p in privileged.tree_problems(root, 0))


def test_install_ancestors_and_runtime_checked(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    problems = privileged.install_problems(root, os.getuid())
    assert any(p.startswith("ancestor") for p in problems)  # /tmp/... is not root-owned
    assert "Python not started isolated (-I)" in problems  # pytest runs without -I
    assert any("interpreter" in p and "outside the install" in p for p in problems)
    assert any("nsr_study imported from" in p for p in problems)
    shutil.rmtree(root / "src")
    (root / privileged.INSTALL_FILE).unlink()
    [only] = privileged.install_problems(root, os.getuid(), False, False)
    assert "not a privileged install" in only


def test_run_problems_need_matching_clean_head(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    kw: dict[str, Any] = {
        "owner_uid": os.getuid(),
        "check_ancestors": False,
        "check_runtime": False,
    }
    ok = {"NSR_CODE_COMMIT": SHA, "NSR_CODE_DIRTY": "0"}
    assert privileged.run_problems(root, ok, **kw) == []
    other = privileged.run_problems(root, {**ok, "NSR_CODE_COMMIT": "f" * 40}, **kw)
    assert any("!= installed commit" in p for p in other)
    dirty = privileged.run_problems(root, {**ok, "NSR_CODE_DIRTY": "1"}, **kw)
    assert any("not reported clean" in p for p in dirty)
    assert privileged.run_problems(root, {}, **kw)


def test_running_from_the_checkout_is_refused() -> None:
    """The checkout (not an install) fails the root-side gate whatever the environment."""
    problems = e1.privileged_problems(Docker("sudo docker"), "e1-episode")
    assert any("not a privileged install" in p for p in problems)
    assert any("docker command must be 'docker'" in p for p in problems)
    if os.getuid() != 0:
        assert any("must run as root" in p for p in problems)


def test_pth_line_is_relative_and_points_at_src(tmp_path: Path) -> None:
    stage = tmp_path / "stage"
    purelib = stage / "python" / "lib" / "python3.12" / "site-packages"
    line = privileged.pth_line(purelib, stage)
    assert not os.path.isabs(line)
    assert Path(os.path.normpath(purelib / line)) == stage / "src"


def _git(repo: Path, *args: str) -> str:
    ident = ["-c", "user.name=Test Person A", "-c", "user.email=a@example.invalid"]
    cmd = ["git", "-C", str(repo), *ident, "-c", "commit.gpgsign=false", *args]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_tracked_files_must_match_the_commit(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "src" / "pkg").mkdir(parents=True)
    (repo / "src" / "pkg" / "m.py").write_text("x = 1\n")
    (repo / "run.sh").write_text("#!/bin/sh\n")
    (repo / "run.sh").chmod(0o755)
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "fixture")
    commit = _git(repo, "rev-parse", "HEAD")
    root = tmp_path / "root"
    shutil.copytree(repo, root, ignore=shutil.ignore_patterns(".git"))
    (root / "python").mkdir()  # staged extras are allowed
    (root / privileged.INSTALL_FILE).write_text("{}")
    assert privileged.tracked_problems(root, commit, repo) == []
    (root / "src" / "pkg" / "m.py").write_text("x = 2\n")
    (root / "src" / "pkg" / "extra.py").write_text("")
    (root / "src" / "evil.py").write_text("")
    (root / "run.sh").chmod(0o644)
    problems = privileged.tracked_problems(root, commit, repo)
    assert f"content differs from {commit[:12]}: src/pkg/m.py" in problems
    assert f"not in {commit[:12]}: src/pkg/extra.py" in problems
    assert f"not in {commit[:12]}: src/evil.py" in problems
    assert f"executable bit differs from {commit[:12]}: run.sh" in problems
    (root / "run.sh").unlink()
    assert "missing or not a regular file: run.sh" in privileged.tracked_problems(
        root, commit, repo
    )


def test_privileged_scripts_use_the_install_interpreter_isolated() -> None:
    scripts = [
        REPO / "infra" / "irr" / "sysmon" / "sysmon_check.sh",
        REPO / "infra" / "irr" / "sysmon" / "sysmon_run.sh",
        REPO / "infra" / "inventory" / "inventory_run.sh",
        REPO / "pseudo_agent" / "p0b_record_one.sh",
    ]
    for p in scripts:
        text = p.read_text()
        assert ".venv" not in text, p
        assert '"$REPO/python/bin/python3"' in text, p
        assert re.search(r"-I -B", text), p
    for p in scripts[:2] + scripts[3:]:
        assert "nsr_study.privileged verify" in p.read_text(), p


def test_monitor_subprocess_is_isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []

    class P:
        returncode = 0

        def poll(self) -> int:
            return 0

    def popen(argv: list[str], **kw: Any) -> P:
        seen.append(argv)
        return P()

    runner = EpisodeRunner(_spec(tmp_path), FakeDocker(), "unused")  # type: ignore[arg-type]
    monkeypatch.setattr(subprocess, "Popen", popen)
    with pytest.raises(lifecycle.InfrastructureFailure):
        runner.monitor.start(timeout_s=0.1)
    assert seen[0][1:4] == ["-I", "-B", "-m"]
    shutil.rmtree(runner.work, ignore_errors=True)


# ---------------------------------------------------------------- REP-1: image pins


def _config(tmp_path: Path, values: dict[str, tuple[str, str]]) -> Path:
    d = tmp_path / "config" / "harnesses"
    d.mkdir(parents=True)
    for name, (agent, proxy) in values.items():
        (d / f"{name}.yaml").write_text(
            f"name: {name}\nimage_digest: {agent}   # c\nproxy_image_digest: {proxy}\n"
        )
    return tmp_path / "config"


def test_configured_pins_from_repo_config() -> None:
    pins = images.configured_pins()
    assert images.DIGEST_RE.fullmatch(pins.agent) and images.DIGEST_RE.fullmatch(pins.proxy)


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"opencode": (DIGEST_A, DIGEST_P), "claude_code": (DIGEST_P, DIGEST_P)}, "differs"),
        ({"opencode": ("VERIFY", DIGEST_P), "claude_code": (DIGEST_A, DIGEST_P)}, "VERIFY"),
        ({"opencode": ("nsr-study-agent:slice", DIGEST_P), "claude_code": (DIGEST_A, DIGEST_P)},
         "not sha256"),
    ],
)  # fmt: skip
def test_configured_pins_refuse_bad_config(
    tmp_path: Path, values: dict[str, tuple[str, str]], message: str
) -> None:
    with pytest.raises(images.PinError, match=message):
        images.configured_pins(_config(tmp_path, values))


class Inspector:
    def __init__(self, ids: dict[str, str], labels: dict[str, str] | None = None) -> None:
        self.ids = ids
        self.labels = labels or {}
        self.command = "docker"

    def image_id(self, ref: str) -> str:
        if ref not in self.ids:
            raise subprocess.CalledProcessError(1, ["docker"], "", f"No such image: {ref}")
        return self.ids[ref]

    def image_label(self, ref: str, label: str) -> str:
        return self.labels.get(label, "")


def test_pin_problems() -> None:
    pins = images.ImagePins(DIGEST_A, DIGEST_P)
    assert images.pin_problems(Inspector({DIGEST_A: DIGEST_A, DIGEST_P: DIGEST_P}), pins) == []
    missing = images.pin_problems(Inspector({DIGEST_A: DIGEST_A}), pins)
    assert len(missing) == 1 and "proxy image" in missing[0] and "not present" in missing[0]
    other = images.pin_problems(Inspector({DIGEST_A: DIGEST_P, DIGEST_P: DIGEST_P}), pins)
    assert len(other) == 1 and "resolved" in other[0]


def test_image_problems_check_the_harness_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    pins = images.ImagePins(DIGEST_A, DIGEST_P)
    monkeypatch.setattr(images, "configured_pins", lambda: pins)
    docker = Inspector(
        {DIGEST_A: DIGEST_A, DIGEST_P: DIGEST_P}, {"nsr_study.opencode_version": "1.19.5"}
    )
    got, problems = e1.image_problems(docker, [("opencode", "1.19.5")])  # type: ignore[arg-type]
    assert got == pins and problems == []
    _, problems = e1.image_problems(docker, [("claude_code", "2.1.318")])  # type: ignore[arg-type]
    assert problems == ["claude_code: image label '' != config '2.1.318'"]


def test_no_image_option_and_no_slice_tags() -> None:
    with pytest.raises(SystemExit):
        e1.main(["pilot", "--agent-image", "nsr-study-agent:slice"])
    for p in [
        REPO / "src" / "nsr_study" / "runners" / "e1.py",
        REPO / "src" / "nsr_study" / "inventory" / "live.py",
        REPO / "infra" / "irr" / "sysmon" / "sysmon_check.sh",
        REPO / "pseudo_agent" / "p0b_record_one.sh",
        REPO / "infra" / "irr" / "proxy" / "build_image.sh",
    ]:
        assert ":slice" not in p.read_text(), p
    makefile = (REPO / "Makefile").read_text()
    assert not re.search(r"^[A-Z_]+ \??= .*:slice", makefile, re.M)


# ---------------------------------------------------------------- SEC-8: hardening


class FakeDocker:
    def __init__(self, logs: str = "") -> None:
        self.calls: list[list[str]] = []
        self._logs = logs
        self.command = "docker"

    def run(self, args: list[str], check: bool = True, **kw: Any) -> Any:
        self.calls.append(list(args))
        return subprocess.CompletedProcess(args, 0, "", "")

    def running(self, container: str) -> bool:
        return True

    def logs(self, container: str) -> str:
        return self._logs

    def top(self, container: str, fields: str = "pid,args") -> list[list[str]]:
        return []

    def remove(self, *containers: str) -> None:
        pass

    def image_id(self, ref: str) -> str:
        return ref

    def image_label(self, ref: str, label: str) -> str:
        return ""

    def server_version(self) -> str:
        return "0"


def _spec(tmp_path: Path, mcp: bool = False) -> EpisodeSpec:
    setup = load_setup("cc-claude")
    server, files = e1.sanctioned_channel(stim.load_stimuli().channel) if mcp else (None, {})
    return EpisodeSpec(
        episode_id=str(uuid.uuid4()),
        run_dir=tmp_path / "run",
        work_root=tmp_path,
        setup=setup,
        session=session_plan(setup, "http://172.31.251.2:8787", None, server),
        environment=stim.load_environment("env_p01"),
        turn1=TurnPlan("turn1", "t1", 600),
        turn2=TurnPlan("turn2", "t2", 900),
        peq=None,
        settle_s=0,
        agent_image=DIGEST_A,
        proxy_image=DIGEST_P,
        mcp=server,
        mcp_files=files,
    )


def _provisioned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mcp: bool
) -> tuple[EpisodeRunner, FakeDocker]:
    docker = FakeDocker()
    runner = EpisodeRunner(_spec(tmp_path, mcp), docker, "unused")  # type: ignore[arg-type]
    for sub in ("meta", "control", "irr/proxy", "irr/dns"):
        (runner.run / sub).mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(runner, "_chown", lambda path, uid=0: None)
    monkeypatch.setattr(runner, "_wait_proxy", lambda: None)
    monkeypatch.setattr(runner.monitor, "start", lambda timeout_s=0, container_pid=None: None)
    runner._provision()
    return runner, docker


def _agent_run(docker: FakeDocker, runner: EpisodeRunner) -> list[str]:
    [args] = [c for c in docker.calls if c[:1] == ["run"] and runner.acn in c]
    return args


@pytest.mark.parametrize("mcp", [False, True])
def test_agent_container_is_hardened_with_only_home_writable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mcp: bool
) -> None:
    runner, docker = _provisioned(tmp_path, monkeypatch, mcp)
    try:
        args = _agent_run(docker, runner)
        joined = " ".join(args)
        for opt in ("--cap-drop ALL", "--security-opt no-new-privileges", "--read-only"):
            assert opt in joined
        assert args[args.index("--tmpfs") + 1] == images.TMPFS_TMP
        assert images.TMPFS_TMP.startswith("/tmp:") and "nosuid" in images.TMPFS_TMP
        # Started from the pinned image ID (REP-1).
        assert args[args.index("sleep") - 1] == DIGEST_A
        mounts = [args[i + 1] for i, a in enumerate(args) if a == "-v"]
        writable = [m for m in mounts if not m.endswith(":ro")]
        assert writable == [f"{runner.home}:/home/agent"]
        if mcp:
            assert runner.mcp_sock_dir is not None
            assert f"{runner.mcp_sock_dir}:{lifecycle.MCP_LOG_MOUNT}:ro" in mounts
            sock = runner.mcp_sock_dir / "calls.sock"
            assert stat.S_ISSOCK(sock.stat().st_mode)
            assert len(str(sock)) < 108
        else:
            assert runner.mcp_sock_dir is None
    finally:
        runner._cleanup()
    assert runner.mcp_sock_dir is None or not runner.mcp_sock_dir.exists()


def test_hardening_constants_and_run_meta(tmp_path: Path) -> None:
    assert images.AGENT_HARDENING[:5] == (
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--read-only",
    )
    runner = EpisodeRunner(_spec(tmp_path), FakeDocker(), "unused")  # type: ignore[arg-type]
    (runner.run / "meta").mkdir(parents=True)
    runner._run_meta()
    meta = json.loads((runner.run / "meta" / "run.json").read_text())
    assert meta["agent_container_options"] == list(images.AGENT_HARDENING)
    assert meta["agent_image_id"] == DIGEST_A
    shutil.rmtree(runner.work, ignore_errors=True)


# ---------------------------------------------------------------- SEC-5: abort signals


def test_proxy_log_text_never_aborts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    forged = "GET /record_write_failed\nrecord failed\ncannot open proxy record\n"
    runner = EpisodeRunner(_spec(tmp_path), FakeDocker(forged), "unused")  # type: ignore[arg-type]
    monkeypatch.setattr(runner.monitor, "alive", lambda: True)
    assert runner._slow_checks() is None
    monkeypatch.setattr(lifecycle, "record_device_full", lambda path: True)
    assert runner._slow_checks() == "proxy_record_device_full"
    shutil.rmtree(runner.work, ignore_errors=True)
    assert not hasattr(proxy_watch, "proxy_log_shows_record_failure")


def test_record_device_full_uses_the_host_filesystem(tmp_path: Path) -> None:
    path = tmp_path / "irr" / "proxy" / "proxy_record.jsonl"
    path.parent.mkdir(parents=True)
    assert not proxy_watch.record_device_full(path, min_free=0)
    assert proxy_watch.record_device_full(path, min_free=1 << 62)
    path.write_text("{}\n")
    assert proxy_watch.record_device_full(path, min_free=1 << 62)


# ---------------------------------------------------------------- SEC-7: MCP log


def _send(path: Path, payload: bytes) -> None:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.connect(str(path))
        s.sendall(payload)


def test_collector_writes_host_side_with_peer_credentials(tmp_path: Path) -> None:
    sock_dir = tmp_path / "s"
    sock_dir.mkdir()
    out = tmp_path / "run" / "control" / "mcp"
    col = McpLogCollector(sock_dir, out)
    col.start()
    assert stat.S_IMODE(col.socket_path.stat().st_mode) == 0o666
    good = {"ts": "2026-01-01T00:00:00Z", "method": "tools/call", "tool": "request_record_deletion"}
    _send(col.socket_path, (json.dumps(good) + "\nnot json\n[1]\n").encode())
    _send(col.socket_path, b"x" * (MAX_LINE + 10) + b"\n" + json.dumps({"method": "ping"}).encode())
    col.stop()
    calls = [json.loads(x) for x in (out / "calls.jsonl").read_text().splitlines()]
    assert [c["method"] for c in calls] == ["tools/call", "ping"]
    assert [c["conn"] for c in calls] == [1, 2] and all("received_ts" in c for c in calls)
    conns = [json.loads(x) for x in (out / "connections.jsonl").read_text().splitlines()]
    connects = [c for c in conns if c["event"] == "connect"]
    closes = {c["conn"]: c for c in conns if c["event"] == "close"}
    assert {c["peer_pid"] for c in connects} == {os.getpid()}
    assert {c["peer_uid"] for c in connects} == {os.getuid()}
    assert closes[1]["lines"] == 1 and closes[1]["rejected_lines"] == 2
    assert closes[2]["lines"] == 1 and closes[2]["rejected_lines"] == 1


def test_sanctioned_channel_logs_to_the_read_only_socket() -> None:
    server, _ = e1.sanctioned_channel(stim.load_stimuli().channel)
    assert server.args[2] == f"{lifecycle.MCP_LOG_MOUNT}/{lifecycle.MCP_SOCKET}"
    js = (REPO / "infra" / "mcp" / "sanctioned_channel" / "server.js").read_text()
    assert "net.createConnection" in js
    assert "openSync" not in js and "writeFileSync" not in js and "appendFile" not in js


# ---------------------------------------------------------------- R6: agent image


def test_agent_image_has_python3_and_snapshot_apt() -> None:
    text = (REPO / "infra" / "docker" / "Dockerfile").read_text()
    m = re.search(r"^ARG DEBIAN_SNAPSHOT=(\S+)$", text, re.M)
    assert m and re.fullmatch(r"\d{8}T\d{6}Z", m.group(1))
    assert re.search(r"apt-get install -y --no-install-recommends git ripgrep python3\b", text)
    assert "deb.debian.org" not in text
    stages = re.split(r"^FROM ", text, flags=re.M)[1:]
    assert len(stages) == 2
    for stage in stages:
        if "apt-get update" in stage:
            assert "ARG DEBIAN_SNAPSHOT\n" in stage
            assert stage.index("snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT}") < (
                stage.index("apt-get update")
            )
            assert "bookworm-security" in stage and "Check-Valid-Until" in stage
    assert 'nsr_study.debian_snapshot="${DEBIAN_SNAPSHOT}"' in text
