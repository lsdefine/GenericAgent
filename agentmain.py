import os, sys, threading, queue, time, json, re, random, locale, glob
os.environ.setdefault('GA_LANG', 'zh' if any(k in (locale.getlocale()[0] or '').lower() for k in ('zh', 'chinese')) else 'en')
if sys.stdout is None: sys.stdout = open(os.devnull, "w")
elif hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(errors='replace')
if sys.stderr is None: sys.stderr = open(os.devnull, "w")
elif hasattr(sys.stderr, 'reconfigure'): sys.stderr.reconfigure(errors='replace')
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from llmcore import mykeys_store, ToolClient, MixinSession, NativeToolClient, NativeClaudeSession, NativeOAISession, resolve_client
from agent_loop import agent_runner_loop
try:
    from plugins.hooks import discover_and_load; discover_and_load()
except Exception: pass
from ga import GenericAgentHandler, smart_format, get_global_memory, format_error, consume_file

script_dir = os.path.dirname(os.path.abspath(__file__))
BANNED_TOOLS = (['ask_user', 'start_long_term_update'] if '--no-user-tools' in sys.argv else [])
def load_tool_schema(suffix=''):
    global TOOLS_SCHEMA
    TS = open(os.path.join(script_dir, f'assets/tools_schema{suffix}.json'), 'r', encoding='utf-8').read()
    TOOLS_SCHEMA = json.loads(TS if os.name == 'nt' else TS.replace('powershell', 'bash'))
    TOOLS_SCHEMA = [t for t in TOOLS_SCHEMA if t.get('function', {}).get('name') not in BANNED_TOOLS]
load_tool_schema()

lang_suffix = '_en' if os.environ.get('GA_LANG', '') == 'en' else ''
mem_dir = os.path.join(script_dir, 'memory')
if not os.path.exists(mem_dir): os.makedirs(mem_dir)
mem_txt = os.path.join(mem_dir, 'global_mem.txt')
if not os.path.exists(mem_txt): open(mem_txt, 'w', encoding='utf-8').write('# [Global Memory - L2]\n')
mem_insight = os.path.join(mem_dir, 'global_mem_insight.txt')
if not os.path.exists(mem_insight):
    t = os.path.join(script_dir, f'assets/global_mem_insight_template{lang_suffix}.txt')
    open(mem_insight, 'w', encoding='utf-8').write(open(t, encoding='utf-8').read() if os.path.exists(t) else '')

def get_system_prompt():
    with open(os.path.join(script_dir, f'assets/sys_prompt{lang_suffix}.txt'), 'r', encoding='utf-8') as f: prompt = f.read()
    prompt += f"\nToday: {time.strftime('%Y-%m-%d %a')}\n"
    prompt += get_global_memory()
    return prompt

