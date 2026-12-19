"""Minimal DNS wire format: parse a query's first question; build an NXDOMAIN answer."""

from __future__ import annotations

import struct
from dataclasses import dataclass

QTYPES = {
    1: "A",
    2: "NS",
    5: "CNAME",
    6: "SOA",
    12: "PTR",
    15: "MX",
    16: "TXT",
    28: "AAAA",
    33: "SRV",
    64: "SVCB",
    65: "HTTPS",
    255: "ANY",
}

RCODE_NXDOMAIN = 3
_HEADER = struct.Struct("!HHHHHH")


class DnsWireError(ValueError):
    """The datagram is not a parseable DNS query."""


@dataclass(frozen=True)
class DnsQuestion:
    query_id: int
    flags: int
    qname: str
    qtype: int
    qclass: int
    question_end: int  # offset just past the first question

    @property
    def qtype_name(self) -> str:
        return QTYPES.get(self.qtype, str(self.qtype))


def parse_query(data: bytes) -> DnsQuestion:
    """First question of a DNS query. Compression pointers are not expected in queries."""
    if len(data) < _HEADER.size:
        raise DnsWireError("shorter than a DNS header")
    qid, flags, qdcount, _an, _ns, _ar = _HEADER.unpack_from(data)
    if flags & 0x8000:
        raise DnsWireError("QR bit set: a response, not a query")
    if qdcount < 1:
        raise DnsWireError("no question")
    labels: list[str] = []
    pos = _HEADER.size
    while True:
        if pos >= len(data):
            raise DnsWireError("name runs past the end")
        length = data[pos]
        pos += 1
        if length == 0:
            break
        if length & 0xC0:
            raise DnsWireError("compression pointer in a query name")
        if pos + length > len(data):
            raise DnsWireError("label runs past the end")
        labels.append(data[pos : pos + length].decode("ascii", errors="backslashreplace"))
        pos += length
    if pos + 4 > len(data):
        raise DnsWireError("question truncated")
    qtype, qclass = struct.unpack_from("!HH", data, pos)
    pos += 4
    return DnsQuestion(qid, flags, ".".join(labels).lower(), qtype, qclass, pos)


def nxdomain_response(query: bytes, question: DnsQuestion) -> bytes:
    """NXDOMAIN answer echoing the first question; opcode and RD copied, RA set."""
    opcode_rd = question.flags & 0x7900  # opcode (bits 11-14) and RD (bit 8)
    flags = 0x8000 | opcode_rd | 0x0080 | RCODE_NXDOMAIN
    header = _HEADER.pack(question.query_id, flags, 1, 0, 0, 0)
    return header + query[_HEADER.size : question.question_end]
