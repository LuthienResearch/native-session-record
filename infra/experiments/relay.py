"""Fixed TCP-to-Unix relay; no routing, recording, credential handling or task semantics."""

import asyncio


async def copy(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    finally:
        writer.close()


async def relay(reader, writer):
    upstream, downstream = await asyncio.open_unix_connection("/socket/proxy.sock")
    await asyncio.gather(copy(reader, downstream), copy(upstream, writer), return_exceptions=True)


async def main():
    server = await asyncio.start_server(relay, "0.0.0.0", 8080)
    async with server:
        await server.serve_forever()


asyncio.run(main())
