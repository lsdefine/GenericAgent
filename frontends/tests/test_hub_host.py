"""E2E tests for Hub hosting primitives (watch/idle/user_act/gone) and hub_host.HostSupervisor."""
import json, os, queue, socket, subprocess, sys, threading, time
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from frontends import hub, hub_host

def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); return s.getsockname()[1]

def _wait(fn, timeout=8.0, step=0.05):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = fn()
        if v: return v
        time.sleep(step)
    return None

class FakeAgent:
    """Minimal GA-like agent supporting both direct put_task and stapp-style _hub_inbox."""
    def __init__(self, reply_fn=None, work_time=0.08, inbox_mode=False):
        self.is_running, self.all_outputs, self.intervene, self.extrakeyinfo = False, [], None, None
        self.reply_fn, self.work_time, self.inbox_mode = reply_fn or (lambda q: f'echo:{q}'), work_time, inbox_mode
        self.received, self.aborted, self._stop, self._hub_inbox = [], 0, threading.Event(), []
        if inbox_mode:
            threading.Thread(target=self._pump_inbox, daemon=True).start()

    def _pump_inbox(self):
        while not self._stop.is_set():
            if not self.is_running and self._hub_inbox:
                self.put_task(self._hub_inbox.pop(0), source='ui')
            time.sleep(0.03)

    def put_task(self, q, source='user'):
        dq = queue.Queue()
        self.received.append((q, source))
        def run():
            self.is_running = True
            self.all_outputs.append({'input': q, 'outputs': ['working...']})
            time.sleep(self.work_time)
            res = self.reply_fn(q)
            self.all_outputs[-1]['outputs'].append(res)
            self.is_running = False
            dq.put({'done': res})
        threading.Thread(target=run, daemon=True).start()
        return dq

    def abort(self):
        self.aborted += 1; self.is_running = False

    def close(self): self._stop.set()

