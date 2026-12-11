"""Read-only Hub directory contract; no live services or credentials required."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiohttp import web
from frontends.desktop.remote_hub import RemoteDirectory


class RemoteHubTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_unique_online_get_sessions(self):
        d = RemoteDirectory('.')
        d.me = 'local'
        row = lambda name, hub, caps: dict(name=name, hub=hub, caps=caps, title='same')
        a = row('d.0@A', 'A', ['get'])
        rows = [a, a, row('d.0@B','B',['get']), row('d.0@local','local',['get']),
                row('d.new@A','A',['get']), row('d.new-2@B','B',['get']),
                row('notice@B','B',['put']), row('d.1@lost','lost',['get'])]
        d.get = AsyncMock(side_effect=[['local','A','B'], {'rows':rows,'psig':'p'}, ['B'], {'same':1}, []])
        async def names():
            return [r['name'] for r in json.loads((await d.directory(None)).text)['rows']]
        self.assertEqual(await names(), ['d.0@A','d.0@B'])
        self.assertEqual(await names(), ['d.0@B'])
        self.assertEqual(await names(), [])
        self.assertEqual(d.get.await_count, 5)  # empty hub list skips remote inventory

    async def test_empty_online_hub_can_create_a_session(self):
        d = RemoteDirectory('.')
        d.get = AsyncMock(side_effect=[['A', 'B', d.me], {'rows': [], 'psig':'p'}, ['A', 'B'], ['A', 'B'], ['B']])
        directory = json.loads((await d.directory(None)).text)
        self.assertEqual((directory['hubs'], directory['rows']), (['A','B'], []))
        req = SimpleNamespace(content_type='application/json', json=AsyncMock(return_value={'hub':'A'}))
        d._request = AsyncMock(return_value={'ok':1, 'name':'phone-12@A', 'hub':'A'})
        self.assertEqual(json.loads((await d.create_session(req)).text), {'ok':True, 'name':'phone-12@A'})
        d._request.assert_awaited_once_with('POST','sessions',json={'hub':'A'})
        d._request.return_value = {'ok':1, 'name':'phone-12@B', 'hub':'B'}
        self.assertEqual((await d.create_session(req)).status, 502)
        self.assertEqual((await d.create_session(req)).status, 409)
        req.json.return_value = {'hub': d.me}
        with self.assertRaises(web.HTTPBadRequest): await d.create_session(req)
        self.assertEqual(d._request.await_count, 2)

    async def test_history_never_uses_local_or_missing_peer(self):
        d = RemoteDirectory('.')
        d.names = {'d.0@A'}
        d.get = AsyncMock(side_effect=[['B'], ['A'], {'off':2,'n':3,'content':'!'}])
        req = SimpleNamespace(query={'name':'d.0'}, path='/remote-hub/step')
        with self.assertRaises(web.HTTPNotFound): await d.history(req)
        req.query.update(name='d.0@A', i='0', j='1', off='2')
        with self.assertRaises(web.HTTPServiceUnavailable): await d.history(req)
        self.assertEqual(json.loads((await d.history(req)).text)['content'], '!')
        d.get.assert_awaited_with('d.0%40A/seg/0/1', off='2')
    async def test_control_targets_capable_remote_and_sends_once(self):
        d = RemoteDirectory('.')
        name = 'd.0@A'
        d.inventory = AsyncMock(return_value={name:{'caps':['put','abort']}})
        d._request = AsyncMock(return_value={'ok':1})
        body = {'name':name,'text':'test','ikey':'ik1','src':'host'}
        req = SimpleNamespace(content_type='application/json', path='/remote-hub/put', json=AsyncMock(return_value=body))
        self.assertEqual((await d.control(req)).status,200)
        d._request.assert_awaited_once_with('POST','d.0%40A/put',json={'text':'test','ikey':'ik1'})
        req.path = '/remote-hub/abort'
        self.assertEqual((await d.control(req)).status,200)
        d._request.assert_awaited_with('POST','d.0%40A/abort',json={})
        d.inventory.return_value[name]['caps'] = ['get']
        self.assertEqual((await d.control(req)).status,403)
        d.inventory.return_value = {}
        self.assertEqual((await d.control(req)).status,409)
        self.assertEqual(d._request.await_count,2)
    async def test_model_list_and_switch_are_remote_scoped(self):
        d = RemoteDirectory('.')
        n = 'd.0@B'
        d.inventory = AsyncMock(return_value={n:{'caps':['llm'], 'run':False}})
        d.get = AsyncMock(return_value={'items':['A','B'], 'cur':0})
        self.assertEqual(json.loads((await d.models(SimpleNamespace(query={'name':n}))).text)['cur'], 0)
        d.get.assert_awaited_once_with('d.0%40B/llms')
        body={'name':n,'no':1}; req=SimpleNamespace(path='/remote-hub/llm',content_type='application/json',json=AsyncMock(return_value=body))
        d._request=AsyncMock(return_value={'ok':1,'cur':1})
        self.assertEqual(json.loads((await d.control(req)).text), {'ok':True,'cur':1})
        d._request.assert_awaited_once_with('POST','d.0%40B/llm',json={'no':1})
        d._request.return_value={'ok':1, 'cur':0}
        self.assertEqual((await d.control(req)).status,502)
        d.inventory.return_value[n]['run']=True
        self.assertEqual((await d.control(req)).status,409)
        d.inventory.return_value[n]['caps']=[]
        self.assertEqual((await d.control(req)).status,403)
        body['name']='d.0@A'
        self.assertEqual((await d.control(req)).status,409)
        body['no']=True
        with self.assertRaises(web.HTTPBadRequest): await d.control(req)
        self.assertEqual(d._request.await_count,2)

    async def test_model_failures_share_response_not_diagnostic(self):
        d = RemoteDirectory('.')
        req = SimpleNamespace(query={'name': 'd.0@B'})
        d.inventory = AsyncMock(return_value={'d.0@B': {'caps': ['llm']}})
        for upstream, diagnostic in [(AsyncMock(side_effect=TimeoutError), 'TimeoutError'),
                                     (AsyncMock(return_value={}), 'invalid model list')]:
            d.get = upstream
            with self.assertLogs('frontends.desktop.remote_hub', level='DEBUG') as logs:
                with self.assertRaises(web.HTTPServiceUnavailable) as error:
                    await d.models(req)
            self.assertEqual(error.exception.text, 'Remote models unavailable')
            self.assertIn(diagnostic, logs.output[0])
