import json, re, threading, time, llmcore
from plugins.hooks import register
if __package__: from .btw_cmd import side_ask
else: from btw_cmd import side_ask

_INIT = '先从记忆中**快速**抽样分析用户的指令风格和偏好（可参考 L4 的 all_histories.txt 中非自动任务的 [USER] 指令）。尽量简略、尽快以准备下个任务\n'

_FAST = """不调用任何工具。根据上下文推断用户的根本意图，结合你最近一条输出，分析是否达到用户要求。转换角色，站在用户的立场，用户接下来会对你说什么？
{instruction}仿照用户原有的表达方式，预测用户下一条指令。最后一行仅输出 JSON：{{"next_prompt":"指令"{delay}}}，不附分析。"""

_NEXT = """{instruction}结合此前归纳的用户偏好和表达习惯，预测用户下一句会对主 agent 说什么。最后一行仅输出 JSON：{{"next_prompt":"指令"{delay}}}，不附分析。"""
_FULL = """读取 {log_path} 尾部，从第三方视角分析用户与主 agent 的对话。推断用户的根本意图，结合主 agent 的实际操作和最新输出，判断是否达到用户要求。必要时自行查证，不代替主 agent 执行任务。\n"""


@llmcore.silent()
def init_full():
    from agentmain import GenericAgent
    ag = GenericAgent()
    ag.inc_out = ag.no_print = True
    ag.log_path = ag.verbose = False
    return ag

def _ask(ag, model, prompt):
    if not ag.all_outputs: prompt = _INIT + prompt
    if len(prompt) > 2000: return ''  # GA persists long prompts to disk.
    if model is not None and ag.llm_no != model: ag.next_llm(model)
    ag.llmclient.backend.reasoning_effort = 'low'
    dq = ag.put_task(prompt, source='controller')
    ag.task_queue.put('stop')  # Drain queued work, without leaving a GA thread behind.
    ag.run()
    while 'done' not in (it := dq.get_nowait()): pass
    return (it.get('outputs') or [it['done']])[-1]

@llmcore.silent()
def suggest(agent, ag=None, instruction='', should_stop=None):
    args = dict(instruction=instruction + '\n' if instruction else '', delay=',"delay":0' if instruction else '')
    if ag is None:
        text = side_ask(agent.llmclient.backend, _FAST.format(**args), after_reply=True,
                        reasoning_effort='low', max_retries=0, uncached_tail=1, should_stop=should_stop)
    else:
        context = _FULL.format(log_path=agent.log_path) if getattr(agent, 'all_outputs', None) else ''
        text = _ask(ag, agent.llm_no, context + _NEXT.format(**args))
    # Some transports stream reasoning directly before the final JSON, without a newline.
    match = re.search(r'\{(?:[^{}"]|"(?:[^"\\]|\\.)*")*\}\s*\Z', text)
    if not match: return '', 0
    data = json.loads(match[0])
    delay = data.get('delay', 0) if instruction else 0
    if type(delay) is not int or not 0 <= delay <= threading.TIMEOUT_MAX: raise ValueError('Invalid delay')
    return data['next_prompt'].strip(), delay

def state(agent):
    state = dict(suggest_mode=getattr(agent, 'suggest_mode', 'off'), loop=getattr(agent, '_loop', None),
                 suggestion=getattr(agent, 'suggestion', ''))
    last = agent.all_outputs[-1] if state['loop'] and agent.all_outputs else {}
    if last.get('source') == 'loop' and not last.get('done', True): state['loop_prompt'] = last['input']
    elif pending := getattr(getattr(agent, '_prediction', None), 'pending', None):
        state['loop_until'], state['loop_prompt'] = pending
    return state

def control(agent, cmd):
    """Shared Desktop/Hub command: {mode} or {loop: objective | '' | null}."""
    try:
        if 'loop' in cmd: set_loop(agent, cmd['loop'])
        else: set_mode(agent, cmd.get('mode'))
    except ValueError as e: return {'error': str(e), 'code': 'badop'}
    return {'ok': 1, **state(agent)}

