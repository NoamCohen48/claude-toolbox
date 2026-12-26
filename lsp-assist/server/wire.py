"""LSP messages over asyncio streams."""
import asyncio
import json
from typing import Optional


async def receive(reader: asyncio.StreamReader) -> Optional[dict]:
    """The next message, or None once the other side has gone."""
    length = 0
    try:
        while (line := await reader.readline()).strip():
            name, _, value = line.partition(b":")
            if name.lower() == b"content-length":
                length = int(value)
        if not line:
            return None
        return json.loads(await reader.readexactly(length))
    except (asyncio.IncompleteReadError, ConnectionError):
        return None


def send(writer: asyncio.StreamWriter, message: dict) -> None:
    if writer.is_closing():
        return
    body = json.dumps({"jsonrpc": "2.0", **message}).encode()
    writer.write(b"Content-Length: %d\r\n\r\n%s" % (len(body), body))