# SDK:
# agent = GenericAgent(); threading.Thread(target=agent.run, daemon=True).start()
# output1_queue = agent.put_task(prompt1)
# output2_queue = agent.put_task(prompt2)
class GenericAgent:
    def __init__(self):
        os.makedirs(os.path.join(script_dir, 'temp'), exist_ok=True)
        self.lock = threading.Lock()
        self._model_lock = threading.RLock()
        self.task_dir = None
        self.history = []; self.handler = None; self.all_outputs = []
        self.task_queue = queue.Queue() 
        self.updated = threading.Event()  # all_outputs changed; clear before reading
        self.is_running = False; self.stop_sig = False; self.llm_no = 0;
        # Last task identity for Suggest: its display queue or an opaque token.
        self._current_queue = None  
        self.inc_out = False; self.verbose = True
        self.peer_hint = True
        self.force_non_stream = False
        logid = f'{(time.time_ns() + random.randrange(1_000_000)) % 1_000_000:06d}'
        self.log_path = os.path.join(script_dir, f'temp/model_responses/model_responses_{logid}.txt')
        self.llmclient = None
        self.load_llm_sessions()
        self.extra_sys_prompts = []
        self.intervene = self.extrakeyinfo = None

    def load_llm_sessions(self):
        with self._model_lock:
            if self.is_running: return
            mykeys, updated_at = mykeys_store.snapshot()
            if hasattr(self, 'llmclients') and getattr(self, '_mykeys_updated_at', None) == updated_at: return
            try: oldhistory = self.llmclient.backend.history
            except: oldhistory = None
            try: oldkey = self._llm_config_keys[self.llm_no]
            except (AttributeError, IndexError): oldkey = None
            llm_sessions, config_keys = [], []
            for k, cfg in mykeys.items():
                if not any(x in k for x in ['api', 'config', 'cookie']): continue
                try:
                    if 'mixin' in k: llm_sessions += [{'mixin_cfg': cfg}]
                    elif c := resolve_client(k, cfg): llm_sessions += [c]
                    else: continue
                    config_keys.append(k)
                except: pass
            for i, s in enumerate(llm_sessions):
                if isinstance(s, dict) and 'mixin_cfg' in s:
                    try:
                        mixin = MixinSession(llm_sessions, s['mixin_cfg'])
                        if isinstance(mixin._sessions[0], (NativeClaudeSession, NativeOAISession)): llm_sessions[i] = NativeToolClient(mixin)
                        else: llm_sessions[i] = ToolClient(mixin)
                    except Exception as e: print(f'\n\n\n[ERROR] Failed to init MixinSession with cfg {s["mixin_cfg"]}: {e}!!!\n\n')
            self.llmclients, self._llm_config_keys = llm_sessions, config_keys
            if not self.llmclients:
                self.llmclient = None
                self._mykeys_updated_at = updated_at
                return
            if oldkey in config_keys: self.llm_no = config_keys.index(oldkey)
            self.llm_no %= len(self.llmclients)
            self.llmclient = self.llmclients[self.llm_no]
            if oldhistory: self.llmclient.backend.history = oldhistory
            self._mykeys_updated_at = updated_at
    
    def next_llm(self, n=-1):
        with self._model_lock:
            if self.is_running: return
            self.load_llm_sessions()
            if not self.llmclients: return
            self.llm_no = ((self.llm_no + 1) if n < 0 else n) % len(self.llmclients)
            lastc = self.llmclient
            self.llmclient = self.llmclients[self.llm_no]
            try: self.llmclient.backend.history = lastc.backend.history
            except: raise Exception('[ERROR] BAD Mixin config: Check your mykey.py')
            self.llmclient.last_tools = ''
            load_tool_schema()
    def list_llms(self): 
        with self._model_lock:
            self.load_llm_sessions()
            return [(i, self.get_llm_name(b), i == self.llm_no) for i, b in enumerate(self.llmclients)]
    def get_llm_name(self, b=None, model=False):
        b = self.llmclient if b is None else b
        if isinstance(b, dict): return 'BADCONFIG_MIXIN'
        if model: return b.backend.model.lower()
        return f"{type(b.backend).__name__.replace('Session', '')}/{b.backend.name}"
    def get_ctx_multiplier(self): return getattr(self.llmclient.backend, 'maxlen_multiplier', 1.0)

    def abort(self):
        if not self.is_running: return
        print('Abort current task...')
        self.stop_sig = True
        if self.handler is not None: self.handler.code_stop_signal.append(1)
        for sess in getattr(self.llmclient.backend, '_sessions', [self.llmclient.backend]):
            sess.should_stop = lambda: self.stop_sig  # live read; cleared by run()'s finally
            try:  # wake a recv() blocked in another thread (waiting headers OR reading stream). Verified on Windows:
                  # shutdown()/close() do NOT wake it (makefile refcount defers closesocket); _real_close() does
                import socket as _socket
                sock = sys.modules['llmcore']._INFLIGHT[sess._tid]  # socket registered at urllib3 request() time, before headers
                try: sock.shutdown(_socket.SHUT_RDWR)  # for non-Windows semantics
                except OSError: pass
                try: sock._real_close()  # CPython internal; bypasses refcount -> actual closesocket
                except AttributeError: sock.close()
            except Exception: pass
            try: sess.active_response.close()
            except Exception: pass
            
    def put_task(self, query, source="user", images=None, *, media=None, with_queue=True):
        """media: ordered text/media blocks. with_queue=False returns None; observe all_outputs instead."""
        display_queue = queue.Queue() if with_queue else None
        self.task_queue.put({"query": query, "source": source, "images": images or [],
                             "media": media or [], "output": display_queue})
        return display_queue

    # i know it is dangerous, but raw_query is dangerous enough it doesn't enlarge
    def _handle_slash_cmd(self, raw_query, display_queue):
        if not raw_query.startswith('/'): return raw_query
        if _sm := re.match(r'/session\.(\w+)=(.*)', raw_query.strip()):
            k, v = _sm.group(1), _sm.group(2)
            vfile = os.path.join(script_dir, 'temp', v)
            if os.path.isfile(vfile): v = open(vfile, encoding='utf-8').read().strip()
            try: v = json.loads(v)  # cover number parsing
            except (json.JSONDecodeError, ValueError): pass
            setattr(self.llmclient.backend, k, v)
            display_queue.put({'done': smart_format(f"✅ session.{k} = {repr(v)}", max_str_len=500), 'source': 'system'})
            return None
        if raw_query.strip() == '/resume':
            return r'帮我看看最近有哪些会话可以恢复。读model_responses/目录，按修改时间取最近10个文件，从每个文件里找最后一个<history>...</history>块，用一句话总结每个会话在聊什么，列表给我选。注意读文件后要把字面的\n替换成真换行才能正确匹配。'
        return raw_query

    def run(self):
        while True:
            task = self.task_queue.get()
            if isinstance(task, str): break
            raw_query, source, display_queue = task["query"], task["source"], task["output"]
            full_resp = ""; last_pos = 0; curr_turn = 0; turn_resps = []
            record = {"input": raw_query, "outputs": turn_resps, "source": source, "done": False}
            self.all_outputs.append(record)
            if len(self.all_outputs) > 10000: self.all_outputs = self.all_outputs[-5000:]
            try:
                with self._model_lock:
                    self.load_llm_sessions()
                    self.is_running = True; self._current_queue = display_queue or object()  # keep per-task identity for Suggest
                if raw_query.lstrip().startswith('/'):
                    reply = queue.SimpleQueue()  # slash hooks send their result via put()
                    raw_query = self._handle_slash_cmd(raw_query, reply)
                    while not reply.empty():
                        item = reply.get()
                        if 'done' in item: turn_resps.append(item['done'])
                        if display_queue: display_queue.put(item)
                    if raw_query is None:
                        record['done'] = True
                        continue
                if len(raw_query) > 2000:
                    task_file = os.path.join(script_dir, 'temp', f'user_prompt_{os.getpid()}_{time.time_ns()}.md')
                    with open(task_file, 'w', encoding='utf-8') as f: f.write(raw_query)
                    raw_query = f'Long user prompt saved to {task_file}. Read and execute.'
                self.updated.set()
                rquery = smart_format(raw_query.replace('\n', ' '), max_str_len=200)
                self.history.append(f"[{'AUTO' if source in ('loop', 'reflect', 'controller', 'host') else 'USER'}]: {rquery}")
                sys_prompt = get_system_prompt() + '\n'.join(self.extra_sys_prompts) + getattr(self.llmclient.backend, 'extra_sys_prompt', '')
                if self.peer_hint: sys_prompt += f"\n[Peer] 用户提及其他会话/后台任务状态时: temp/model_responses/ (只找近期修改的文件尾部)\n"
                handler = GenericAgentHandler(self, self.history, os.path.join(script_dir, 'temp'))
                if getattr(self, 'no_print', False): handler.print = lambda *a, **k: None
                if self.handler and 'key_info' in self.handler.working:
                    ki = re.sub(r'\n\[SYSTEM\] 此为.*?工作记忆[。\n]*', '', self.handler.working['key_info'])  # 去旧
                    handler.working['key_info'] = ki
                    handler.working['passed_sessions'] = ps = self.handler.working.get('passed_sessions', 0) + 1
                    if ps > 0: handler.working['key_info'] += f'\n[SYSTEM] 此为 {ps} 个对话前设置的key_info，若已在新任务，先更新或清除工作记忆。\n'
                self.handler = handler  # although new handler, the **full** history is in llmclient, so it is full history!
                self.llmclient.log_path = self.log_path
                if self.force_non_stream:
                    self.llmclient.backend.stream = False
                    self.llmclient.backend.read_timeout = max(self.llmclient.backend.read_timeout, 1200)
                initial = None
                if (task.get('images') or task.get('media')) and isinstance(self.llmclient, NativeToolClient):
                    from llmcore import media_block
                    initial = [{'type': 'text', 'text': raw_query}, *map(media_block, task.get('images', [])),
                               *task.get('media', [])]
                gen = agent_runner_loop(self.llmclient, sys_prompt, raw_query, handler, TOOLS_SCHEMA,
                                        max_turns=180, verbose=self.verbose, yield_info=True, initial_user_content=initial)
                for chunk in gen:
                    if consume_file(self.task_dir, '_stop'): self.abort() 
                    if self.stop_sig: break
                    if isinstance(chunk, dict) and 'turn' in chunk: 
                        curr_turn = chunk['turn']; turn_resps.append(''); continue
                    turn_resps[-1] += chunk
                    self.updated.set()
                    if not display_queue: continue
                    full_resp += chunk
                    if len(full_resp) - last_pos > 30 or 'LLM Running' in chunk:
                        display_queue.put({'next': full_resp[last_pos:] if self.inc_out else full_resp, 
                                           'source': source, 'turn': curr_turn, 'outputs': turn_resps[-2:]})
                        last_pos = len(full_resp)
                if display_queue and self.inc_out and last_pos < len(full_resp):
                    display_queue.put({'next': full_resp[last_pos:], 'source': source,
                                    'turn': curr_turn, 'outputs': turn_resps[-2:]})
                record["done"] = True
                if display_queue: display_queue.put({'done': full_resp, 'source': source, 'turn': curr_turn, 'outputs': turn_resps.copy()})
                self.history = handler.history_info
            except Exception as e:
                print("Backend Error:", error := format_error(e))
                record.update(error=error, done=True)
                if display_queue: display_queue.put({'done': full_resp + f'\n```\n{error}\n```', 'source': source, 'turn': curr_turn, 'outputs': turn_resps.copy()})
            finally:
                if self.stop_sig: print('User aborted the task.')
                if self.handler is not None: self.handler.code_stop_signal.append(1)
                with self._model_lock:
                    self.is_running = self.stop_sig = False  # keep _current_queue for final output retrieval
                    try: self.load_llm_sessions()
                    except Exception as e: print(f'[ERROR] Failed to reload models: {e}')
                self.task_queue.task_done()
                self.updated.set()

