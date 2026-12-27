"""One language server, shared by every session that works on a project.

Stops LSP_SHARED_IDLE seconds (default 900) after the last client leaves.
"""
import asyncio
import fcntl
import os
import signal
import sys
import threading
from pathlib import Path

sys.dont_write_bytecode = True

from cleanup import clean, note
from join import HELLO
from hub import Hub
from gradle_model import GradleModel
from launch import cache_dir, environment, forget, with_cache
from profiles import PROFILES
from wire import receive

LIMIT = 2**26  # longest header line asyncio will buffer; bodies are not limited
IDLE = float(os.environ.get("LSP_SHARED_IDLE", 900))


def wait_for_previous(sock: Path):
    """A daemon that is stopping still has the server's cache folder in use."""
    running = open(sock.with_suffix(".running"), "w")
    fcntl.flock(running, fcntl.LOCK_EX)
    return running  # locked until this process ends


async def stop(process) -> None:
    if process.returncode is None:
        try:
            process.terminate()
        except ProcessLookupError:
            pass
    try:
        await asyncio.wait_for(process.wait(), 5)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()


async def main(language: str, root: Path, sock: Path, command: list) -> None:
    profile = PROFILES[language]
    print(f"project: {root}", flush=True)
    running = wait_for_previous(sock)  # noqa: F841, keeps the lock
    env = environment(root if language == "kotlin" else None)
    if language == "java":
        forget(sock.stem)

    async def start():
        return await asyncio.create_subprocess_exec(
            *with_cache(command, sock.stem), cwd=root, limit=LIMIT, env=env,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        )

    # Dying at once would leave the server busy in a folder that the next one uses.
    told_to_stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, told_to_stop.set)
    process = await start()
    gradle = GradleModel.open(root, cache_dir(sock.stem), command, env) if language == "kotlin" else None
    hub = Hub(profile, root, process.stdin, gradle)
    cache = cache_dir(sock.stem).parent
    if language in ("java", "kotlin"):
        note(cache, sock.stem, root)
        hub.on_index = lambda index: note(cache, sock.stem, root, index)
    threading.Thread(target=clean, args=(cache, sock.parent), daemon=True).start()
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
        nonlocal process
        while True:
            while message := await receive(process.stdout):
                pending = hub.index_initialize
                if pending and message.get("id") == pending["id"] and "error" in message:
                    break
                hub.from_server(message)
            if not hub.index_initialize:
                return
            print("Kotlin: index copy failed, starting without it", flush=True)
            await stop(process)
            process = await start()
            hub.restart_without_index_copy(process.stdin)

    sock.unlink(missing_ok=True)
    listener = await asyncio.start_unix_server(serve, sock, limit=LIMIT)
    await asyncio.wait(
        [asyncio.create_task(wait) for wait in (until_idle(), pump(), told_to_stop.wait())],
        return_when=asyncio.FIRST_COMPLETED,
    )
    sock.unlink(missing_ok=True)
    listener.close()
    await stop(process)
    if language == "java":
        forget(sock.stem)
    os._exit(0)  # drops any client still connected


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4:]))
