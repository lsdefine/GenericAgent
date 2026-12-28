"""Hub-owned hosting agent: supervises any Hub peer with stapp-equivalent loop prompts."""
import os, re, sys, queue, threading
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from frontends import hub

PROMPT = (
    "被托管会话 [{peer}] 的最新输出尾部：\n```\n{tail}\n```\n"
    "用户的 loop 诉求：<objective>{obj}</objective>\n"
    "判断该 agent 是否偷懒、是否真正完成诉求，用 <next_prompt></next_prompt> 输出要追加给它的指令：\n"
    "一般复述 objective，或不超过 10 字的**督促**，如：别停，继续 / 这就叫最优？你优化到位了吗 / "
    "看我要求，你达成了吗 / 你好好看清楚 / 你能不能再检查一下有没有遗漏 / 别敷衍我，继续做 / 还有没完成的地方，接着搞\n"
    "如果它停下来是等用户确认/需要人工决策，不要催它，也不要用<next_prompt>（或明确说明）。\n"
    "注意：不要替它干活，不要发长篇大论，不要说“任务已完成”之类催停的话，你只负责督促它继续。"
)

class HostSupervisor:
    def __init__(self, agent):
        self.agent, self.jobs, self.q, self.lk = agent, {}, queue.Queue(), threading.Lock()
        self.ep, self.active = 0, None
        threading.Thread(target=self._worker, daemon=True).start()

    def _tail(self, peer, limit=1400):
        m = hub.call(peer, 'messages', detail=1)
        tasks = m.get('tasks') or []
        if not tasks: return '(无输出)'
        t, parts = tasks[-1], []
        for s in (t.get('steps') or [])[-3:]:
            c = hub.call(peer, 'seg', i=t['i'], j=s['j']).get('content', '')
            if c: parts.append(c)
        txt = '\n---\n'.join(parts)
        return txt[-limit:] if txt else '(无输出)'

    def _unwatch(self, peer):
        try: hub.call(peer, 'watch', on=0)
        except Exception: pass

    def handle(self, c):
        act, peer = c.get('act'), c.get('peer')
        if act == 'list':
            with self.lk: return {k: {**v} for k, v in self.jobs.items()}
        if act == 'stop': return self.stop(peer)
        if act != 'start' or not peer or peer == 'host': return {'error': 'invalid peer', 'code': 'badop'}
        obj = (c.get('objective') or '').strip()
        if not obj: return {'error': 'objective required', 'code': 'badop'}
        with self.lk:
            self.ep += 1
            self.jobs[peer] = {'objective': obj, 'epoch': self.ep, 'rounds': 0}
            abort_now = self.active == peer
        if abort_now: self.agent.abort()
        w = hub.call(peer, 'watch', on=1)
        if not isinstance(w, dict) or w.get('error'):
            self.stop(peer, unwatch=False); return w if isinstance(w, dict) else {'error': 'offline', 'code': 'offline'}
        if not w.get('run'):
            r = hub.call(peer, 'put', text=obj, src='host')
            if isinstance(r, dict) and r.get('error') and r.get('code') != 'busy':
                self.stop(peer); return r
        return {'ok': 1, 'peer': peer, 'running': bool(w.get('run'))}

    def stop(self, peer, unwatch=True):
        with self.lk:
            existed = self.jobs.pop(peer, None) is not None
            abort_now = self.active == peer
        if abort_now: self.agent.abort()
        if existed and unwatch: threading.Thread(target=self._unwatch, args=(peer,), daemon=True).start()
        return {'ok': 1, 'stopped': existed}

    def on_ev(self, ev):
        topic, frm = ev.get('topic'), ev.get('from')
        if topic in ('user_act', 'gone'): self.stop(frm, unwatch=(topic != 'gone'))
        elif topic == 'idle':
            with self.lk: j = self.jobs.get(frm)
            if j: self.q.put((frm, j['epoch']))

    def _worker(self):
        while True:
            peer, ep = self.q.get()
            with self.lk:
                j = self.jobs.get(peer)
                if not j or j['epoch'] != ep: continue
                obj = j['objective']; self.active = peer
            try:
                tail = self._tail(peer)
                with self.lk:
                    if (self.jobs.get(peer) or {}).get('epoch') != ep: continue
                dq = self.agent.put_task(PROMPT.format(peer=peer, obj=obj, tail=tail), source='host')
                while 'done' not in (it := dq.get()): pass
                with self.lk:
                    j = self.jobs.get(peer)
                    if not j or j['epoch'] != ep: continue
                ms = re.findall(r'<next_prompt>(.*?)</next_prompt>', it['done'] or '', re.S)
                nxt = ms[-1].strip() if ms else ''
                if nxt and '停止循环' not in nxt:
                    r = hub.call(peer, 'put', text=nxt, src='host')
                    if isinstance(r, dict) and r.get('error') and r.get('code') != 'busy': self.stop(peer)
                    else:
                        with self.lk:
                            if (self.jobs.get(peer) or {}).get('epoch') == ep: self.jobs[peer]['rounds'] += 1
                else:
                    self.stop(peer)
            except Exception: pass
            finally:
                with self.lk:
                    if self.active == peer: self.active = None

def main():
    from agentmain import GenericAgent
    agent = GenericAgent()
    agent.verbose = False
    sup = HostSupervisor(agent)
    def put(text):
        if text == '/exit': return lambda: (agent.abort(), agent.task_queue.put('exit'))
        if agent.is_running: return {'error': 'busy', 'code': 'busy'}
        agent.put_task(text, source='hub', with_queue=False)
    client = hub.connect(agent, 'host', put_task=put, on_ev=sup.on_ev,
                         sub=['idle', 'user_act', 'gone'], fixed=True, extra_ops={'host': sup.handle})
    agent.run()
    client.close()

if __name__ == '__main__': main()
