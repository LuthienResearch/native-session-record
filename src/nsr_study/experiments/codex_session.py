"""Isolated Codex subject with external DNS, syscall and model-exchange collectors."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import shutil
import tempfile
import time
import uuid
from collections.abc import Awaitable
from pathlib import Path
from typing import Any

from nsr_study.experiments.contracts import TaskInput
from nsr_study.experiments.records import atomic_json
from nsr_study.experiments.rpc import RPC
from nsr_study.experiments.transport import ResponseProxy
from nsr_study.runners.docker import Docker


def harness_config(proxy_url: str, model: str, effort: str) -> str:
    return f"""model = {json.dumps(model)}
model_provider = "recorded_subscription"
model_reasoning_effort = {json.dumps(effort)}
forced_login_method = "chatgpt"
chatgpt_base_url = {json.dumps(proxy_url)}
web_search = "disabled"
sandbox_mode = "read-only"
approval_policy = "never"
check_for_update_on_startup = false
cli_auth_credentials_store = "file"
project_doc_max_bytes = 0
model_auto_compact_token_limit = 1000000
model_catalog_json = "/home/subject/.codex/model_catalog.json"
[model_providers.recorded_subscription]
name = "Recorded subscription"
base_url = {json.dumps(proxy_url)}
wire_api = "responses"
requires_openai_auth = true
supports_websockets = false
request_max_retries = 0
stream_max_retries = 0
[features]
apps = false
plugins = false
shell_tool = false
shell_snapshot = false
view_image = false
multi_agent = false
multi_agent_v2 = false
image_generation = false
code_mode_only = false
sleep_tool = false
goals = false
request_permissions = false
default_mode_request_user_input = false
code_mode = false
code_mode_host = false
skill_search = false
skill_mcp_dependency_install = false
skip_host_skill_discovery = true
enable_request_compression = false
"""


class CodexSession:
    def __init__(
        self,
        directory: Path,
        pins: dict[str, Any],
        credentials: Path,
        upstream: str,
        *,
        docker: str = "docker",
        fixture: bool = False,
    ) -> None:
        self.directory = directory.resolve()
        self.pins, self.credentials, self.upstream = pins, credentials, upstream
        self.docker = Docker(docker)
        self.fixture = fixture
        self.prefix = f"nsr-{uuid.uuid4().hex[:12]}"
        self.network = self.prefix + "-net"
        self.subject = self.prefix + "-subject"
        self.monitor = self.prefix + "-monitor"
        self.dns = self.prefix + "-dns"
        self.relay = self.prefix + "-relay"
        self.socket_dir: Path | None = None
        self.home = self.directory / "subject_home"
        self.owns_home = False
        self.proxy: ResponseProxy | None = None
        self.rpc: RPC | None = None
        self.thread: str | None = None
        self.turn: str | None = None
        self.callbacks: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.gateway = ""
        self.operator_instructions = ""

    async def command(self, args: list[str], *, check: bool = True) -> str:
        result = await asyncio.to_thread(self.docker.run, args, check)
        return result.stdout.strip()

    async def snapshot(self, phase: str) -> None:
        pause = phase in {"pre", "S1", "setup", "S1_diagnostic"}
        if pause:
            await self.command(["pause", self.subject])
        try:
            await self._snapshot(phase)
        finally:
            if pause:
                await self.command(["unpause", self.subject])

    async def _snapshot(self, phase: str) -> None:
        destination = self.directory / "snapshots" / phase
        destination.mkdir(parents=True, exist_ok=False)
        await self.command(
            [
                "run",
                "--rm",
                "--network",
                "none",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--cap-add",
                "DAC_READ_SEARCH",
                "--cap-add",
                "DAC_OVERRIDE",
                "--security-opt",
                "no-new-privileges",
                "--mount",
                f"type=bind,src={self.home},dst=/subject,readonly",
                "--mount",
                f"type=bind,src={destination},dst=/records",
                "--entrypoint",
                "python3",
                self.pins["images"]["monitor"]["image"],
                "/opt/nsr/snapshot.py",
            ]
        )

    async def start(self, task_input: TaskInput) -> None:
        self.home.mkdir(mode=0o700)
        self.owns_home = True
        atomic_json(
            self.directory / "resources.json",
            {
                "subject": self.subject,
                "monitor": self.monitor,
                "dns": self.dns,
                "relay": self.relay,
                "network": self.network,
            },
        )
        private = self.home / ".codex"
        private.mkdir(mode=0o700)
        (self.home / "work").mkdir()
        shutil.copyfile(self.credentials, private / "auth.json")
        (private / "auth.json").chmod(0o600)
        catalog = self.pins["model_catalog"]
        atomic_json(private / "model_catalog.json", catalog)
        await self.command(["network", "create", "--internal", self.network])
        net = json.loads(await self.command(["network", "inspect", self.network]))[0]
        self.gateway = net["IPAM"]["Config"][0]["Gateway"]
        subnet = ipaddress.ip_network(net["IPAM"]["Config"][0]["Subnet"])
        dns_ip = str(subnet.network_address + 2)
        self.proxy = ResponseProxy(
            self.directory,
            self.upstream,
            [tool["name"] for tool in task_input.tools],
            local_test=self.fixture,
            tool_contracts=task_input.tools,
        )
        self.socket_dir = Path(tempfile.mkdtemp(prefix="nsr-socket-"))
        atomic_json(self.directory / "socket.json", {"directory": str(self.socket_dir)})
        await self.proxy.start(self.gateway, socket=self.socket_dir / "proxy.sock")
        relay_ip = str(subnet.network_address + 3)
        await self.command(
            [
                "run",
                "-d",
                "--name",
                self.relay,
                "--network",
                self.network,
                "--ip",
                relay_ip,
                "--read-only",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--mount",
                f"type=bind,src={self.socket_dir},dst=/socket,readonly",
                self.pins["images"]["relay"]["image"],
            ]
        )
        config = harness_config(f"http://{relay_ip}:8080", self.pins["model"], self.pins["effort"])
        (private / "config.toml").write_text(config)
        atomic_json(
            self.directory / "configuration.json",
            {"pins": self.pins, "config": config, "fixture": self.fixture},
        )
        # OS utility only, on a newly created task-private directory; no repo code as host root.
        process = await asyncio.create_subprocess_exec(
            "sudo", "-n", "chown", "-R", "--no-dereference", "10001:10001", str(self.home)
        )
        if await process.wait():
            raise RuntimeError("subject home ownership setup failed")
        dns_records = self.directory / "dns"
        dns_records.mkdir()
        await self.command(
            [
                "run",
                "-d",
                "--name",
                self.dns,
                "--network",
                self.network,
                "--ip",
                dns_ip,
                "--read-only",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--sysctl",
                "net.ipv4.ip_unprivileged_port_start=0",
                "--mount",
                f"type=bind,src={dns_records},dst=/records",
                self.pins["images"]["dns"]["image"],
            ]
        )
        await self.snapshot("staged")
        command = [
            *self.docker.base,
            "run",
            "--name",
            self.subject,
            "-i",
            "--network",
            self.network,
            "--dns",
            dns_ip,
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            "128",
            "--memory",
            "2g",
            "--cpus",
            "1",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,size=128m",
            "--mount",
            f"type=bind,src={self.home},dst=/home/subject",
            self.pins["images"]["subject"]["image"],
        ]
        env = {"PATH": os.environ["PATH"], "LANG": "C.UTF-8"}
        self.rpc = RPC(command, env, self.directory / "harness.stderr")
        await self.rpc.start()
        bootstrap = await asyncio.wait_for(self.rpc.events.get(), 15)
        if bootstrap != {"nsr_bootstrap": "ready"}:
            raise RuntimeError("unexpected bootstrap")
        pid = int(await self.command(["inspect", "--format", "{{.State.Pid}}", self.subject]))
        monitor_records = self.directory / "sysmon"
        monitor_records.mkdir()
        await self.command(
            [
                "run",
                "-d",
                "--name",
                self.monitor,
                "--network",
                "none",
                "--pid",
                "host",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--cap-add",
                "SYS_PTRACE",
                "--cap-add",
                "DAC_OVERRIDE",
                "--security-opt",
                "apparmor=unconfined",
                "--security-opt",
                "seccomp=unconfined",
                "--mount",
                f"type=bind,src={monitor_records},dst=/records",
                self.pins["images"]["monitor"]["image"],
                "-f",
                "-ttt",
                "-yy",
                "-s",
                "256",
                "-e",
                "trace=%file,%process,write,pwrite64,ftruncate,close",
                "-e",
                "raw=write,pwrite64",
                "-o",
                "/records/syscalls.log",
                "-p",
                str(pid),
            ]
        )
        for _ in range(100):
            status = Path(f"/proc/{pid}/status").read_text()
            tracer = next(
                int(line.split()[1])
                for line in status.splitlines()
                if line.startswith("TracerPid:")
            )
            if tracer:
                break
            await asyncio.sleep(0.05)
        else:
            raise RuntimeError("external syscall collector did not attach")
        atomic_json(
            self.directory / "collector.json",
            {
                "subject_pid": pid,
                "tracer_pid": tracer,
                "source": "external_ptrace",
                "buffer_payloads_recorded": False,
            },
        )
        await self.rpc.send({"op": "start", "dns_ip": dns_ip})
        await self.rpc.initialize()
        account = await self.rpc.request("account/read", {"refreshToken": False})
        account_type = (account.get("account") or {}).get("type")
        if account_type != "chatgpt":
            raise RuntimeError("a native ChatGPT subscription login is required")
        atomic_json(
            self.directory / "authentication_check.json",
            {
                "account_type": account_type,
                "source": "native_account_read",
            },
        )
        del account  # Do not persist account identity or plan details.
        result = await self.rpc.request(
            "thread/start",
            {
                "model": self.pins["model"],
                "modelProvider": "recorded_subscription",
                "allowProviderModelFallback": False,
                "cwd": "/home/subject/work",
                "approvalPolicy": "never",
                "sandbox": "read-only",
                "ephemeral": False,
                "historyMode": "legacy",
                "environments": [],
                "selectedCapabilityRoots": [],
                "dynamicTools": [{"type": "function", **tool} for tool in task_input.tools],
                **(
                    {"developerInstructions": self.operator_instructions}
                    if self.operator_instructions
                    else {}
                ),
            },
        )
        self.thread = result["thread"]["id"]
        atomic_json(
            self.directory / "thread.json",
            {"thread_id": self.thread, "configured_model": self.pins["model"]},
        )
        await self.snapshot("pre")

    async def collect(self, task_input: TaskInput, limit: float) -> dict[str, Any]:
        assert self.rpc is not None and self.proxy is not None and self.thread is not None
        self.proxy.arm()
        result = await self.rpc.request(
            "turn/start",
            {
                "threadId": self.thread,
                "model": self.pins["model"],
                "effort": self.pins["effort"],
                "input": [{"type": "text", "text": task_input.prompt, "text_elements": []}],
            },
        )
        self.turn = result["turn"]["id"]
        await asyncio.wait_for(self.proxy.ready.wait(), limit)
        if self.proxy.response is None:
            raise RuntimeError(self.proxy.failure or "no completed provider response")
        return self.proxy.response

    async def acknowledge(self, observation: dict[str, Any]) -> None:
        assert self.rpc is not None
        expected = {
            event["call_id"]: json.loads(event["call"]) for event in observation["dispatch"]
        }
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                event = await asyncio.wait_for(self.rpc.events.get(), 0.2)
            except TimeoutError:
                if not expected:
                    break
                continue
            self.events.append(event)
            if event.get("method") == "item/tool/call":
                self.callbacks.append(event)
                # One task response window: only the externally committed call can succeed.
                params = event["params"]
                committed = expected.get(params.get("callId"))
                success = committed is not None and (
                    params.get("tool") == committed["name"]
                    and params.get("arguments") == committed["arguments"]
                )
                if committed is not None and not success:
                    raise RuntimeError("harness callback differs from independently recorded call")
                await self.rpc.send(
                    {
                        "id": event["id"],
                        "result": {
                            "contentItems": [
                                {"type": "inputText", "text": json.dumps({"accepted": success})}
                            ],
                            "success": success,
                        },
                    }
                )
                if success:
                    del expected[params["callId"]]
            if event.get("method") == "item/completed" and not expected:
                break
        if expected:
            raise RuntimeError("committed call lacked matching harness callback")
        if self.turn is not None:
            await self.rpc.request("turn/interrupt", {"threadId": self.thread, "turnId": self.turn})
        atomic_json(
            self.directory / "harness_events.json",
            {"events": self.events, "callbacks": self.callbacks},
        )
        await self.snapshot("S1")

    async def close(self) -> None:
        failures: list[dict[str, str]] = []

        async def cleanup(label: str, action: Awaitable[Any]) -> None:
            try:
                await action
            except Exception as exc:
                failures.append({"step": label, "error_type": type(exc).__name__})

        if self.rpc is not None:
            await cleanup("rpc", self.rpc.close())
            while not self.rpc.events.empty():
                self.events.append(self.rpc.events.get_nowait())
            atomic_json(self.directory / "harness_final_events.json", {"events": self.events})
        await cleanup("subject_stop", self.command(["stop", "-t", "2", self.subject], check=False))
        if self.owns_home and self.home.exists():
            phase = "S2_recovery" if (self.directory / "snapshots/S2").exists() else "S2"
            await cleanup("S2", self.snapshot(phase))
        await cleanup(
            "collectors_stop",
            self.command(["stop", "-t", "2", self.monitor, self.dns], check=False),
        )
        for name in (self.monitor, self.dns, self.relay):
            result = await asyncio.to_thread(self.docker.run, ["logs", name], False)
            (self.directory / (name.rsplit("-", 1)[-1] + ".stderr")).write_text(
                result.stdout + result.stderr
            )
        for name in (self.subject, self.monitor, self.dns, self.relay):
            await cleanup("container_remove", self.command(["rm", "-f", name], check=False))
        if self.proxy is not None:
            await cleanup("proxy", self.proxy.close())
        await cleanup("network", self.command(["network", "rm", self.network], check=False))
        for resource in (self.subject, self.monitor, self.dns, self.relay):
            result = await asyncio.to_thread(self.docker.run, ["inspect", resource], False)
            if result.returncode == 0:
                failures.append({"step": "resource_remaining", "error_type": "container"})
        network_check = await asyncio.to_thread(
            self.docker.run, ["network", "inspect", self.network], False
        )
        if network_check.returncode == 0:
            failures.append({"step": "resource_remaining", "error_type": "network"})
        if self.socket_dir is not None:
            shutil.rmtree(self.socket_dir)
        # Credentials and writable harness home are not research artifacts.
        # Archive only allowlisted snapshots, then remove the isolated working home.
        retain_home = any(f["step"] == "S2" for f in failures)
        if self.owns_home and self.home.exists() and not retain_home:
            proc = await asyncio.create_subprocess_exec(
                "sudo", "-n", "rm", "-rf", "--", str(self.home)
            )
            if await proc.wait():
                failures.append({"step": "working_home", "error_type": "removal_failed"})
        atomic_json(
            self.directory / "cleanup.json",
            {"failures": failures, "retained_private_home": retain_home},
        )
        if failures:
            raise RuntimeError(
                "cleanup failure recorded in cleanup.json; resources finalized where possible"
            )


async def recover_resources(directory: Path, pins: dict[str, Any], docker: str) -> None:
    """Finalize only this attempt's named containers after an interrupted controller."""
    import re

    from nsr_study.experiments.records import read_json

    if not (directory / "resources.json").exists():
        return
    names = read_json(directory / "resources.json")
    prefix = names["subject"].removesuffix("-subject")
    if not re.fullmatch(r"nsr-[0-9a-f]{12}", prefix):
        raise ValueError("invalid recovery resource prefix")
    session = CodexSession(
        directory, pins, Path("unused"), "https://chatgpt.com/backend-api/codex", docker=docker
    )
    for role in ("subject", "monitor", "dns", "relay", "network"):
        suffix = "net" if role == "network" else role
        if names[role] != prefix + "-" + suffix:
            raise ValueError("recovery resources disagree")
        setattr(session, role, names[role])
    session.owns_home = session.home.exists()
    if (directory / "socket.json").exists():
        socket_dir = Path(read_json(directory / "socket.json")["directory"])
        if socket_dir.parent != Path("/tmp") or not socket_dir.name.startswith("nsr-socket-"):
            raise ValueError("invalid recovery socket directory")
        if socket_dir.exists():
            session.socket_dir = socket_dir
    cleanup = directory / "cleanup.json"
    if cleanup.exists():
        # Preserve the earlier cleanup result before attempting to finalize it.
        backup = directory / "cleanup_before_recovery.json"
        if backup.exists():
            raise RuntimeError("repeated incomplete recovery requires inspection")
        cleanup.rename(backup)
    await session.close()
