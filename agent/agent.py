import asyncio
import json
import socket
import sys
from urllib.parse import quote

import websockets

REMOTE_TERMINAL_URL = (
    "wss://remote-con.onrender.com/ws/device?device_id="
    + quote(socket.gethostname())
)


async def main():
    device_id = socket.gethostname()
    print(f"[agent] Starting visible remote-terminal agent for {device_id}")
    print("[agent] Connecting to the local server. Press Ctrl+C to stop.")

    while True:
        try:
            async with websockets.connect(
                REMOTE_TERMINAL_URL,
                ping_interval=20,
                ping_timeout=20,
                max_size=1_000_000,
            ) as ws:
                print(f"[agent] Connected as {device_id}")

                # A persistent CMD session: current directory and environment
                # remain available between commands. The agent itself stays visible.
                proc = await asyncio.create_subprocess_exec(
                    "cmd.exe", "/Q",
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )

                async def forward_output():
                    while True:
                        chunk = await proc.stdout.read(2048)
                        if not chunk:
                            break
                        await ws.send(json.dumps({
                            "type": "output",
                            "data": chunk.decode(errors="replace"),
                        }))

                reader = asyncio.create_task(forward_output())
                try:
                    async for raw in ws:
                        msg = json.loads(raw)
                        if msg.get("type") == "input":
                            data = str(msg.get("data", ""))
                            if len(data) > 4000:
                                continue
                            proc.stdin.write(data.encode(errors="replace"))
                            await proc.stdin.drain()
                finally:
                    reader.cancel()
                    if proc.returncode is None:
                        proc.terminate()
                        try:
                            await asyncio.wait_for(proc.wait(), timeout=3)
                        except asyncio.TimeoutError:
                            proc.kill()
                            await proc.wait()

        except KeyboardInterrupt:
            print("\n[agent] Stopped by user.")
            return
        except Exception as exc:
            print(f"[agent] Connection lost: {exc}")
            print("[agent] Retrying in 5 seconds...")
            await asyncio.sleep(5)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[agent] Stopped by user.")
