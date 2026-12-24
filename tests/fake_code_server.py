"""Stands in for code-server in tests. Handles only what Dusk uses.

Run as a program, it is either the server, or the command that opens a file in a window.
`/fake/...` lets a test act as the browser: load a window, reload it, and see what it was sent.
"""

import argparse
import asyncio
import gzip
import json
import os
import socket
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

HERE = Path(sys.argv[0]).parent  # the test's own copy, so tests cannot affect each other
MODE = (HERE / "mode").read_text().strip() if (HERE / "mode").exists() else ""


def note(name: str, text: object) -> None:
    with (HERE / name).open("a") as handle:
        handle.write(f"{text}\n")


def open_in_window(file: str) -> int:
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.connect(os.environ["VSCODE_IPC_HOOK_CLI"])
            sock.sendall(f"{file}\n".encode())
            return 0 if sock.recv(2) == b"ok" else 1
    except OSError:
        return 1


async def serve(args: argparse.Namespace) -> None:
    import uvicorn
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response
    from starlette.routing import Route, WebSocketRoute

    secret = os.environ["HASHED_PASSWORD"]
    windows: list[dict] = []

    async def load_window(folder: str) -> dict:
        path = f"{tempfile.gettempdir()}/fake-ipc-{uuid.uuid4().hex[:10]}.sock"
        window = {"folder": folder, "files": [], "socket": path}

        async def take(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            line = (await reader.readline()).decode().strip()
            if line:
                window["files"].append(line)
                writer.write(b"ok")
                await writer.drain()
            writer.close()

        window["server"] = await asyncio.start_unix_server(take, path)
        windows.append(window)
        return window

    def close_window(window: dict) -> None:
        window["server"].close()
        Path(window["socket"]).unlink(missing_ok=True)

    def public(window: dict) -> dict:
        return {key: window[key] for key in ("folder", "files", "socket")}

    async def session(request: Request) -> Response:
        """Like code-server: windows with a matching folder first, newest first, else any window."""
        wanted = request.query_params["filePath"]
        live = [w for w in reversed(windows) if Path(w["socket"]).exists()]
        live.sort(key=lambda w: not wanted.startswith(w["folder"] + "/"))
        return JSONResponse({"socketPath": live[0]["socket"]} if live else {})

    async def web(request: Request) -> Response:
        path = request.url.path
        if path == "/healthz":
            return JSONResponse({"status": "alive"})
        if request.headers.get("cookie") != f"code-server-session={secret}":
            return RedirectResponse("./login", status_code=302)
        if path == "/fake/load":
            return JSONResponse(public(await load_window(request.query_params["folder"])))
        if path == "/fake/reload":
            old = next(w for w in windows if w["socket"] == request.query_params["socket"])
            close_window(old)
            return JSONResponse(public(await load_window(old["folder"])))
        if path == "/fake/windows":
            return JSONResponse([public(w) for w in windows])
        if path == "/asset.js":
            return Response(
                gzip.compress(b"x" * 5000),
                headers={
                    "Content-Encoding": "gzip",
                    "Cache-Control": "public, max-age=31536000",
                    "ETag": '"abc"',
                    "Set-Cookie": "leak=1",
                    "Content-Type": "text/javascript",
                },
            )
        if path.startswith("/echo"):
            return JSONResponse(
                {
                    "method": request.method,
                    "path": request.scope["raw_path"].decode(),
                    "query": request.scope["query_string"].decode(),
                    "headers": dict(request.headers),
                    "body": (await request.body()).decode(),
                }
            )
        return PlainTextResponse("workbench")

    async def echo(websocket) -> None:
        if websocket.headers.get("cookie") != f"code-server-session={secret}":
            await websocket.close()
            return
        await websocket.accept()
        await websocket.send_text(websocket.url.path + "?" + websocket.url.query)
        async for message in websocket.iter_bytes():
            await websocket.send_bytes(message)

    host, port = args.bind_addr.split(":")
    methods = ["GET", "HEAD", "POST", "PUT", "DELETE"]
    app = Starlette(
        routes=[Route("/{path:path}", web, methods=methods), WebSocketRoute("/{path:path}", echo)]
    )
    sessions = Starlette(routes=[Route("/session", session)])
    limits = {"log_level": "warning", "ws_max_size": 2**30}
    servers = [
        uvicorn.Server(uvicorn.Config(sessions, uds=args.session_socket, **limits)),
        uvicorn.Server(uvicorn.Config(app, host=host, port=int(port), **limits)),
    ]
    try:
        await asyncio.gather(*(server.serve() for server in servers))
    finally:
        for window in windows:
            Path(window["socket"]).unlink(missing_ok=True)


def main() -> int:
    if "--version" in sys.argv:
        print("4.151.0 abcdef with Code 1.126.0")
        return 0
    if "--reuse-window" in sys.argv:
        return open_in_window(sys.argv[-1])
    note("starts", os.getpid())
    if MODE == "broken":
        print("something is wrong with this install")
        return 1
    if MODE == "port-taken-once" and len((HERE / "starts").read_text().split()) == 1:
        print("error listen EADDRINUSE: address already in use")
        return 1
    # VS Code's terminals are children that leave the process group
    child = subprocess.Popen(["sleep", "300"], start_new_session=True)
    note("children", child.pid)
    note("env", json.dumps(dict(os.environ)))
    parser = argparse.ArgumentParser()
    parser.add_argument("--bind-addr")
    parser.add_argument("--session-socket")
    asyncio.run(serve(parser.parse_known_args()[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
