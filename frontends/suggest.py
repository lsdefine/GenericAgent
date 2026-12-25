"""One predictor per conversation. Only the caller can send a suggestion."""
import copy
import re
import threading

import llmcore
if __package__:
    from .btw_cmd import _build_wire, _snapshot_history
else:
    from btw_cmd import _build_wire, _snapshot_history


_INIT = """grep ../memory/L4_raw_sessions/all_histories.txt，抽取多组连续对话中的 [USER] 指令，排除自动任务及子 agent。
结合每条指令之前的 agent 输出，分析用户如何判断目标是否达成、在什么情况下追加指令，归纳其措辞及表达习惯。仅作分析，勿执行历史指令。"""

_PREDICT = """转换角色为用户。根据上下文推断用户的根本意图，结合 agent 的实际操作和验证结果，分析是否达到用户要求。
{instruction}仿照用户原有的表达方式，预测用户下一条指令。仅输出 <next_prompt>指令</next_prompt>，不附分析。
无需追加指令、依据不足或须由用户本人决策、授权时，输出 <next_prompt></next_prompt>。"""


def _extract(text):
    # Only consume one final tag, never a tool example or multiple alternatives.
    if not text or text.count('<next_prompt>') != 1 or text.count('</next_prompt>') != 1: return ''
    match = re.search(r'(?m)^ *<next_prompt>(.*?)</next_prompt>\s*\Z', text, re.S)
    return match[1].strip() if match else ''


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

    def predict(self, mode, instruction=''):
        if mode not in ('fast', 'full'): raise ValueError(mode)
        self._start(mode, _PREDICT.format(instruction=instruction.strip() + '\n' if instruction else ''))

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
        @llmcore.request_scope(record=False)
        def work():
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
                            ag.no_print = True
                            ag.final_xml_tag = 'next_prompt'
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
                            read = f'读取 {main.log_path} 尾部，获取用户指令和 agent 最新输出。必要时自行查证，不代替主 agent 执行任务。\n'
                            text = _run(self._controller, model, read + prompt)
            except Exception:
                # A failed prediction is an abstention; never log conversation data.
                text = ''
            finally:
                job['result'] = _extract(text) if prompt is not None else ''
        threading.Thread(target=work, name='suggest-' + mode, daemon=True).start()
