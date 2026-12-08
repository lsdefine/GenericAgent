"""Check desktop bridge pairing-code validation and forwarding offline."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from frontends.desktop.remote_hub import RemoteDirectory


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
