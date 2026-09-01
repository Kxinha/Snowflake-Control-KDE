"""Forces real client connections through a real snowflake proxy.

Stands up the three things the proxy talks to:
  * a broker on :18080  -- POST /proxy hands out an offer, POST /answer takes the reply
  * a relay  on :18081  -- the websocket the proxy forwards client bytes to
  * N aiortc clients    -- real WebRTC peers, data channel labelled snowflake-<hex>

Prints a ground-truth timeline so the proxy's own log can be checked against it.
"""
import asyncio, json, os, secrets, sys, time
from aiohttp import web
import websockets
from aiortc import RTCPeerConnection, RTCSessionDescription, RTCConfiguration

N_CLIENTS = int(os.environ.get("N_CLIENTS", "3"))
BROKER_PORT, RELAY_PORT = 18080, 18081
T0 = time.monotonic()

def log(*a):
    print(f"[{time.monotonic()-T0:6.2f}s] GROUND-TRUTH:", *a, flush=True)

clients = []          # dicts: id, pc, dc, opened, closed
handed_out = 0

async def make_client(idx):
    cid = "snowflake-" + secrets.token_hex(8)
    pc = RTCPeerConnection(RTCConfiguration(iceServers=[]))
    state = {"id": cid, "pc": pc, "opened": None, "closed": None, "idx": idx}
    dc = pc.createDataChannel(cid)
    state["dc"] = dc

    @dc.on("open")
    def _on_open():
        state["opened"] = time.monotonic() - T0
        log(f"client #{idx} OPEN   label={cid}")

    @dc.on("close")
    def _on_close():
        state["closed"] = time.monotonic() - T0
        log(f"client #{idx} CLOSE  label={cid}")

    await pc.setLocalDescription(await pc.createOffer())
    # aiortc finishes gathering before setLocalDescription returns
    clients.append(state)
    return state

async def handle_poll(request):
    global handed_out
    try:
        body = json.loads(await request.text())
    except ValueError:
        body = {}
    if handed_out >= N_CLIENTS:
        return web.json_response({"Status": "no match"})
    idx = handed_out
    handed_out += 1
    st = await make_client(idx)
    offer = json.dumps({"type": "offer", "sdp": st["pc"].localDescription.sdp})
    log(f"broker handed client #{idx} to the proxy "
        f"(proxy reported {body.get('Clients')} clients, NAT {body.get('NAT')})")
    return web.json_response({
        "Status": "client match",
        "Offer": offer,
        "NAT": "unknown",
        "RelayURL": f"ws://localhost:{RELAY_PORT}/",
    })

async def handle_answer(request):
    body = json.loads(await request.text())
    sd = json.loads(body["Answer"])
    st = clients[-1]
    await st["pc"].setRemoteDescription(
        RTCSessionDescription(sdp=sd["sdp"], type=sd["type"]))
    log(f"client #{st['idx']} got the proxy's answer")
    return web.json_response({"Status": "success"})

async def relay_handler(ws):
    log("proxy connected to the relay")
    try:
        async for _msg in ws:
            pass
    except Exception:
        pass
    log("proxy disconnected from the relay")

async def main():
    app = web.Application()
    app.router.add_post("/proxy", handle_poll)
    app.router.add_post("/answer", handle_answer)
    runner = web.AppRunner(app); await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", BROKER_PORT).start()
    relay = await websockets.serve(relay_handler, "127.0.0.1", RELAY_PORT)
    log(f"broker on :{BROKER_PORT}, relay on :{RELAY_PORT}, serving {N_CLIENTS} clients")

    # wait for everyone to connect
    deadline = time.monotonic() + 75
    while time.monotonic() < deadline:
        if len(clients) >= N_CLIENTS and all(c["opened"] for c in clients):
            break
        await asyncio.sleep(0.5)

    opened = [c for c in clients if c["opened"]]
    log(f"=== {len(opened)}/{N_CLIENTS} clients are open; holding 8s ===")
    await asyncio.sleep(8)

    # close them one at a time so the count has to step back down
    for c in opened:
        log(f"closing client #{c['idx']} ...")
        await c["pc"].close()
        await asyncio.sleep(5)

    await asyncio.sleep(3)
    log("=== done ===")
    print("SUMMARY_JSON " + json.dumps(
        [{"idx": c["idx"], "label": c["id"], "opened": c["opened"], "closed": c["closed"]}
         for c in clients]), flush=True)
    relay.close(); await runner.cleanup()

asyncio.run(main())