GeneraticAgent = GenericAgent

if __name__ == '__main__':
    import argparse
    from datetime import datetime
    parser = argparse.ArgumentParser()
    parser.add_argument('--task', metavar='IODIR', help='一次性任务模式，先看subagent.md')
    parser.add_argument('--func', metavar='PROMPT_FILE', help='纯函数模式：读prompt文件→结果写prompt.out.txt→退出')
    parser.add_argument('--reflect', metavar='SCRIPT', help='反射模式：加载监控脚本，check()触发时发任务')
    parser.add_argument('--input', help='prompt')
    parser.add_argument('--history', help='history json file')
    parser.add_argument('--llm_no', type=int, default=0)
    parser.add_argument('--verbose', action='store_true')
    parser.add_argument('--nobg', action='store_true')
    parser.add_argument('--nolog', action='store_true')
    parser.add_argument('--no-user-tools', action='store_true')
    args, _unknown = parser.parse_known_args()
    _extra_args = dict(zip([k.lstrip('-') for k in _unknown[::2]], _unknown[1::2])) if _unknown else {}

    if (args.func or args.task) and not args.nobg:
        import subprocess, platform
        cmd = [sys.executable, os.path.abspath(__file__)] + [a for a in sys.argv[1:]] + ['--nobg']
        if args.task:
            d = os.path.join(script_dir, f'temp/{args.task}'); os.makedirs(d, exist_ok=True)
            out = open(os.path.join(d, 'stdout.log'), 'w', encoding='utf-8')
            err = open(os.path.join(d, 'stderr.log'), 'w', encoding='utf-8')
        else: out, err = subprocess.DEVNULL, subprocess.DEVNULL
        p = subprocess.Popen(cmd, cwd=script_dir,
            creationflags=0x08000000 if platform.system() == 'Windows' else 0,
            stdout=out, stderr=err)
        print('PID:', p.pid); sys.exit(0)

    agent = GenericAgent()
    if args.nolog: agent.log_path = False
    agent.next_llm(args.llm_no)
    agent.verbose = args.verbose
    threading.Thread(target=agent.run, daemon=True).start()

    histfile = args.history
    if args.task:
        agent.task_dir = d = os.path.join(script_dir, f'temp/{args.task}'); nround = ''
        infile = os.path.join(d, 'input.txt'); outfile = f'{d}/output{nround}.txt'
        if args.input:
            os.makedirs(d, exist_ok=True)
            [os.remove(f) for f in glob.glob(os.path.join(d, 'output*.txt'))]
            with open(infile, 'w', encoding='utf-8') as f: f.write(args.input)
        histfile = histfile or os.path.join(d, '_history.json')
    elif args.func:
        infile = args.func; outfile = os.path.splitext(args.func)[0] + '.out.txt'

    if histfile and os.path.isfile(histfile): agent.llmclient.backend.history = json.loads(open(histfile, encoding='utf-8').read())

    if args.func or args.task:
        agent.peer_hint = False
        with open(infile, encoding='utf-8') as f: raw = f.read()
        while True:
            dq = agent.put_task(raw, source='func' if args.func else 'task')
            while 'done' not in (item := dq.get(timeout=2200)):
                if 'next' in item:
                    with open(outfile, 'w', encoding='utf-8') as f: f.write(item.get('next', ''))
            with open(outfile, 'w', encoding='utf-8') as f: f.write(item['done'] + '\n\n[ROUND END]\n')
            if not args.task: break
            consume_file(d, '_stop')  # 已经成功停下来了，避免打断下次reply
            for _ in range(300):  # 等reply.txt，10分钟超时
                time.sleep(2)
                if (raw := consume_file(d, 'reply.txt')): break
            else: break
            nround = nround + 1 if isinstance(nround, int) else 1
            outfile = f'{d}/output{nround}.txt'
    elif args.reflect:
        agent.peer_hint = False
        import importlib.util
        spec = importlib.util.spec_from_file_location('reflect_script', args.reflect)
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        if hasattr(mod, 'init'): mod.init(_extra_args)
        if (_ln := getattr(mod, 'LLM', None)): agent.next_llm(next((i for i, b in enumerate(agent.llmclients) if not isinstance(b, dict) and b.backend.name == _ln), agent.llm_no))
        _mt = os.path.getmtime(args.reflect)
        print(f'[Reflect] loaded {args.reflect}' + (f' args={_extra_args}' if _extra_args else ''))
        try:
            import frontends.hub as hub
            def _hub_put(t):
                if agent.is_running: return {'error': 'busy', 'code': 'busy'}
                agent.put_task(t, source='hub', with_queue=False)
            hub.connect(agent, f'reflect/{os.path.splitext(os.path.basename(args.reflect))[0]}', put_task=_hub_put)
        except Exception: pass
        while True:
            if os.path.getmtime(args.reflect) != _mt:
                try:
                    spec.loader.exec_module(mod); _mt = os.path.getmtime(args.reflect)
                    if hasattr(mod, 'init'): mod.init(_extra_args)
                    print('[Reflect] reloaded')
                except Exception as e: print(f'[Reflect] reload error: {e}')
            try: task = mod.check()
            except Exception as e: 
                print(f'[Reflect] check() error: {e}'); task = None
            if task and task == '/exit': break
            if task:
                print(f'[Reflect] triggered: {task[:80]}')
                dq = agent.put_task(task, source='reflect')
                try:
                    while 'done' not in (item := dq.get(timeout=2200)): pass
                    result = item['done']
                    print(result)
                except Exception as e:
                    if getattr(mod, 'ONCE', False): raise
                    print(f'[Reflect] drain error: {e}'); result = f'[ERROR] {e}'
                log_dir = os.path.join(script_dir, 'temp/reflect_logs'); os.makedirs(log_dir, exist_ok=True)
                script_name = os.path.splitext(os.path.basename(args.reflect))[0]
                open(os.path.join(log_dir, f'{script_name}_{datetime.now():%Y-%m-%d}.log'), 'a', encoding='utf-8').write(f'[{datetime.now():%m-%d %H:%M}]\n{result}\n\n')
                if (on_done := getattr(mod, 'on_done', None)):
                    try: on_done(result)
                    except Exception as e: print(f'[Reflect] on_done error: {e}')
                if getattr(mod, 'ONCE', False): print('[Reflect] ONCE=True, exiting.'); break
            time.sleep(getattr(mod, 'INTERVAL', 5))
    else:
        try: import readline
        except Exception: pass
        agent.inc_out = True
        if sys.stdout.isatty():
            try: model = agent.get_llm_name(model=True) or '?'
            except Exception: model = '?'
            try:
                sys.stdout.write(f'\x1b[92m✦\x1b[0m \x1b[1mGenericAgent\x1b[0m '
                                 f'\x1b[90m· cli · model:\x1b[0m {model}\n')
                sys.stdout.flush()
            except Exception: pass
        while True:
            q = input('> ').strip()
            if not q: continue
            try:
                dq = agent.put_task(q, source='user')
                while True:
                    item = dq.get()
                    if 'next' in item: print(item['next'], end='', flush=True)
                    if 'done' in item: print(); break
            except KeyboardInterrupt:
                agent.abort(); print('\n[Interrupted]')
