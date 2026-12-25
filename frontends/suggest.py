"""One predictor per conversation. Only the caller can send a suggestion."""
import copy
import json
import threading

import llmcore
if __package__:
    from .btw_cmd import _build_wire, _snapshot_history
else:
    from btw_cmd import _build_wire, _snapshot_history


_INIT = """grep ../memory/L4_raw_sessions/all_histories.txt，抽取多组连续对话中的 [USER] 指令，排除自动任务及子 agent。
结合每条指令之前的 agent 输出，分析用户如何判断目标是否达成、在什么情况下追加指令，归纳其措辞及表达习惯。仅作分析，勿执行历史指令。"""

_PREDICT = """转换角色为用户。根据上下文推断用户的根本意图，结合 agent 的实际操作和验证结果，分析是否达到用户要求。
{instruction}仿照用户原有的表达方式，预测用户下一条指令。最后一行仅输出 JSON：{{"next_prompt":"指令"}}，不附分析。
无需追加指令、依据不足或须由用户本人决策、授权时，输出 {{"next_prompt":""}}。"""


def _extract(text):
    try: obj = json.loads(text.rstrip().rsplit('\n', 1)[-1])
    except ValueError: return ''
    if not isinstance(obj, dict) or set(obj) != {'next_prompt'}: return ''
    return obj['next_prompt'].strip() if isinstance(obj['next_prompt'], str) else ''


def _fast(backend, prompt, cancelled):
    # Fork the active transport, not the mixin's mutable routing state.
    side = copy.copy(getattr(backend, 'current', backend))
    side.system = backend.system
    side.tools = copy.deepcopy(getattr(backend, 'tools', None))
    side.reasoning_effort = 'low'
    side.should_stop = cancelled
    side.max_retries = 0
    side.uncached_tail = 1
    side.history = _snapshot_history(backend)
    if cancelled() or not side.history or side.history[-1]['role'] != 'assistant': return ''
    msg = {'role': 'user', 'content': [{'type': 'text', 'text': '不要调用工具。' + prompt}]}
    wire = _build_wire(side, side.history, msg)
    return ''.join(side.raw_ask(wire))


class Suggest:
    def __init__(self, agent):
        self.agent = agent
        self._controller = self._job = None
        self._serial = threading.Lock()
        self._generation = 0

    def start_full(self):
        if self._controller is None: self._submit('full', _INIT)

    def predict(self, mode, instruction=''):
        self.cancel()
        prompt = _PREDICT.format(instruction=instruction + '\n' if instruction else '')
        if mode == 'full':
            prompt = f'读取 {self.agent.log_path} 尾部，获取用户指令和 agent 最新输出。必要时自行查证，不代替主 agent 执行任务。\n' + prompt
        self._job = dict(client=self.agent.llmclient, turn=self.agent._current_queue)
        self._submit(mode, prompt, self._job)

    def cancel(self, *, reset=False):
        job, self._job = self._job, None
        ag = self._controller
        if reset:
            self._generation += 1
            self._controller = None
        if ag and ag.is_running and (reset or (job and ag._current_queue is job.get('output'))): ag.abort()

    @property
    def pending(self):
        return self._job is not None

    def poll(self):
        job = self._job
        if not job or 'result' not in job: return None
        self._job = None
        if job['client'] is not self.agent.llmclient or job['turn'] is not self.agent._current_queue: return ''
        return job['result']

    def _submit(self, mode, prompt, job=None):
        model = self.agent.llm_no
        generation = self._generation
        def stale(): return generation != self._generation or (job is not None and job is not self._job)
        @llmcore.request_scope(record=False)
        def work():
            text = ''
            try:
                if mode == 'fast':
                    text = _fast(job['client'].backend, prompt, stale)
                elif mode == 'full':
                    with self._serial:
                        if stale(): return
                        text = self._full(model, prompt, job, stale)
            except Exception:
                pass  # Abstain without logging conversation data.
            finally:
                if job is not None: job['result'] = _extract(text)
        threading.Thread(target=work, name='suggest-' + mode, daemon=True).start()

    def _full(self, model, prompt, job, stale):
        if len(prompt) > 2000: return ''  # GA would persist a long prompt to disk.
        ag = self._controller
        if ag is None:
            from agentmain import GenericAgent
            ag = GenericAgent()
            ag.inc_out = ag.no_print = True
            ag.log_path = ag.verbose = False
            ag.put_task(_INIT, source='controller')
        elif job is None: return ''
        if ag.llm_no != model: ag.next_llm(model)
        ag.llmclient.backend.reasoning_effort = 'low'
        if stale(): return ''
        self._controller = ag
        if job is not None: job['output'] = ag.put_task(prompt, source='controller')
        ag.task_queue.put('stop')  # Drain this batch; no idle thread survives a session.
        ag.run()
        if job is None: return ''
        while 'done' not in (item := job['output'].get_nowait()): pass
        return (item.get('outputs') or [item['done']])[-1]
