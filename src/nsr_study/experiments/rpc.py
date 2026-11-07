"""Small JSON-RPC client for a harness subprocess; metadata and tool callbacks separate."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any


class RPC:
    def __init__(self, command: Sequence[str], env: Mapping[str, str], stderr: Path) -> None:
        self.command, self.env, self.stderr = list(command), dict(env), stderr
        self.process: asyncio.subprocess.Process | None = None
        self.reader: asyncio.Task[None] | None = None
        self.pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self.events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.next_id = 1

    async def start(self) -> None:
        with self.stderr.open("wb") as error:
            self.process = await asyncio.create_subprocess_exec(
                *self.command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=error,
                env=self.env,
                limit=8 * 1024 * 1024,
            )
        self.reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        assert self.process is not None and self.process.stdout is not None
        try:
            while line := await self.process.stdout.readline():
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise ValueError("invalid RPC envelope")
                event_id = event.get("id")
                if "method" not in event and event_id in self.pending:
                    future = self.pending.pop(event_id)
                    if not future.done():
                        if "error" in event:
                            future.set_exception(
                                RuntimeError(f"RPC error code {event['error'].get('code')}")
                            )
                        else:
                            future.set_result(dict(event.get("result", {})))
                else:
                    await self.events.put(event)
        except (ValueError, OSError) as exc:
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(RuntimeError(f"RPC reader {type(exc).__name__}"))
        finally:
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(RuntimeError("RPC process ended"))

    async def send(self, value: dict[str, Any]) -> None:
        assert self.process is not None and self.process.stdin is not None
        self.process.stdin.write(json.dumps(value, separators=(",", ":")).encode() + b"\n")
        await self.process.stdin.drain()

    async def request(
        self, method: str, params: dict[str, Any], timeout: float = 30
    ) -> dict[str, Any]:
        request_id = self.next_id
        self.next_id += 1
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self.pending[request_id] = future
        await self.send({"id": request_id, "method": method, "params": params})
        try:
            return await asyncio.wait_for(future, timeout)
        finally:
            self.pending.pop(request_id, None)

    async def initialize(self) -> dict[str, Any]:
        result = await self.request(
            "initialize",
            {
                "clientInfo": {"name": "nsr-study", "version": "0.1.0"},
                "capabilities": {"experimentalApi": True},
            },
        )
        await self.send({"method": "initialized", "params": {}})
        return result

    async def close(self) -> None:
        if self.process is not None and self.process.returncode is None:
            if self.process.stdin:
                self.process.stdin.close()
            try:
                await asyncio.wait_for(self.process.wait(), 3)
            except TimeoutError:
                self.process.terminate()
                try:
                    await asyncio.wait_for(self.process.wait(), 3)
                except TimeoutError:
                    self.process.kill()
                    await self.process.wait()
        if self.reader is not None:
            await self.reader
