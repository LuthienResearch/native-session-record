"""Run the model-exchange proxy: ``python -m nsr_study.irr.proxy --log PATH``.

The real API key is read from the environment variable named by ``--key-env`` (default
``ANTHROPIC_API_KEY``), never from the command line, and is never printed or recorded.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from aiohttp import web
from yarl import URL

from nsr_study.irr.proxy.app import ProxyConfig, create_app
from nsr_study.irr.proxy.record import ProxyRecordWriter, RecordWriteError

DEFAULT_UPSTREAM = "https://api.anthropic.com"


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.irr.proxy", description=__doc__)
    parser.add_argument("--log", required=True, help="per-episode proxy record (JSONL)")
    parser.add_argument("--host", default="127.0.0.1", help="listen address (plain HTTP)")
    parser.add_argument("--port", type=int, default=8787, help="listen port")
    parser.add_argument("--upstream", default=DEFAULT_UPSTREAM, help="upstream base URL (https)")
    parser.add_argument(
        "--key-env",
        default="ANTHROPIC_API_KEY",
        help="name of the environment variable holding the real upstream key",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if URL(args.upstream).scheme != "https":
        print("error: --upstream must be an https URL", file=sys.stderr)
        return 2
    api_key = os.environ.get(args.key_env, "")
    if not api_key:
        print(f"error: environment variable {args.key_env} is empty or unset", file=sys.stderr)
        return 2

    log_path = Path(os.path.expanduser(args.log))
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        writer = ProxyRecordWriter(log_path, secrets=[api_key])
    except (OSError, RecordWriteError) as exc:
        print(f"error: cannot open proxy record {log_path}: {exc}", file=sys.stderr)
        return 1

    config = ProxyConfig(upstream_base_url=args.upstream, upstream_api_key=api_key)
    logging.info("proxy record: %s; upstream: %s", log_path, args.upstream)
    web.run_app(
        create_app(config, writer),
        host=args.host,
        port=args.port,
        access_log=None,
        print=lambda msg: logging.info("%s", msg),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