@pytest.fixture
def live_hub(monkeypatch):
    bp, wp, tok = _free_port(), _free_port(), 'test-host-token'
    env = {**os.environ, 'GA_HUB_PORT': str(bp), 'GA_HUB_WEB_PORT': str(wp),
           'GA_HUB_TOKEN': tok, 'GA_HUB': f'ws://127.0.0.1:{bp}/ws'}
    p = subprocess.Popen([sys.executable, os.path.join(ROOT, 'frontends', 'hub.py')],
                         cwd=os.path.join(ROOT, 'frontends'), env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    monkeypatch.setattr(hub, 'PORT', bp)
    monkeypatch.setattr(hub, 'WEB_PORT', wp)
    monkeypatch.setattr(hub, 'URL', f'ws://127.0.0.1:{bp}/ws')
    monkeypatch.setenv('GA_HUB_TOKEN', tok)
    assert _wait(lambda: socket.socket().connect_ex(('127.0.0.1', wp)) == 0, 10.0)
    try: yield bp, wp, tok
    finally:
        try:
            if 'host' in _pnames(): hub.call('host', 'put', text='/exit')
        except Exception: pass
        p.terminate()
        try: p.wait(timeout=3)
        except Exception: p.kill()

def _pnames():
    return {p['name'] for p in (hub.peers() or []) if isinstance(p, dict)}

def _mount_fake_host(replies, work_time=0.05):
    it = iter(replies)
    host_agent = FakeAgent(reply_fn=lambda q: next(it, '停止，等待人工确认'), work_time=work_time)
    sup = hub_host.HostSupervisor(host_agent)
    def hput(text):
        if host_agent.is_running: return {'error': 'busy', 'code': 'busy'}
        host_agent.put_task(text, source='hub')
    hc = hub.connect(host_agent, 'host', put_task=hput, on_ev=sup.on_ev,
                     sub=['idle', 'user_act', 'gone'], fixed=True, extra_ops={'host': sup.handle})
    assert _wait(lambda: 'host' in _pnames())
    return host_agent, sup, hc

def test_watch_on_demand_and_hosting_loop(live_hub):
    host_agent, sup, hc = _mount_fake_host([
        '<next_prompt>别停，继续优化</next_prompt>',
        '看起来已经需要用户确认了，不再催促',
    ])
    peer_agent = FakeAgent(work_time=0.1, inbox_mode=True)
    pc = hub.connect(peer_agent, 'worker', fixed=True)
    try:
        assert _wait(lambda: 'worker' in _pnames())
        assert pc._wt is None  # zero polling when not hosted

        r = hub.call('worker', 'host', objective='把指标做到99%')
        assert r.get('ok') == 1 and r.get('running') is False
        assert _wait(lambda: pc._wt is not None and not pc._wt.done())

        # Expect: round 0 initial objective -> idle -> round 1 '别停，继续优化' -> idle -> no tag -> auto-stop
        assert _wait(lambda: len(peer_agent.received) >= 2 and 'worker' not in hub.call(op='hosts'), 10.0)
        assert [q for q, _ in peer_agent.received] == ['把指标做到99%', '别停，继续优化']
        assert _wait(lambda: pc._wt is None)  # watch stopped after unhost
        assert len(host_agent.received) == 2
    finally:
        pc.close(); peer_agent.close(); hc.close(); host_agent.close()

def test_user_preempt_all_paths_and_epoch_guard(live_hub):
    # Slow host reply so user preempt arrives while host is thinking (tests abort + epoch guard)
    host_agent, sup, hc = _mount_fake_host(['<next_prompt>迟到的催促</next_prompt>'] * 5, work_time=0.5)
    peer_agent = FakeAgent(work_time=0.05, inbox_mode=True)
    pc = hub.connect(peer_agent, 'w2', fixed=True)
    try:
        assert _wait(lambda: 'w2' in _pnames())
        # Path 1: local put_task preempts while host is mid-decision
        assert hub.call('w2', 'host', objective='任务A').get('ok') == 1
        assert _wait(lambda: sup.active == 'w2', 5.0)
        peer_agent.put_task('我来接管')
        assert _wait(lambda: 'w2' not in hub.call(op='hosts'), 4.0)
        assert host_agent.aborted >= 1
        time.sleep(0.7)  # wait past slow host completion
        assert all(q != '迟到的催促' for q, _ in peer_agent.received)

        # Path 2: local abort preempts
        assert hub.call('w2', 'host', objective='任务B').get('ok') == 1
        assert 'w2' in hub.call(op='hosts')
        peer_agent.abort()
        assert _wait(lambda: 'w2' not in hub.call(op='hosts'), 4.0)

        # Path 3: remote /put without src='host' preempts
        assert hub.call('w2', 'host', objective='任务C').get('ok') == 1
        assert _wait(lambda: not peer_agent.is_running, 4.0)
        hub.call('w2', 'put', text='远端用户插话')
        assert _wait(lambda: 'w2' not in hub.call(op='hosts'), 4.0)

        # Path 4: remote /abort preempts
        assert hub.call('w2', 'host', objective='任务D').get('ok') == 1
        hub.call('w2', 'abort')
        assert _wait(lambda: 'w2' not in hub.call(op='hosts'), 4.0)
    finally:
        pc.close(); peer_agent.close(); hc.close(); host_agent.close()

def test_running_takeover_and_peer_gone(live_hub):
    host_agent, sup, hc = _mount_fake_host(['<next_prompt>继续</next_prompt>', '<next_prompt>停止循环</next_prompt>'])
    peer_agent = FakeAgent(work_time=0.6, inbox_mode=True)
    pc = hub.connect(peer_agent, 'w3', fixed=True)
    try:
        assert _wait(lambda: 'w3' in _pnames())
        peer_agent.put_task('已在运行的任务')
        assert _wait(lambda: peer_agent.is_running)

        r = hub.call('w3', 'host', objective='盯紧它')
        assert r.get('ok') == 1 and r.get('running') is True
        # Must NOT inject objective while busy; waits for idle then sends '继续', then stops on '停止循环'
        assert _wait(lambda: 'w3' not in hub.call(op='hosts'), 8.0)
        assert [q for q, _ in peer_agent.received] == ['已在运行的任务', '继续']

        # Re-host then disconnect peer -> gone clears job
        assert hub.call('w3', 'host', objective='再盯').get('ok') == 1
        assert 'w3' in hub.call(op='hosts')
        pc.close()
        assert _wait(lambda: 'w3' not in hub.call(op='hosts'), 4.0)
    finally:
        pc.close(); peer_agent.close(); hc.close(); host_agent.close()

def test_lazy_spawn_real_hub_host(live_hub):
    peer_agent = FakeAgent(work_time=5.0, inbox_mode=True)
    pc = hub.connect(peer_agent, 'w_lazy', fixed=True)
    try:
        assert _wait(lambda: 'w_lazy' in _pnames())
        assert 'host' not in _pnames()
        peer_agent.put_task('长任务占位')  # keep busy so real host doesn't need to call LLM
        assert _wait(lambda: peer_agent.is_running)
        r = hub.call('w_lazy', 'host', objective='懒启动测试')
        assert r.get('ok') == 1 and r.get('running') is True
        assert 'host' in _pnames()
        assert 'w_lazy' in hub.call(op='hosts')
        assert hub.call('w_lazy', 'unhost').get('ok') == 1
        assert 'w_lazy' not in hub.call(op='hosts')
    finally:
        pc.close(); peer_agent.close()
