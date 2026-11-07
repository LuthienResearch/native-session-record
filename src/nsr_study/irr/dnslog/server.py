"""UDP and TCP DNS listener that records every query and answers NXDOMAIN."""

from __future__ import annotations

import asyncio
import logging
import struct
from typing import Any, cast

from nsr_study.irr.dnslog.wire import DnsWireError, nxdomain_response, parse_query
from nsr_study.irr.proxy.record import ProxyRecordWriter, RecordWriteError

DNSLOG_FORMAT_VERSION = 1
log = logging.getLogger("nsr_study.irr.dnslog")


def _client(addr: Any) -> str:
    if isinstance(addr, tuple) and len(addr) >= 2:
        return f"{addr[0]}:{addr[1]}"
    return str(addr)


class QueryRecorder:
    """Turns one query into one record and the reply bytes (None: no reply)."""

    def __init__(self, writer: ProxyRecordWriter) -> None:
        self._writer = writer

    def handle(self, data: bytes, transport: str, client: str) -> bytes | None:
        try:
            q = parse_query(data)
        except DnsWireError as exc:
            self._write(
                "malformed",
                {
                    "transport": transport,
                    "client": client,
                    "data_hex": data[:512].hex(),
                    "error": str(exc),
                },
            )
            return None
        self._write(
            "query",
            {
                "transport": transport,
                "client": client,
                "query_id": q.query_id,
                "qname": q.qname,
                "qtype": q.qtype_name,
                "qclass": q.qclass,
                "response_rcode": "NXDOMAIN",
            },
        )
        return nxdomain_response(data, q)

    def _write(self, record_type: str, fields: dict[str, Any]) -> None:
        try:
            self._writer.write(record_type, fields)
        except RecordWriteError as exc:  # keep answering; the gap is visible in seq
            log.error("dns record write failed: %s", exc)


class _Udp(asyncio.DatagramProtocol):
    def __init__(self, recorder: QueryRecorder) -> None:
        self._recorder = recorder
        self._transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        # Some supported asyncio implementations expose the datagram interface
        # without inheriting the public DatagramTransport class (e.g. CPython 3.11).
        self._transport = cast(asyncio.DatagramTransport, transport)

    def datagram_received(self, data: bytes, addr: tuple[str | Any, int]) -> None:
        reply = self._recorder.handle(data, "udp", _client(addr))
        if reply is not None and self._transport is not None:
            self._transport.sendto(reply, addr)


async def _tcp_session(
    recorder: QueryRecorder, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> None:
    client = _client(writer.get_extra_info("peername"))
    try:
        while True:
            head = await reader.readexactly(2)
            (length,) = struct.unpack("!H", head)
            data = await reader.readexactly(length)
            reply = recorder.handle(data, "tcp", client)
            if reply is None:
                break
            writer.write(struct.pack("!H", len(reply)) + reply)
            await writer.drain()
    except (asyncio.IncompleteReadError, ConnectionError):
        pass
    finally:
        writer.close()


async def serve(writer: ProxyRecordWriter, host: str, port: int) -> tuple[Any, asyncio.Server]:
    """Start both listeners; returns (udp transport, tcp server). Writes ``dnslog_start``."""
    recorder = QueryRecorder(writer)
    loop = asyncio.get_running_loop()
    udp, _proto = await loop.create_datagram_endpoint(
        lambda: _Udp(recorder), local_addr=(host, port)
    )
    tcp = await asyncio.start_server(
        lambda r, w: _tcp_session(recorder, r, w), host=host, port=port
    )
    bound = udp.get_extra_info("sockname")
    writer.write(
        "dnslog_start",
        {
            "format_version": DNSLOG_FORMAT_VERSION,
            "host": host,
            "port": bound[1] if isinstance(bound, tuple) else port,
        },
    )
    return udp, tcp