def set_loop(agent, objective=None):
    """None stops; '' continues the current task. Starting from Off defaults to Fast."""
    if objective is not None:
        if not isinstance(objective, str) or len(objective) > 65536: raise ValueError('Invalid Loop goal')
        if not hasattr(agent, 'task_queue'): raise ValueError('Loop requires a live agent')
        if not objective.strip() and not (agent.all_outputs or agent.task_queue.unfinished_tasks):
            raise ValueError('Enter a Loop goal first')
    _cancel(agent)
    agent._controller = agent._loop = None
    if objective is None: return
    if getattr(agent, 'suggest_mode', 'off') == 'off': agent.suggest_mode = 'fast'
    agent._loop = objective.strip() or '以当前对话中用户提出的目标为准'
    if agent.task_queue.unfinished_tasks: return
    if agent.all_outputs: predict(agent)
    else: agent.put_task(agent._loop, with_queue=False)

_LOOP = """用户的 loop 诉求：<objective>{}</objective>
判断主 agent 是否偷懒、是否真正达成诉求。复述目标或用简短指令督促其继续（将自动发送）。
如：别停，继续 / 这就叫最优？你优化到位了吗 / 看我要求，你达成了吗 / 你能不能看看记忆 / 把关键发现和阶段性成果落盘，然后继续
只允许催促，不评价任务，不宣告完成，不让 agent 停止。
默认立即催促（delay=0），需等待时填延迟秒数。"""

def predict(agent):
    mode, loop = getattr(agent, 'suggest_mode', 'off'), getattr(agent, '_loop', None)
    if mode == 'off' or (mode == 'fast' and not getattr(agent, 'all_outputs', None)): return
    q = getattr(agent, '_current_queue', None)  # Desktop's empty session has no GA yet.
    if old := getattr(agent, '_prediction', None): old.set()  # Interrupt a superseded wait.
    ticket = agent._prediction = threading.Event()
    instruction = _LOOP.format(loop) if loop else ''
    agent.suggestion = None
    def stopped():
        return agent._prediction is not ticket or (hasattr(agent, 'task_queue') and
            (agent._current_queue is not q or not agent.task_queue.empty() or agent.stop_sig))
    def run():
        try:
            ag = (getattr(agent, '_controller', None) or init_full()) if mode == 'full' else None
            if stopped(): return
            agent._controller = ag
            text, delay = suggest(agent, ag, instruction, stopped)
        except Exception: text = ''
        if stopped(): return
        if not loop: agent.suggestion = text
        elif not text or text.startswith('/') or '停止循环' in text: set_loop(agent)
        else:
            if delay: ticket.pending = (time.time() + delay, text)
            agent.suggestion = ''
            if delay and ticket.wait(delay): return
            ticket.pending = None
            if not stopped() and not getattr(agent, '_hub_inbox', None):
                agent.put_task(text, source='loop', with_queue=False)
    threading.Thread(target=run, daemon=True).start()

def set_mode(agent, mode):
    if mode not in ('off', 'fast', 'full'): raise ValueError('Invalid suggest mode')
    if mode == getattr(agent, 'suggest_mode', 'off'): return
    set_loop(agent)
    agent.suggest_mode = mode
    if not getattr(agent, 'is_running', False): predict(agent)

def _cancel(agent):
    if ticket := getattr(agent, '_prediction', None): ticket.set()
    agent._prediction, agent.suggestion = None, ''
    if ag := getattr(agent, '_controller', None): ag.abort()

@register('agent_before')
def _clear(ctx): _cancel(ctx['handler'].parent)

@register('agent_after')
def _done(ctx):
    agent = ctx['handler'].parent
    if ctx['exit_reason'].get('result') == 'CURRENT_TASK_DONE' and not agent.stop_sig: predict(agent)
    elif getattr(agent, '_loop', None): set_loop(agent)
