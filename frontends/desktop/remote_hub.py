"""Desktop session view of existing HubUnion links. Never starts/pairs a hub."""
import hashlib
import logging
import os
import socket
from pathlib import Path
from urllib.parse import quote

from aiohttp import ClientSession, ClientTimeout, web


log = logging.getLogger(__name__)


def valid_peer_name(name):
    return isinstance(name, str) and bool(name) and not any(c in name for c in '/\\?#%')


class RemoteDirectory:
    def __init__(self, root):
        self.root = Path(root)
        self.port = int(os.getenv('GA_HUB_WEB_PORT') or int(os.getenv('GA_HUB_PORT', '19736')) + 1)
        self.me = os.getenv('GA_P2P_MEMBER', f'{socket.gethostname()}-{self.port}')
        self.scope = hashlib.sha256(f'{self.root.resolve()}:{self.port}:{self.me}'.encode()).hexdigest()[:24]
        self.peers, self.hubs = {}, set()
        self.rows, self.psig = [], ''

    async def get(self, path, **params):
        return await self._request("GET", path, params=params)

    async def _request(self, method, path, **kwargs):
        # Same local credential contract as hub.call(); do not send the token through the renderer.
        token = os.getenv('GA_HUB_TOKEN') or (self.root / 'temp' / '.hub_token').read_text().strip()
        async with ClientSession(timeout=ClientTimeout(total=26), cookies={'ga_hub_t': token}) as client:
            async with client.request(method, f'http://127.0.0.1:{self.port}/p2p/api/{path}', **kwargs,
                                  allow_redirects=False) as res:
                if method == "GET" and res.status != 200:
                    raise ConnectionError('Hub unavailable')
                return await res.json(content_type=None)

    async def online(self):
        data = await self.get('hubs')
        return set(data) - {self.me} if isinstance(data, list) else set()

    async def inventory(self):
        try:
            hubs = await self.online()
            if hubs:
                delta = await self.get('peers', psig=self.psig)
                if not delta.get('same'):
                    self.rows, self.psig = delta['rows'], delta['psig']
            else:
                self.rows, self.psig = [], ''
        except Exception:
            hubs = set()
        self.hubs, self.peers = hubs, {}
        for row in self.rows:
            name = row['name']; base, sep, hub = name.rpartition('@')
            if sep and base and hub == row.get('hub') and hub in hubs and 'get' in row.get('caps', []) and not (base == 'd.new' or base.startswith('d.new-')):
                self.peers[name] = {k: row.get(k) for k in ('name', 'hub', 'title', 'run', 'caps', 'llm')}
        return self.peers

    async def directory(self, request):
        rows = await self.inventory()
        return web.json_response({'scope': self.scope, 'hubs': sorted(self.hubs), 'rows': list(rows.values())})

    async def create_session(self, request):
        if request.content_type != 'application/json': raise web.HTTPUnsupportedMediaType()
        try: body = await request.json()
        except ValueError: raise web.HTTPBadRequest() from None
        hub = body.get('hub') if isinstance(body, dict) else None
        if not valid_peer_name(hub) or hub == self.me: raise web.HTTPBadRequest()
        try:
            reply = await self._request('POST', 'sessions', json={'hub':hub})
        except Exception:
            return web.json_response({'error':'Hub unavailable'}, status=502)
        if not isinstance(reply, dict) or reply.get('error'):
            return web.json_response({'error':(reply or {}).get('error') if isinstance(reply,dict) else 'Invalid Hub response'}, status=502)
        return web.json_response({'ok':True})

    async def history(self, request):
        q = request.query
        name = q.get('name', '')
        if not valid_peer_name(name) or name not in self.peers:
            raise web.HTTPNotFound()
        def number(key):
            value = q.get(key, '0')
            if not value.isascii() or not value.isdigit() or len(value) > 12:
                raise web.HTTPBadRequest()
            return value
        path = quote(name, safe='')
        if request.path.endswith('/messages'):
            sig = q.get('sig', '')
            if len(sig) > 32768: raise web.HTTPBadRequest()
            path += '/messages'; params = dict(detail='1', since=number('since'), sig=sig)
        else:
            path += f'/seg/{number("i")}/{number("j")}'; params = dict(off=number('off'))
        try:
            if name.rsplit('@', 1)[1] not in await self.online(): raise ConnectionError()
            data = await self.get(path, **params)
            if 'error' in data: raise ConnectionError()
        except Exception:
            raise web.HTTPServiceUnavailable(text='Remote session unavailable') from None
        return web.json_response(data)

    async def pair(self, request):
        if request.content_type != 'application/json': raise web.HTTPUnsupportedMediaType()
        try: body = await request.json()
        except ValueError: body = None
        code = body.get('code') if isinstance(body, dict) else None
        if not isinstance(code, str) or not (len(code) == 9 and code.isascii() and code.isdigit()):
            return web.json_response({'error':'invalid_code'}, status=400)
        try:
            reply = await self._request('POST', 'pair', json={'code':code}, timeout=ClientTimeout(total=60))
        except Exception:
            reply = {}
        if isinstance(reply, dict) and reply.get('ok') is True:
            return web.json_response({'ok':True})
        error = reply.get('error') if isinstance(reply, dict) else None
        return web.json_response({'error': error if error in ('busy','pair_failed') else 'unavailable'}, status=409)

    async def models(self, request):
        name = request.query.get('name', '')
        if not valid_peer_name(name): raise web.HTTPBadRequest()
        row = (await self.inventory()).get(name)
        if row is None: raise web.HTTPNotFound()
        if 'llm' not in row['caps']: raise web.HTTPForbidden()
        try:
            reply = await self.get(f'{quote(name, safe="")}/llms')
        except Exception as exc:
            log.debug("Hub model lookup failed: %s", type(exc).__name__)
            raise web.HTTPServiceUnavailable(text='Remote models unavailable') from None
        items = reply.get('items') if isinstance(reply, dict) else None
        cur = reply.get('cur') if isinstance(reply, dict) else None
        if not isinstance(items, list) or not all(isinstance(item, str) for item in items) or type(cur) is not int:
            log.warning("Hub model lookup returned an invalid model list or index")
            raise web.HTTPServiceUnavailable(text='Remote models unavailable')
        return web.json_response({'items':items, 'cur':cur})

    async def control(self, request):
        op = request.path.rsplit('/', 1)[-1]
        if request.content_type != 'application/json': raise web.HTTPUnsupportedMediaType()
        try: body = await request.json()
        except ValueError: raise web.HTTPBadRequest() from None
        name = body.get('name') if isinstance(body, dict) else None
        if not valid_peer_name(name):
            raise web.HTTPBadRequest()
        payload = {}
        if op in ('put', 'intervene'):
            text = body.get('text')
            if not isinstance(text, str) or not text.strip() or len(text)>65536: raise web.HTTPBadRequest()
            payload = {'text':text}
            if op == 'put':
                key = body.get('ikey')
                if not isinstance(key, str) or not 1<=len(key)<=96: raise web.HTTPBadRequest()
                payload['ikey'] = key
        elif op == 'llm':
            no = body.get('no')
            if type(no) is not int or no < 0: raise web.HTTPBadRequest()
            payload = {'no':no}
        elif op == 'suggest':
            if 'loop' in body: payload = {'loop':body['loop']}
            elif body.get('mode') in ('off', 'fast', 'full'): payload = {'mode':body['mode']}
            else: raise web.HTTPBadRequest()
        elif op != 'abort': raise web.HTTPNotFound()
        row = (self.peers if op == 'put' and payload.get('text') == '/exit' else await self.inventory()).get(name)
        if row is None: return web.json_response({'error':'offline'}, status=409)
        if ('inject' if op == 'intervene' else op) not in row['caps']: return web.json_response({'error':'unsupported'}, status=403)
        if op == 'llm' and row.get('run'): return web.json_response({'error':'busy'}, status=409)
        try:
            reply = await self._request('POST', f'{quote(name, safe="")}/{op}', json=payload)
        except Exception:
            reply = None
        if not isinstance(reply, dict) or (not reply.get('ok') and not reply.get('error')):
            return web.json_response({'error':'delivery_unknown'}, status=502)
        if reply.get('error'):
            return web.json_response({'error':str(reply['error'])[:300]}, status=409)
        if op == 'llm':
            if type(reply.get('cur')) is not int or reply['cur'] != payload['no']:
                return web.json_response({'error':'delivery_unknown'}, status=502)
            return web.json_response({'ok':True, 'cur':reply['cur']})
        return web.json_response({'ok':True})


def install(app, root):
    view = RemoteDirectory(root)
    app.router.add_post('/remote-hub/pair', view.pair)
    app.router.add_post('/remote-hub/sessions', view.create_session)
    app.router.add_get('/remote-hub/sessions', view.directory)
    app.router.add_get('/remote-hub/messages', view.history)
    app.router.add_get('/remote-hub/step', view.history)
    app.router.add_get('/remote-hub/llms', view.models)
    for op in ('put', 'intervene', 'abort', 'llm', 'suggest'):
        app.router.add_post(f'/remote-hub/{op}', view.control)
