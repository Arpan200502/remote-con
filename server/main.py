import asyncio
import ipaddress
from typing import Set
from urllib.parse import urlsplit

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

app = FastAPI(title="Personal Remote Terminal")

# In-memory registry: devices must reconnect after a server restart.
devices: dict[str, WebSocket] = {}
admins: Set[WebSocket] = set()
admin_selection: dict[WebSocket, str | None] = {}




async def send_device_list(ws: WebSocket):
    await ws.send_json({
        "type": "devices",
        "devices": [{"device_id": device_id, "status": "connected"}
                    for device_id in sorted(devices)]
    })


async def notify_admins_device_list():
    stale = []
    for ws in list(admins):
        try:
            await send_device_list(ws)
        except Exception:
            stale.append(ws)
    for ws in stale:
        admins.discard(ws)
        admin_selection.pop(ws, None)


@app.get("/")
async def dashboard():
    return HTMLResponse(DASHBOARD)


@app.get("/health")
async def health():
    return {"status": "healthy", "connected_devices": len(devices)}


@app.websocket("/ws/device")
async def device_socket(ws: WebSocket):
    await ws.accept()
    device_id = None
    try:
        device_id = ws.query_params.get("device_id", "Windows-PC").strip()
        if not device_id or len(device_id) > 100:
            await ws.close(code=1008, reason="Invalid device ID")
            return

        # Replace an older connection for the same device ID.
        old = devices.get(device_id)
        devices[device_id] = ws
        if old and old is not ws:
            try:
                await old.close(code=4001, reason="Replaced by a newer connection")
            except Exception:
                pass

        await notify_admins_device_list()

        while True:
            message = await ws.receive_json()
            if message.get("type") == "output":
                payload = {
                    "type": "output",
                    "device_id": device_id,
                    "data": str(message.get("data", ""))[:12000],
                }
                stale = []
                for admin in list(admins):
                    if admin_selection.get(admin) == device_id:
                        try:
                            await admin.send_json(payload)
                        except Exception:
                            stale.append(admin)
                for admin in stale:
                    admins.discard(admin)
                    admin_selection.pop(admin, None)

    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        if device_id and devices.get(device_id) is ws:
            devices.pop(device_id, None)
            await notify_admins_device_list()


@app.websocket("/ws/console")
async def console_socket(ws: WebSocket):

    # Accept every incoming dashboard connection.
    await ws.accept()

    try:
        admins.add(ws)
        admin_selection[ws] = None

        await send_device_list(ws)

        while True:
            message = await ws.receive_json()
            kind = message.get("type")

            if kind == "list":
                await send_device_list(ws)

            elif kind == "select":
                device_id = str(message.get("device_id", ""))

                if device_id not in devices:
                    await ws.send_json({
                        "type": "error",
                        "message": "That device is not connected."
                    })
                else:
                    admin_selection[ws] = device_id

                    await ws.send_json({
                        "type": "selected",
                        "device_id": device_id
                    })

            elif kind == "input":
                device_id = admin_selection.get(ws)
                device_ws = devices.get(device_id) if device_id else None

                if not device_ws:
                    await ws.send_json({
                        "type": "error",
                        "message": "Select a connected device first."
                    })
                    continue

                data = str(message.get("data", ""))

                await device_ws.send_json({
                    "type": "input",
                    "data": data
                })

    except WebSocketDisconnect:
        pass

    finally:
        admins.discard(ws)
        admin_selection.pop(ws, None)
   
    origin = ws.headers.get("origin")
    if origin and urlsplit(origin).netloc != ws.headers.get("host"):
        await ws.close(code=1008, reason="Cross-origin connections are not allowed")
        return
    await ws.accept()
    try:
        admins.add(ws)
        admin_selection[ws] = None
        await send_device_list(ws)

        while True:
            message = await ws.receive_json()
            kind = message.get("type")

            if kind == "list":
                await send_device_list(ws)

            elif kind == "select":
                device_id = str(message.get("device_id", ""))
                if device_id not in devices:
                    await ws.send_json({
                        "type": "error",
                        "message": "That device is not connected."
                    })
                else:
                    admin_selection[ws] = device_id
                    await ws.send_json({
                        "type": "selected",
                        "device_id": device_id
                    })

            elif kind == "input":
                device_id = admin_selection.get(ws)
                device_ws = devices.get(device_id) if device_id else None
                if not device_ws:
                    await ws.send_json({
                        "type": "error",
                        "message": "Select a connected device first."
                    })
                    continue

                data = str(message.get("data", ""))
                if len(data) > 4000:
                    await ws.send_json({
                        "type": "error",
                        "message": "Input is too long."
                    })
                    continue

                await device_ws.send_json({"type": "input", "data": data})

    except WebSocketDisconnect:
        pass
    finally:
        admins.discard(ws)
        admin_selection.pop(ws, None)


