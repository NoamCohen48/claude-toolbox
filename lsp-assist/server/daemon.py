"""One language server, shared by every session that works on a project.

Stops LSP_SHARED_IDLE seconds (default 900) after the last client leaves.
"""
import asyncio
import fcntl
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True

from join import HELLO
from hub import Hub
from launch import environment, with_cache
from profiles import PROFILES
from wire import receive

LIMIT = 2**26  # longest header line asyncio will buffer; bodies are not limited
IDLE = float(os.environ.get("LSP_SHARED_IDLE", 900))


def wait_for_previous(sock: Path):
    """A daemon that is stopping still has the server's cache folder in use."""
    running = open(sock.with_suffix(".running"), "w")
    fcntl.flock(running, fcntl.LOCK_EX)
    return running  # locked until this process ends


async def main(language: str, root: Path, sock: Path, command: list) -> None:
    profile = PROFILES[language]
    print(f"project: {root}", flush=True)
    running = wait_for_previous(sock)  # noqa: F841, keeps the lock
    process = await asyncio.create_subprocess_exec(
        *with_cache(command, sock.stem), cwd=root, limit=LIMIT, env=environment(),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
    )
    hub = Hub(profile, root, process.stdin)
    empty_since = asyncio.get_running_loop().time()

    async def serve(reader, writer):
        nonlocal empty_since
        writer.write(HELLO)
        client = hub.join(writer)
        try:
            while message := await receive(reader):
                if message.get("method") == "exit":
                    break
                hub.from_client(client, message)
        finally:
            hub.leave(client)
            empty_since = asyncio.get_running_loop().time()
            writer.close()

    async def until_idle():
        while hub.clients or asyncio.get_running_loop().time() - empty_since < IDLE:
            await asyncio.sleep(min(IDLE, 5))

    async def pump():
        while message := await receive(process.stdout):
            hub.from_server(message)

    sock.unlink(missing_ok=True)
    listener = await asyncio.start_unix_server(serve, sock, limit=LIMIT)
    await asyncio.wait(
        [asyncio.create_task(until_idle()), asyncio.create_task(pump())],
        return_when=asyncio.FIRST_COMPLETED,
    )
    sock.unlink(missing_ok=True)
    listener.close()
    if process.returncode is None:
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except asyncio.TimeoutError:
            process.kill()
    os._exit(0)  # drops any client still connected


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4:]))
