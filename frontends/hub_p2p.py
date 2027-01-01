"""Hub pairing: one short-code handshake, then Group-only traffic."""
import asyncio
import os
import re
import socket
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from p2p_ws_client import Group, HTTPExporter, HubUnion, connect_code, create_code, load_room, save_room


def install(app, *, web_port, token, here):
    signal = os.environ.get("GA_P2P_SIGNAL", "ws://47.101.182.29:49157/ws")
    name = os.environ.get("GA_P2P_NAME", "ga-hub-phone")
    rooms = Path(os.environ.get("GA_P2P_ROOMS", "~/.p2p_ws/rooms.json")).expanduser()
    # 组内每个 hub 一个成员名(hub: 前缀供 customer 自动连接)；被叫导出本机 API。
    member = "hub:" + os.environ.get("GA_P2P_MEMBER", f"{socket.gethostname()}-{web_port}")
    state = dict(started=False, group=None, task=None, invite=None, status="idle", error=None)
    pairing = asyncio.Lock()
    group_task = union = None
    app.state.p2p_pair_open = True

    async def serve_customer(ws, peer):
        await HTTPExporter(ws, f"http://127.0.0.1:{web_port}", allow=("/api/",),
                           query={"t": token}).serve_forever()

    def start_group(room):
        nonlocal union, group_task
        union = HubUnion()  # 换组不沿用上一组的会话缓存
        group = state["group"] = Group(room["signal_url"], room["room"], member, serve_customer, union.use)
        group_task = asyncio.create_task(group.run())

    async def stop_group():
        nonlocal group_task, union
        tasks = [t for t in (state["task"], group_task) if t is not None]
        state.update(task=None, group=None, invite=None, status="idle", error=None)
        group_task = union = None
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def new_pair():
        try:
            invite = state["invite"] = await create_code(signal, rooms_file=None)
            state["status"] = "waiting"
            ws = await invite.connect(direct_timeout=0)
            await ws.close()
            save_room(signal, invite.room, name=name, path=rooms)
            start_group(load_room(name, path=rooms))
        except Exception as exc:
            state.update(status="error", error=str(exc))
        finally:
            state["invite"] = None

    @app.get("/pair")
    async def pair():
        task = state["task"]
        if not state["group"] and not pairing.locked() and (task is None or task.done()):
            state.update(status="starting", error=None, task=asyncio.create_task(new_pair()))
        return Response(content='''<!doctype html><meta charset="utf-8"><title>PC pairing</title>
<h2>Phone pairing</h2><p>Enter this code on the phone:</p><pre id="code">waiting...</pre>
<p id="state">starting...</p><script>
async function poll(){try{let r=await fetch('/pair/status'),s=await r.json();
document.querySelector('#code').textContent=s.code||'-';
document.querySelector('#state').textContent=s.status+(s.error?' : '+s.error:'');
if(s.status!=='connected')setTimeout(poll,1000)}catch(e){document.querySelector('#state').textContent=e}}
poll();</script>''', media_type="text/html")

    @app.post("/p2p/api/pair")
    async def claim(request: Request):
        try:
            body = await request.json()
        except ValueError:
            body = None
        code = body.get("code") if isinstance(body, dict) else None
        if not isinstance(code, str) or not re.fullmatch(r"[0-9]{9}", code):
            return JSONResponse({"error": "invalid_code"}, status_code=400)
        task = state["task"]
        if pairing.locked() or (task and not task.done()):
            return JSONResponse({"error": "busy"}, status_code=409)
        async with pairing:
            try:
                ws = await asyncio.wait_for(connect_code(
                    signal, code, name=name, rooms_file=rooms, direct_timeout=0, peer_timeout=15), 50)
            except (ConnectionError, OSError, TimeoutError, ValueError):
                return JSONResponse({"error": "pair_failed"}, status_code=422)
            await ws.close()
            await stop_group()
            start_group(load_room(name, path=rooms))
            return {"ok": True}

    @app.api_route("/p2p/api/{path:path}", methods=["GET", "POST"])
    async def p2p_api(request: Request, path: str):
        """组内其他 hub 的并集 API(会话名 name@hub)，用法同 /api/。首次调用才连接。"""
        group, client = state["group"], union
        if not group:
            return JSONResponse({"error": "not paired"}, status_code=404)
        query = request.url.query
        with group.auto_links("hub:"):
            if not client.connected.is_set() and any(p.startswith("hub:") for p in group.members):
                try:
                    await asyncio.wait_for(client.connected.wait(), 10)
                except asyncio.TimeoutError:
                    pass
            status, body = await client.request(
                request.method, f"/api/{path}" + (f"?{query}" if query else ""), await request.body())
        return Response(body, status_code=status, media_type="application/json")

    @app.get("/pair/status")
    async def pair_status():
        invite, group = state["invite"], state["group"]
        status = state["status"]
        if group:
            status = "connected" if group.online else "connecting"
        return JSONResponse({
            "status": status,
            "code": getattr(invite, "code", None),
            "expires_at": getattr(invite, "expires_at", None),
            "error": state["error"],
        })

    @asynccontextmanager
    async def lifespan(app):
        if state["started"]:
            raise RuntimeError("P2P lifespan is already running")
        state["started"] = True
        try:
            try:
                room = load_room(name, path=rooms)
            except KeyError:
                pass  # Unpaired hubs remain available for /pair.
            else:
                start_group(room)
            yield
        finally:
            await stop_group()
            state["started"] = False

    state["lifespan"] = lifespan
    return state