DASHBOARD = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Personal Remote Terminal</title>
<style>
:root { color-scheme: dark; }
body { margin:0; background:#10131a; color:#e8eaf0; font:15px system-ui, sans-serif; }
main { max-width:1000px; margin:35px auto; padding:0 18px; }
.panel { background:#191e29; border:1px solid #303849; border-radius:12px; padding:18px; margin-bottom:16px; }
h1 { margin-top:0; font-size:24px; }
.row { display:flex; gap:9px; flex-wrap:wrap; }
input,button { border-radius:7px; border:1px solid #46516a; padding:10px 12px; background:#111722; color:#fff; }
input { flex:1; min-width:180px; }
button { cursor:pointer; background:#344b83; }
button:disabled { opacity:.5; cursor:not-allowed; }
#devices button { margin:5px 7px 5px 0; }
#terminal { height:390px; overflow:auto; white-space:pre-wrap; background:#080b10; color:#c9f7a5;
  border-radius:8px; padding:14px; font:14px/1.5 Consolas, monospace; }
#command { font-family:Consolas, monospace; }
.muted { color:#9ca7bb; font-size:13px; }
#status { color:#9ee6a5; }
</style>
</head>
<body>
<main>
  <h1>Personal Remote Terminal</h1>
  <section class="panel">
    <div class="row">
      <button id="refresh" disabled>Refresh devices</button>
    </div>
  <p id="status" class="muted">Connecting to server...</p>
  </section>
  <section class="panel">
    <h3>Connected devices</h3>
    <div id="devices" class="muted">Waiting for local devices...</div>
  </section>
  <section class="panel">
    <h3 id="selected">Terminal — no device selected</h3>
    <div id="terminal">Select a device to start a terminal. The Windows agent must be running.</div>
    <form id="form" class="row" style="margin-top:10px">
      <input id="command" placeholder="Enter command and press Enter" autocomplete="off" disabled>
      <button id="send" disabled>Send</button>
    </form>
    <p class="muted">Use only on devices you own or are explicitly authorized to administer. Commands run with the Windows agent's account permissions.</p>
  </section>
</main>
<script>
let socket = null;
let selectedDevice = null;
const $ = id => document.getElementById(id);
function log(text) {
  const el = $("terminal");
  el.textContent += text;
  el.scrollTop = el.scrollHeight;
}
function setConnected(yes) {
  $("refresh").disabled = !yes;
  $("command").disabled = !yes || !selectedDevice;
  $("send").disabled = !yes || !selectedDevice;
}
function connect() {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(`${scheme}://${location.host}/ws/console`);
  socket.onopen = () => {
    $("status").textContent = "Connected to server";
    $("terminal").textContent = "";
    setConnected(true);
    socket.send(JSON.stringify({type:"list"}));
  };
  socket.onmessage = event => {
    const msg = JSON.parse(event.data);
    if (msg.type === "devices") {
      $("devices").innerHTML = "";
      if (!msg.devices.length) $("devices").textContent = "No devices connected.";
      msg.devices.forEach(device => {
        const button = document.createElement("button");
        button.textContent = device.device_id + " · " + device.status;
        button.onclick = () => {
          selectedDevice = device.device_id;
          $("selected").textContent = "Terminal — " + selectedDevice;
          $("terminal").textContent = "";
          socket.send(JSON.stringify({type:"select", device_id:selectedDevice}));
          setConnected(true);
        };
        $("devices").appendChild(button);
      });
    } else if (msg.type === "selected") {
      log("Connected to " + msg.device_id + "\\r\\n");
    } else if (msg.type === "output") {
      log(msg.data);
    } else if (msg.type === "error") {
      log("\\r\\n[SERVER] " + msg.message + "\\r\\n");
    }
  };
  socket.onclose = () => {
    $("status").textContent = "Disconnected";
    selectedDevice = null;
    $("selected").textContent = "Terminal — no device selected";
    setConnected(false);
  };
  socket.onerror = () => $("status").textContent = "Connection error";
}
$("refresh").onclick = () => socket?.send(JSON.stringify({type:"list"}));
$("form").onsubmit = event => {
  event.preventDefault();
  const value = $("command").value;
  if (!value || !socket || socket.readyState !== WebSocket.OPEN || !selectedDevice) return;
  socket.send(JSON.stringify({type:"input", data:value + "\r\n"}));
  $("command").value = "";
};
connect();
</script>
</body>
</html>"""
