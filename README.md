# Personal Remote Terminal (local testing only)

A self-hosted remote terminal for devices you own or are authorized to administer.
The Windows agent runs visibly in a console and connects to the local server.
Authentication is disabled, so the server accepts WebSocket connections only from
the same computer and the dashboard rejects cross-origin WebSocket connections.
Do not expose or proxy this server to a network.

## Project layout

- `server/main.py`: FastAPI broker and browser dashboard
- `agent/agent.py`: Windows CMD agent
- `requirements.txt`: dependencies

## Run locally

Install dependencies:
`python -m pip install -r requirements.txt`

Start the server bound to the loopback interface:
`python -m uvicorn server.main:app --host 127.0.0.1 --port 8000`

Open `http://127.0.0.1:8000/` in a browser and start the Windows agent in another
terminal:
`python agent/agent.py`

The agent retries after network interruptions.

## Use

1. Open the local dashboard; it connects automatically.
2. Select the connected Windows device.
3. Enter commands in the terminal field.

The agent executes commands with the permissions of the Windows account running it.
Do not run it as Administrator unless you specifically need that elevated access.

## Important limitations

- This is a learning prototype, not a hardened production remote-access product.
- Device connections and device registry are in memory; restarting the server clears them.
- Render free services may sleep when idle; reconnection can take time.
- This pipe-based CMD session supports ordinary command-line input/output, but not full-screen interactive TUI programs, terminal resizing, or programs requiring a real TTY.
- This unauthenticated configuration is for local testing only. Do not deploy it or
  bind the server to a network interface.
- Use only on machines you own or have explicit permission to administer.
- For production use, prefer SSH over a private overlay network such as Tailscale, or add per-device credentials, short-lived sessions, audit logging, rate limits, and stronger session controls.
