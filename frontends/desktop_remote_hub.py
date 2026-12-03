"""Read-only Desktop view of existing HubUnion links. Never starts/pairs a hub."""
import hashlib
import os
import socket
from pathlib import Path
from urllib.parse import quote

from aiohttp import ClientSession, ClientTimeout, web


class RemoteDirectory:
    def __init__(self, root):
        self.root = Path(root)
        self.port = int(os.getenv('GA_HUB_WEB_PORT') or int(os.getenv('GA_HUB_PORT', '19736')) + 1)
        self.me = os.getenv('GA_P2P_MEMBER', f'{socket.gethostname()}-{self.port}')
        self.scope = hashlib.sha256(f'{self.root.resolve()}:{self.port}:{self.me}'.encode()).hexdigest()[:24]
        self.names = set()
        self.rows, self.psig = [], ''

    async def get(self, path, **params):
        # Same local credential contract as hub.call(); do not send the token through the renderer.
        token = os.getenv('GA_HUB_TOKEN') or (self.root / 'temp' / '.hub_token').read_text().strip()
        async with ClientSession(timeout=ClientTimeout(total=26), cookies={'ga_hub_t': token}) as client:
            async with client.get(f'http://127.0.0.1:{self.port}/p2p/api/{path}', params=params,
                                  allow_redirects=False) as res:
                if res.status != 200:
                    raise ConnectionError('Hub unavailable')
                return await res.json(content_type=None)

    async def online(self):
        data = await self.get('hubs')
        return set(data) - {self.me} if isinstance(data, list) else set()

    async def directory(self, request):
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
        rows = {}
        for row in self.rows:
            name = row['name']; base, sep, hub = name.rpartition('@')
            if sep and base and hub == row.get('hub') and hub in hubs and 'get' in row.get('caps', []) and not (base == 'd.new' or base.startswith('d.new-')):
                rows[name] = {k: row.get(k) for k in ('name', 'hub', 'title', 'run')}
        self.names = set(rows)
        return web.json_response({'scope': self.scope, 'rows': list(rows.values())})

    async def history(self, request):
        q = request.query
        name = q.get('name', '')
        if name not in self.names or any(c in name for c in '/\\?#%'):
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


def install(app, root):
    view = RemoteDirectory(root)
    app.router.add_get('/remote-hub/sessions', view.directory)
    app.router.add_get('/remote-hub/messages', view.history)
    app.router.add_get('/remote-hub/step', view.history)
