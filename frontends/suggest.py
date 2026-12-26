import json, re, threading, llmcore
from plugins.hooks import register
if __package__: from .btw_cmd import side_ask
else: from btw_cmd import side_ask

_INIT = '先从记忆中**快速**抽样分析用户的指令风格和偏好（可参考 L4 的 all_histories.txt 中非自动任务的 [USER] 指令）。尽量简略、尽快以准备下个任务\n'

_FAST = """不调用任何工具。根据上下文推断用户的根本意图，结合你最近一条输出，分析是否达到用户要求。转换角色，站在用户的立场，用户接下来会对你说什么？
{instruction}仿照用户原有的表达方式，预测用户下一条指令。最后一行仅输出 JSON：{{"next_prompt":"指令"}}，不附分析。"""

_NEXT = """{instruction}结合此前归纳的用户偏好和表达习惯，预测用户下一句会对主 agent 说什么。最后一行仅输出 JSON：{{"next_prompt":"指令"}}，不附分析。"""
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
    if instruction: instruction += '\n'
    if ag is None:
        text = side_ask(agent.llmclient.backend, _FAST.format(instruction=instruction), after_reply=True,
                        reasoning_effort='low', max_retries=0, uncached_tail=1, should_stop=should_stop)
    else:
        context = _FULL.format(log_path=agent.log_path) if getattr(agent, 'all_outputs', None) else ''
        text = _ask(ag, agent.llm_no, context + _NEXT.format(instruction=instruction))
    # Some transports stream reasoning directly before the final JSON, without a newline.
    match = re.search(r'\{\s*"next_prompt"\s*:\s*("(?:[^"\\]|\\.)*")\s*\}\s*\Z', text)
    if not match: return ''
    try: return json.loads(match[1]).strip()
    except ValueError: return ''

def predict(agent):
    mode = getattr(agent, 'suggest_mode', 'off')
    if mode == 'off' or (mode == 'fast' and not getattr(agent, 'all_outputs', None)): return
    target = getattr(agent, '_loop', None) or agent  # Only Loop's own output may be auto-sent.
    q = getattr(agent, '_current_queue', None)  # Desktop's empty session has no GA yet.
    def stopped(): return hasattr(agent, 'task_queue') and (agent._current_queue is not q or not agent.task_queue.empty())
    target.suggestion = None
    def run():
        try:
            if mode == 'full' and not getattr(target, '_controller', None): target._controller = init_full()
            if stopped(): return
            text = suggest(agent, target._controller if mode == 'full' else None, getattr(target, 'instruction', ''), stopped)
        except Exception: text = ''
        if not stopped(): target.suggestion = text
    threading.Thread(target=run, daemon=True).start()

def set_mode(agent, mode):
    if mode == getattr(agent, 'suggest_mode', 'off'): return
    agent.suggest_mode, agent.suggestion = mode, ''
    if not getattr(agent, 'is_running', False): predict(agent)

@register('agent_before')
def _clear(ctx):
    agent = ctx['handler'].parent
    for target in (agent, getattr(agent, '_loop', None)):
        if target is None: continue
        target.suggestion = ''
        if ag := getattr(target, '_controller', None): ag.abort()

@register('agent_after')
def _done(ctx):
    agent = ctx['handler'].parent
    if ctx['exit_reason'].get('result') == 'CURRENT_TASK_DONE' and not agent.stop_sig: predict(agent)
