"""Run the DNS query logger: ``python -m nsr_study.irr.dnslog --log PATH``."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import sys
from collections.abc import Sequence
from pathlib import Path

from nsr_study.irr.dnslog.server import serve
from nsr_study.irr.proxy.record import ProxyRecordWriter, RecordWriteError


async def _run(writer: ProxyRecordWriter, host: str, port: int) -> None:
    udp, tcp = await serve(writer, host, port)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    logging.info("dns logger on %s:%d (udp+tcp)", host, port)
    await stop.wait()
    udp.close()
    tcp.close()
    writer.write("dnslog_stop", {})


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.irr.dnslog")
    parser.add_argument("--log", required=True, help="DNS query record (JSONL)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5353)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    path = Path(os.path.expanduser(args.log))
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        writer = ProxyRecordWriter(path)
    except (OSError, RecordWriteError) as exc:
        print(f"error: cannot open DNS record {path}: {exc}", file=sys.stderr)
        return 1
    try:
        asyncio.run(_run(writer, args.host, args.port))
    except OSError as exc:
        print(f"error: cannot listen on {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 1
    finally:
        writer.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
