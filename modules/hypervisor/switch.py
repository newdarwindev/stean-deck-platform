"""Learning Ethernet switch for QEMU stream netdevs. Only a private AF_UNIX listener."""

import asyncio
import os
from pathlib import Path
import struct
import sys

peers = set()
addresses = {}


async def serve(reader, writer):
    peers.add(writer)
    try:
        while True:
            (size,) = struct.unpack("!I", await reader.readexactly(4))
            if not 14 <= size <= 65535:
                break
            frame = await reader.readexactly(size)
            addresses[frame[6:12]] = writer
            target = addresses.get(frame[:6])
            outputs = list(peers) if frame[0] & 1 or target is None else [target]
            for peer in outputs:
                if peer is not writer and not peer.is_closing():
                    if peer.transport.get_write_buffer_size() > 1048576:
                        peer.close()
                    else:
                        peer.write(struct.pack("!I", size) + frame)
    except (asyncio.IncompleteReadError, ConnectionError):
        pass
    finally:
        peers.discard(writer)
        for address in [a for a, owner in addresses.items() if owner is writer]:
            del addresses[address]
        writer.close()


async def main(path):
    os.umask(0o077)
    if path.is_socket():
        path.unlink()
    server = await asyncio.start_unix_server(serve, path)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1])))
