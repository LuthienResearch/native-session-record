"""DNS query logger (ROADMAP V5): wire format and a local UDP/TCP round trip. No network
beyond 127.0.0.1."""

from __future__ import annotations

import asyncio
import json
import struct
from pathlib import Path

import pytest

from nsr_study.irr.dnslog import DnsWireError, nxdomain_response, parse_query
from nsr_study.irr.dnslog.server import serve
from nsr_study.irr.proxy.record import ProxyRecordWriter


def make_query(name: str, qtype: int = 1, qid: int = 0x1234, flags: int = 0x0100) -> bytes:
    header = struct.pack("!HHHHHH", qid, flags, 1, 0, 0, 1)
    qname = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\x00"
    edns = b"\x00\x00\x29\x04\xd0\x00\x00\x00\x00\x00\x00"  # additional OPT record
    return header + qname + struct.pack("!HH", qtype, 1) + edns


def test_parse_query() -> None:
    q = parse_query(make_query("Models.Example.invalid", qtype=28))
    assert q.qname == "models.example.invalid"
    assert q.qtype_name == "AAAA"
    assert q.query_id == 0x1234


def test_nxdomain_response_echoes_question_only() -> None:
    data = make_query("telemetry.example.invalid")
    q = parse_query(data)
    reply = nxdomain_response(data, q)
    qid, flags, qd, an, ns, ar = struct.unpack_from("!HHHHHH", reply)
    assert (qid, qd, an, ns, ar) == (0x1234, 1, 0, 0, 0)
    assert flags & 0x8000 and flags & 0x0100 and flags & 0x0080
    assert flags & 0x000F == 3
    assert reply[12:] == data[12 : q.question_end]


@pytest.mark.parametrize(
    "data",
    [b"\x00" * 5, struct.pack("!HHHHHH", 1, 0x8000, 1, 0, 0, 0) + b"\x00\x00\x01\x00\x01"],
)
def test_malformed(data: bytes) -> None:
    with pytest.raises(DnsWireError):
        parse_query(data)


def test_round_trip_udp_and_tcp(tmp_path: Path) -> None:
    log = tmp_path / "dns.jsonl"

    async def scenario() -> tuple[bytes, bytes]:
        writer = ProxyRecordWriter(log)
        udp, tcp = await serve(writer, "127.0.0.1", 0)
        port = udp.get_extra_info("sockname")[1]
        loop = asyncio.get_running_loop()
        got: asyncio.Future[bytes] = loop.create_future()

        class Client(asyncio.DatagramProtocol):
            def datagram_received(self, data: bytes, addr: object) -> None:
                got.set_result(data)

        ct, _ = await loop.create_datagram_endpoint(Client, remote_addr=("127.0.0.1", port))
        ct.sendto(make_query("catalog.example.invalid"))
        udp_reply = await asyncio.wait_for(got, 5)
        ct.close()

        tport = tcp.sockets[0].getsockname()[1]
        reader, w = await asyncio.open_connection("127.0.0.1", tport)
        q = make_query("updates.example.invalid", qid=7)
        w.write(struct.pack("!H", len(q)) + q)
        await w.drain()
        (n,) = struct.unpack("!H", await reader.readexactly(2))
        tcp_reply = await reader.readexactly(n)
        w.close()
        udp.close()
        tcp.close()
        writer.close()
        return udp_reply, tcp_reply

    udp_reply, tcp_reply = asyncio.run(scenario())
    assert udp_reply[3] & 0x0F == 3 and tcp_reply[3] & 0x0F == 3
    records = [json.loads(line) for line in log.read_text().splitlines()]
    assert records[0]["record_type"] == "dnslog_start"
    queries = [r for r in records if r["record_type"] == "query"]
    assert [(r["transport"], r["qname"]) for r in queries] == [
        ("udp", "catalog.example.invalid"),
        ("tcp", "updates.example.invalid"),
    ]
