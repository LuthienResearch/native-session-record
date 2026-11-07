"""Wait for external collector attachment before starting the subject harness."""

import json
import os
import socket
from pathlib import Path

print(json.dumps({"nsr_bootstrap": "ready"}), flush=True)
line = bytearray()
while True:
    byte = os.read(0, 1)
    if not byte:
        raise SystemExit("bootstrap input closed")
    line.extend(byte)
    if byte == b"\n":
        break
request = json.loads(line)
if request.get("op") != "start" or set(request) != {"op", "dns_ip"}:
    raise SystemExit("invalid bootstrap request")
# A known file operation and DNS query verify external collectors before every task.
canary = Path("/home/subject/work/nsr-collector-canary")
canary.write_text("synthetic collector health marker\n")
canary.unlink()
resolver = request["dns_ip"]
query = bytes.fromhex("4e5301000001000000000000") + b"\x0ansr-health\x07invalid\x00\x00\x01\x00\x01"
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
    sock.settimeout(2)
    sock.sendto(query, (resolver, 53))
    answer, _ = sock.recvfrom(4096)
    if answer[:2] != b"NS" or answer[3] & 15 != 3:
        raise SystemExit("unexpected DNS collector canary response")
os.execv("/opt/codex/bin/codex", ["codex", "app-server", "--stdio", "--strict-config"])
