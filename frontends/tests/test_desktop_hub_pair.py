"""Exercise the Desktop -> bridge -> authenticated Hub pairing contract offline."""
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from frontends.desktop.remote_hub import RemoteDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import hub_p2p
finally:
    sys.path.pop(0)


def req(code):
    return SimpleNamespace(content_type='application/json', json=AsyncMock(return_value={'code':code}))


class PairTests(unittest.IsolatedAsyncioTestCase):
    async def test_bridge_validates_before_forwarding(self):
        d = RemoteDirectory('.')
        d._request = AsyncMock(return_value={'ok':True})
        self.assertEqual((await d.pair(req('１２３４５６７８９'))).status, 400)
        d._request.assert_not_called()
        self.assertEqual((await d.pair(req('012345678'))).status, 200)
        self.assertEqual(d._request.await_args.kwargs['json'], {'code':'012345678'})

    async def test_pair_and_restore_without_replacing_primary(self):
        started = []
        async def run(group):
            started.append(group.room)
            await asyncio.Event().wait()
        entered, release = asyncio.Event(), asyncio.Event()
        async def connect(signal, code, rooms_file, **kwargs):
            hub_p2p.save_room(signal, 'secondary', path=rooms_file)
            if code == '000000000': raise ConnectionError('expired')
            entered.set(); await release.wait()
            return SimpleNamespace(close=AsyncMock())
        with tempfile.TemporaryDirectory() as tmp:
            rooms = Path(tmp) / 'rooms.json'
            signal = 'wss://example.invalid/ws'
            hub_p2p.save_room(signal, 'primary', name='ga-hub-phone', path=rooms)
            env = dict(GA_P2P_ROOMS=str(rooms), GA_P2P_NAME='ga-hub-phone', GA_P2P_SIGNAL=signal)
            with patch.dict(os.environ, env), patch.object(hub_p2p.Group, 'run', run), patch.object(hub_p2p, 'connect_code', connect):
                app = FastAPI(); state = hub_p2p.install(app, web_port=19737, here=tmp, token='test')
                claim = next(r.endpoint for r in app.routes if r.path == '/p2p/api/pair')
                async with state['lifespan'](app):
                    self.assertEqual((await claim(req('bad'))).status_code, 400)
                    self.assertEqual((await claim(req('000000000'))).status_code, 422)
                    self.assertFalse(rooms.with_name('rooms.json.desktop').exists())
                    pending = asyncio.create_task(claim(req('012345678')))
                    await asyncio.wait_for(entered.wait(), 1)
                    self.assertEqual((await claim(req('012345678'))).status_code, 409)
                    release.set(); self.assertEqual(await pending, {'ok':True})
                    await asyncio.sleep(0)
                    self.assertCountEqual(started, ['primary','secondary'])
                started.clear()
                async with state['lifespan'](app):
                    await asyncio.sleep(0)
                    self.assertCountEqual(started, ['primary','secondary'])
