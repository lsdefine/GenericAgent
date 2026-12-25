"""One predictor per conversation. Only the caller can send a suggestion."""
import copy
import json
import logging
import threading

import llmcore
if __package__:
    from .btw_cmd import _build_wire, _snapshot_history
else:
    from btw_cmd import _build_wire, _snapshot_history


_INIT = """你先去 grep ../memory/L4_raw_sessions/all_histories.txt 看一批 [USER] 的 prompt，看看用户平时怎么跟 agent 说话的。
别光看单句，找几段连续的，特别是 agent 觉得自己做完了，用户接下来怎么说的。注意区分用户本人和自动任务、子 agent。
分析下用户到底在意什么，怎么做判断的，后面要你扮演这个用户。先了解，不用替他做事。"""

_PREDICT = """现在转换角色，你就是用户。好好看看前面用户是怎么说的，猜测用户的根本意图，分析 agent 到底达到了没有，别光听它自己说。
换你是这个用户，看完你下一句会怎么跟 agent 说？尽量仿照用户原来的口吻、用词、长短。不是让你给建议，也不要为了继续而继续。
最后一行只输出一条 JSON：{"next_prompt":"用户下一句原话"}，不要解释。没什么要说的、猜不准或需要用户本人授权就输出 {"next_prompt":""}。"""


def _extract(text):
    # Accept only a single final answer, not examples from tool output or thinking.
    if not text or not text.strip(): return ''
    try: result = json.loads(text.rstrip().rsplit('\n', 1)[-1])
    except ValueError: return ''
    if not isinstance(result, dict) or set(result) != {'next_prompt'}: return ''
    value = result['next_prompt']
    return value.strip() if isinstance(value, str) else ''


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


def _run(ag, model, prompt):
    if ag.llm_no != model: ag.next_llm(model)
    ag.llmclient.backend.reasoning_effort = 'low'
    out = ag.put_task(prompt, source='controller')
    ag.task_queue.put('stop')  # run one task on this worker; keep the GA, not an idle thread
    ag.run()
    while 'done' not in (item := out.get_nowait()): pass
    return (item.get('outputs') or [item['done']])[-1]


class Suggest:
    def __init__(self, agent):
        self.agent = agent
        self._controller = None
        self._serial = threading.Lock()
        self._job = None

    def warmup(self):
        """Start Full's one-time user study without blocking the UI."""
        self._start('full', None)

    def predict(self, mode, objective=''):
        if mode not in ('fast', 'full'): raise ValueError(mode)
        hint = f'用户的额外诉求：<objective>{objective}</objective>\n' if objective else ''
        self._start(mode, hint + _PREDICT)

    def cancel(self, *, keep_warmup=False):
        if keep_warmup and self.warming_up: return
        if self._job: self._job['cancelled'] = True
        self._job = None
        controller = self._controller
        if controller is not None: controller.abort()

    @property
    def warming_up(self):
        return self._job is not None and self._job['warmup']

    @property
    def pending(self):
        return self._job is not None

    def poll(self):
        """None while pending/idle, '' to abstain, otherwise one consumable suggestion."""
        job = self._job
        if not job or 'result' not in job: return None
        self._job = None
        if job['client'] is not self.agent.llmclient or job['turn'] is not self.agent._current_queue:
            return ''
        return job['result']

    def _start(self, mode, prompt):
        main = self.agent
        job = self._job = dict(client=main.llmclient, turn=main._current_queue, warmup=prompt is None)
        model = main.llm_no
        def stale(): return self._job is not job
        def work():
            llmcore.request_stats.set({})
            text = ''
            try:
                if stale(): return
                if mode == 'fast':
                    text = _fast(job['client'].backend, prompt, stale)
                else:
                    with self._serial:
                        if stale(): return
                        if self._controller is None:
                            from agentmain import GenericAgent
                            ag = GenericAgent()
                            ag.inc_out = True
                            ag.log_path = False
                            ag.verbose = False
                            if stale(): return
                            self._controller = ag
                            try:
                                _run(ag, model, _INIT)
                            except Exception:
                                self._controller = None
                                raise
                            if job.get('cancelled'):
                                self._controller = None
                                return
                        if prompt is not None and not stale():
                            read = f'读取 {main.log_path} 尾部，获取用户指令和 agent 最新输出。需要什么自己去找，只调查，不代替执行。\n'
                            text = _run(self._controller, model, read + prompt)
            except Exception:
                logging.exception('Suggestion failed (%s)', mode)
            finally:
                job['result'] = _extract(text) if prompt is not None else ''
        threading.Thread(target=work, name='suggest-' + mode, daemon=True).start()
