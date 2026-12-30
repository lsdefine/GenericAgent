// Trusted project UI, loaded directly by Desktop. No frontend build required.
function formatAge(dateVal) {
  if (!dateVal) return "";
  const ts = typeof dateVal === "number" ? dateVal * 1e3 : new Date(dateVal).getTime();
  const diff = Date.now() - ts;
  const minutes = Math.floor(diff / 6e4);
  if (minutes < 1) return "now";
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h`;
  const days = Math.floor(hours / 24);
  return `${days}d`;
}
function SessionRow({ runtime, actions, t, session, isActive, isWorking, onClick }) {
  const { h, Fragment, useState, useRef, useEffect, Dropdown, Modal, Codicon } = runtime;
  const [menuOpen, setMenuOpen] = useState(false);
  const [renameValue, setRenameValue] = useState(null);
  const renaming = renameValue !== null, inputRef = useRef(null);
  useEffect(() => {
    if (renaming) { inputRef.current?.focus(); inputRef.current?.select(); }
  }, [renaming]);
  function confirmRename() {
    const title = renameValue.trim();
    if (title && title !== session.title) actions.renameSession(session.id, title);
    setRenameValue(null);
  }
  function renameKey(e) {
    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
    if (e.key !== 'Enter' && e.key !== 'Escape') return;
    e.preventDefault();
    if (e.key === 'Enter') confirmRename(); else setRenameValue(null);
  }
  function item(icon, label, act) {
    return h(Dropdown.Item, {onClick: () => { setMenuOpen(false); act(); }},
      h(Codicon, {name:icon, size:'0.875rem'}), h('span', null, t(label)));
  }
  const menu = h(Dropdown.Menu, {className:'ga-session-menu'},
    item('edit', 'session.rename', () => setRenameValue(session.title || '')),
    item('pin', session.pinned ? 'session.unpin' : 'session.pin', () =>
      setTimeout(() => actions.pinSession(session.id, !session.pinned), 0)));
  const confirmClose = () => Modal.confirm({
    title:t('session.delete'), content:t('session.deleteConfirm'), okType:'danger',
    onOk:() => actions.deleteSession(session.id)
  });
  return h(
    "div",
    {
      className: `ga-session-item${isActive ? " active" : ""}${session.loaded === false ? " unloaded" : ""}`,
      style: session.loaded === false ? { color: "var(--semi-color-text-2)", opacity: 0.55 } : void 0,
      title: session.loaded === false ? "\u672A\u52A0\u8F7D \xB7 \u70B9\u51FB\u6062\u590D" : void 0,
      onClick: renaming || menuOpen ? void 0 : onClick
    },
    h("span", { className: "ga-session-content" }, h("span", { className: `ga-status-dot${isWorking ? " working" : ""}` }), renaming ? h(
      "input",
      {
        ref: inputRef,
        className: "ga-session-rename-input",
        value: renameValue,
        onChange: (e) => setRenameValue(e.target.value),
        onKeyDown: renameKey,
        onBlur: confirmRename,
        onClick: (e) => e.stopPropagation()
      }
    ) : h("span", { className: "ga-session-title" }, session.title || "Untitled")),
    !renaming && h(Fragment, null, session.pinned && h("span", { className: "ga-session-pin-icon" }, h(Codicon, { name: "pinned", size: "0.875rem" })), h("span", { className: "ga-session-age" }, formatAge(session.updatedAt)), h(
      "span",
      {
        className: `ga-session-actions${menuOpen ? " menu-open" : ""}`,
        onClick: (e) => e.stopPropagation(),
        onMouseDown: (e) => e.stopPropagation()
      },
      h(Dropdown, { trigger:'click', position:'bottomRight', visible:menuOpen, onVisibleChange:setMenuOpen, render:menu },
        h('button', { type:'button', className:'ga-session-actions-btn', 'aria-label':'Session actions' },
          h(Codicon, { name:'kebab-vertical', size:'0.875rem' }))),
      h('button', { type:'button', className:'ga-session-actions-btn', title:t('session.delete'),
        'aria-label':t('session.delete'), onClick:confirmClose }, '×')
    ))
  );
}
function SessionSectionHeader({ runtime, label, count, open, onToggle, onAction }) {
  const { h, Codicon } = runtime;
  function handleAction(e) {
    e.stopPropagation();
    onAction?.();
  }
  return h("div", { className: "ga-section-header", onClick: () => onToggle(!open) }, h("span", { className: "ga-section-dot" }), h("span", { className: "ga-section-label" }, label), h("span", { className: "ga-section-count" }, count), h("span", { className: `ga-section-chevron${open ? " open" : ""}` }, h(Codicon, { name: "chevron-right", size: "0.625rem" })), onAction && h("button", { type: "button", className: "ga-section-action", onClick: handleAction }, h(Codicon, { name: "add", size: "0.75rem" })));
}
const NAV_ITEMS = [
  ['chat','comment'], ['services','symbol-misc'], ['collab','robot'], ['token','graph']
];
const apiVersion = 1;
// Directory polling never loads message or step bodies. Controls target one selected peer.
const hubBase = 'http://127.0.0.1:14168/remote-hub/';
async function hubGet(route, params, signal) {
  const r = await fetch(hubBase + route + '?' + new URLSearchParams(params), {signal, cache:'no-store'});
  if (!r.ok) throw Error('Hub unavailable');
  return r.json();
}
async function hubPost(route, body) {
  const response = await fetch(hubBase + route, {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
  });
  if (route==='sessions' && [404,405].includes(response.status)) return {error:'bridge_outdated'};
  const reply = await response.json();
  return response.ok && reply?.ok ? reply : {error:reply?.error || 'delivery_unknown'};
}
function useVisiblePoll(runtime, tick, delay, revision=0) {
  runtime.useEffect(() => {
    const ac = new AbortController(); let timer, busy = false;
    async function poll() {
      clearTimeout(timer);
      if (busy || document.hidden || ac.signal.aborted) return;
      busy = true;
      let next;
      try { next = await tick(ac.signal); } finally {
        busy = false;
        if (!ac.signal.aborted && !document.hidden) timer = setTimeout(poll, next ?? delay());
      }
    }
    document.addEventListener('visibilitychange', poll); poll();
    return () => { clearTimeout(timer); ac.abort(); document.removeEventListener('visibilitychange', poll); };
  }, [revision]);
}
// Decorative geometry, independent of the shell's limited Codicon name map.
function remoteIcon(h, kind) {
  const size = kind === 'monitor' ? 14 : 12;
  const path = kind === 'monitor' ? 'M2 2.5h12v8.5H2z M8 11v2.5 M5 13.5h6' :
    kind === 'down' ? 'M3.5 6l4.5 4.5L12.5 6' : 'M6 3.5L10.5 8 6 12.5';
  return h('svg',{width:size,height:size,viewBox:'0 0 16 16',fill:'none',stroke:'currentColor',strokeWidth:1.5,
    strokeLinecap:'round',strokeLinejoin:'round','aria-hidden':true,focusable:false,style:{flexShrink:0}}, h('path',{d:path}));
}
function RemoteRow({runtime, en, r, active, open, closed}) {
  const {h, useState, Dropdown, Modal, Codicon} = runtime;
  const [menuOpen, setMenuOpen] = useState(false), label = en ? 'Close session' : '关闭会话';
  const menu = h(Dropdown.Menu, {className:'ga-session-menu'},
    h(Dropdown.Item, {type:'danger', onClick:() => { setMenuOpen(false); setTimeout(() => Modal.confirm({
      title:label, okType:'danger',
      content:en ? 'The remote session will exit and any running task will be aborted.' : '远端会话将退出，正在运行的任务会被中止。',
      onOk:async () => { const x = await hubPost('put',{name:r.name,text:'/exit',ikey:'exit-'+Date.now()}); if (!x.ok) console.warn('Remote close failed:', x.error); closed(); }
    }), 0); }}, h(Codicon,{name:'trash',size:'0.875rem'}), h('span',null,label)));
  return h('div',{title:r.name,className:'ga-session-item'+(active?' active':''),onClick:menuOpen?undefined:open},
    h('span',{className:'ga-session-content'},h('span',{className:'ga-status-dot'+(r.run?' working':'')}),h('span',{className:'ga-session-title'},r.title || r.name)),
    (r.caps||[]).includes('put') && h('span',{className:`ga-session-actions${menuOpen?' menu-open':''}`,onClick:e=>e.stopPropagation(),onMouseDown:e=>e.stopPropagation()},
      h(Dropdown,{trigger:'click',position:'bottomRight',visible:menuOpen,onVisibleChange:setMenuOpen,render:menu},
        h('button',{type:'button',className:'ga-session-actions-btn','aria-label':'Session actions',onClick:e=>e.stopPropagation()},h(Codicon,{name:'kebab-vertical',size:'0.875rem'})))));
}
function RemoteList({runtime, actions, state, search, lang}) {
  const {h, useState} = runtime;
  const [result, setResult] = useState({rows:[]}), [open,setOpen] = useState(true), [folded,fold]=useState({});
  const en = lang === 'en', lock = runtime.useRef(false), fastUntil = runtime.useRef(0);
  const [creating,setCreating] = useState(''), [rev,refresh] = useState(0);
  const [pending,setPending] = useState(null);
  async function create(hub) {
    if (lock.current) return;
    lock.current = true; setCreating(hub);
    setPending({hub, before:new Set(result.rows.map(r=>r.name)), until:Date.now()+30000});
    fold(f=>({...f,[hub]:false})); fastUntil.current = Date.now()+30000;
    try {
      const r = await hubPost('sessions',{hub});
      if (!r.ok) throw new Error(r.error);
    } catch (e) {
      console.warn('Remote Hub create failed:', e.message); setPending(null);
    } finally { lock.current=false; setCreating(''); refresh(n=>n+1); }
  }
  runtime.useEffect(() => {
    if (!pending) return;
    const row = result.rows.find(r => r.hub===pending.hub && !pending.before.has(r.name) && r.name.startsWith('phone-'));
    if (row) { setPending(null); actions.openPage('remoteHub',{...row,scope:result.scope}); }
    else if (Date.now() > pending.until) setPending(null);
  }, [result, pending]);
  useVisiblePoll(runtime, async signal => {
    try { const d = await hubGet('sessions', {}, signal); if (!signal.aborted) setResult(d); }
    catch { if (!signal.aborted) setResult({rows:[]}); }
  }, () => Date.now()<fastUntil.current?2000:20000, rev);
  const rows = result.rows.filter(r => `${r.title} ${r.name}`.toLowerCase().includes(search.trim().toLowerCase()));
  const groups = new Map((result.hubs||[]).filter(hub=>!search.trim() || hub.toLowerCase().includes(search.trim().toLowerCase())).map(hub=>[hub,[]]));
  for (const r of rows) { if (!groups.has(r.hub)) groups.set(r.hub, []); groups.get(r.hub).push(r); }
  if (!groups.size) return null;
  return h('section',{className:'ga-remote-list'},h(SessionSectionHeader,{runtime,label:lang==='en'?'Remote Hub':'远端 Hub',count:rows.length,open,onToggle:setOpen}),
    (open || search) && [...groups].map(([hub,peers])=>h('div',{key:hub},h('div',{className:'ga-remote-machine-row'},h('button',{type:'button',className:'ga-remote-machine','aria-expanded':!folded[hub]||!!search,onClick:()=>fold(f=>({...f,[hub]:!f[hub]}))},remoteIcon(h,folded[hub]&&!search?'right':'down'),remoteIcon(h,'monitor'),h('span',{title:hub},hub)),
      h('button',{type:'button',className:'ga-remote-add',disabled:!!creating,title:(en?`New session on ${hub}`:`在 ${hub} 新建会话`),'aria-label':en?`New session on ${hub}`:`在 ${hub} 新建会话`,onClick:()=>create(hub)},'+')),
      (!folded[hub]||search) && pending?.hub===hub && h('div',{className:'ga-session-item',style:{opacity:0.55},'aria-busy':true},h('span',{className:'ga-session-content'},h('span',{className:'ga-status-dot working'}),h('span',{className:'ga-session-title'},en?'New session':'新会话'))),
      (!folded[hub]||search) && peers.map(r=>h(RemoteRow,{key:r.name,runtime,en,r,active:state.activePage==='external'&&state.externalPage?.params?.name===r.name,open:()=>actions.openPage('remoteHub',{...r,scope:result.scope}),closed:()=>{fastUntil.current=Date.now()+20000;refresh(n=>n+1);}})))));
}
const cachePrefix='ga.remoteHub.v1:';
function readSnapshot(key) {
  try { const c=JSON.parse(localStorage.getItem(key)); if(Array.isArray(c?.tasks)&&c.bodies&&typeof c.sig==='string') return c; } catch {}
  return {tasks:[],bodies:{},sig:''};
}
function saveSnapshot(key,c) {
  try {
    const limit=1500000, out={...c,bodies:{...c.bodies},at:Date.now()};
    let raw=JSON.stringify(out);
    for(const b of Object.keys(out.bodies)) { if(raw.length<=limit) break; delete out.bodies[b]; raw=JSON.stringify(out); }
    if(raw.length>limit) { localStorage.removeItem(key); return; }
    const older=Object.keys(localStorage).filter(k=>k.startsWith(cachePrefix)&&k!==key).map(k=>{const s=localStorage.getItem(k); return {k,size:s.length,at:JSON.parse(s).at||0};}).sort((a,b)=>a.at-b.at);
    let size=raw.length+older.reduce((n,r)=>n+r.size,0);
    while(older.length&&(older.length>=16 || size>2000000)){const r=older.shift();localStorage.removeItem(r.k);size-=r.size;}
    localStorage.setItem(key,raw);
  } catch { /* Disabled/full storage: page still has its in-memory snapshot. */ }
}
const stepKey=(i,j)=>`${i}/${j}`;
function mergeTasks(c, r, since) {
  const tasks=c.tasks.filter(t=>t.i<since).concat(r.tasks||[]).filter(t=>t.i<r.nt);
  const bodies={}, old=new Map(c.tasks.map(t=>[t.i,t]));
  for(const t of tasks) for(const s of t.steps||[]) {
    const k=stepKey(t.i,s.j), b=c.bodies[k], prev=old.get(t.i);
    if(b && prev?.input===t.input && b.title===s.title && b.n<=s.n) bodies[k]=b;
  }
  Object.assign(c,{tasks,bodies,sig:r.sig||'',run:r.run});
}
// Recognize the step protocol as Markdown tokens, never as executable HTML.
const sameSummary=(text,heading)=>text.trim()===heading;
const stepSummaryToken=(src)=>{
  const m=/^<summary>([\s\S]*?)(<\/summary\b>?|\r?\n(?=🛠️? Tool: )|$)/i.exec(src);
  return m?{type:'stepSummary',raw:m[0],text:m[1],complete:!!m[2]}:undefined;
};
// Only reinterpret recognized standalone tool wrappers, not examples in code spans or fences.
const toolBodyToken=src=>{
  const m=/^<(code_run|file_read|file_write|file_patch|web_scan|web_execute_js|web_search|update_working_checkpoint|start_long_term_update|ask_user|all_urls|tool_use|tool_call|tool_result)>([\s\S]*?)<\/\1>(?=[ \t]*(?:\n|$))/i.exec(src);
  return m?{type:'toolBody',raw:m[0],lang:m[1],text:m[2]}:undefined;
};
// Only treat fences as tool payloads after the exact transcript marker.
function nativeToolToken(src){
  const head=/^🛠️? Tool: (?:`([^`\n]+)`|([\w.-]+))[ \t]+📥 args:[ \t]*(?:\n|$)/.exec(src);
  if(!head)return;
  const fence=(body,delimiter)=>{
    const nl=body.indexOf('\n');
    if(nl<0 || !new RegExp('^'+delimiter+'(?:text)?[ \\t]*$').test(body.slice(0,nl)))return;
    const rest=body.slice(nl+1),end=new RegExp('^'+delimiter+'[ \\t]*(?:\\n|$)','m').exec(rest);
    return {text:end?rest.slice(0,end.index).replace(/\n$/,''):rest,n:end?nl+1+end.index+end[0].length:body.length};
  };
  const name=head[1]||head[2],tail=src.slice(head[0].length);
  const args=fence(tail,'````');if(!args)return {type:'nativeTool',raw:head[0],name};
  let n=head[0].length+args.n;
  const space=/^\n*/.exec(src.slice(n))[0],result=fence(src.slice(n+space.length),'`````');
  if(result)n+=space.length+result.n;
  return {type:'nativeTool',raw:src.slice(0,n),name,args:args.text,result:result?.text};
}
function toolFold(h,k,text,label,en){
  const n=text.split('\n').length,count=en?`${n} ${n===1?'line':'lines'}`:`${n} 行`;
  return h('details',{key:k,className:'ga-code-fold'},h('summary',null,label,' · ',count),h('pre',null,h('code',null,text)));
}
const stepMdOptions={gfm:true,extensions:{
  block:[stepSummaryToken,toolBodyToken,nativeToolToken],startBlock:[s=>{const i=s.search(/\n🛠️? Tool: /);return i<0?undefined:i+1;}],inline:[stepSummaryToken]
}};
function remoteMarkdown(h,text,heading='',en=false) {
  // Match Desktop's large-message ceiling. No remote HTML or automatic media loads.
  const fallback=()=>h('pre',{className:'ga-md-plain'},text);
  if(text.length>150000) return fallback();
  const build=ts=>ts.map((t,k)=>{
    const el=(tag,...children)=>h(tag,{key:k},...children), kids=()=>t.tokens?build(t.tokens):t.text;
    switch(t.type){
      case 'stepSummary':return t.complete && sameSummary(t.text,heading)?null:h('strong',{key:k,className:'ga-step-summary'},t.text);
      case 'space':return null;
      case 'paragraph':return el('p',kids()); case 'heading':return el('h'+t.depth,kids());
      case 'text':return t.tokens?el('span',kids()):t.text;
      case 'blockquote':return el(t.type,build(remoteMd.Lexer.lex(t.text,{gfm:true})));
      case 'strong':case 'em':case 'del':return el(t.type,kids());
      case 'escape':case 'html':return t.text; case 'codespan':return el('code',t.text);
      case 'br':case 'hr':return el(t.type);
      case 'toolBody':return toolFold(h,k,t.text,t.lang,en);
      case 'nativeTool':{
        const part=(label,value)=>value!==undefined&&h('span',{className:'ga-tool-field'+(value.includes('\n')?' ga-tool-multiline':'')},h('span',{className:'ga-tool-label'},label,': '),h('code',null,value));
        return h('details',{key:k,className:'ga-code-fold'},h('summary',null,'🛠️ ',t.name),(t.args!==undefined||t.result!==undefined)&&h('div',{className:'ga-tool-payload'},part(en?'Arguments':'参数',t.args),part(en?'Output':'输出',t.result)));
      }
      case 'code':return el('pre',h('code',null,t.text));
      case 'list':return h(t.ordered?'ol':'ul',{key:k,start:t.ordered?t.start:undefined},t.items.map((x,j)=>h('li',{key:j},x.task?h('input',{type:'checkbox',disabled:true,checked:!!x.checked}):null,build(x.tokens))));
      case 'checkbox':return null; // the list item already displays the task marker
      case 'table':{const row=(cells,j,tag)=>h('tr',{key:j},cells.map((c,i)=>h(tag,{key:i,style:{textAlign:t.align[i]||undefined}},build(c.tokens))));
        return h('div',{key:k,'data-slot':'md-table-wrap'},h('table',null,h('thead',null,row(t.header,0,'th')),h('tbody',null,t.rows.map((r,j)=>row(r,j,'td')))));}
      case 'link':case 'image':{let url;try{url=new URL(t.href);}catch{} const label=t.type==='image'?(t.text||t.href):kids();
        return url&&['http:','https:'].includes(url.protocol)?h('a',{key:k,href:url.href,target:'_blank',rel:'noopener noreferrer'},label):el('span',label);}
      default:return t.text||'';
    }
  });
  try{return build(remoteMd.Lexer.lex(text,stepMdOptions));}catch{return fallback();}
}
function RemoteMarkdown({runtime,text,heading,en}) {
  const {h,useRef}=runtime, ref=useRef(null);
  if(ref.current?.text!==text || ref.current.heading!==heading || ref.current.en!==en) ref.current={text,heading,en,body:remoteMarkdown(h,text,heading,en)};
  return h('div',{className:'ga-step-markdown','data-slot':'aui_markdown-part'},ref.current.body);
}
// Peel off the leading protocol envelope only; literal tags in Markdown stay intact.
function stepPresentation(raw, title, index, en) {
  const marker=/^(?:[ \t]*\r?\n)*[ \t]{0,3}(?:\*\*)?LLM Running \(Turn (\d+)\) \.\.\.(?:\*\*)?[ \t]*(?:\r?\n|$)/i;
  const turn=marker.exec(raw||''), displayBody=(raw||'').slice(turn?.[0].length||0);
  const start=displayBody.replace(/^(?:[ \t]*\r?\n)*[ \t]{0,3}/,'');
  const token=stepSummaryToken(start), complete=token?.complete;
  const partial=!complete && /^<summary>/i.test(displayBody.trimStart());
  const summary=complete ? token.text.trim() : partial ? displayBody.trimStart().slice(9).replace(/<[^>]*$/,'').trim() : '';
  const indexed=String(title||'').trim();
  const generic=!indexed||/^step \d+$/i.test(indexed)||marker.test(indexed)||/^<\/?summary>/i.test(indexed);
  const heading=(!generic&&indexed)||summary||(en?`Step ${index+1}`:`步骤 ${index+1}`);
  const rest=complete ? start.slice(token.raw.length) : partial ? '' : displayBody;
  const hasDetails=Boolean(rest.trim() || (summary && !sameSummary(summary,heading)));
  return {turn:turn?.[1]||null,displayBody,heading,hasDetails};
}
function RemoteStep({runtime, name, task, step, latest, c, persist, en, reading}) {
  const {h,useEffect,useState}=runtime, key=stepKey(task.i,step.j);
  const readingKey=JSON.stringify([key,task.input,step.title]);
  const [manual,setManual]=useState(()=>reading.open.get(readingKey)??null);
  const [error,setError]=useState(false), [attempt,retry]=useState(0);
  const open=manual??latest, b=c.bodies[key];
  useEffect(()=>{
    if(!open || (b && b.n===step.n)) return;
    const ac=new AbortController(); let busy=false;
    async function load(){
      if(document.hidden||busy) return; busy=true;setError(false);
      try {
        const off=b?.n||0, r=await hubGet('step',{name,i:task.i,j:step.j,off},ac.signal);
        if(ac.signal.aborted)return;
        if(r.off!==off || r.n<off || typeof r.content!=='string') throw Error('invalid segment');
        document.removeEventListener('visibilitychange',load);
        c.bodies[key]={title:step.title,n:r.n,text:(b?.text||'')+r.content};persist();
      } catch { if(!ac.signal.aborted)setError(true); } finally {busy=false;}
    }
    load();document.addEventListener('visibilitychange',load);
    return ()=>{ac.abort();document.removeEventListener('visibilitychange',load);};
  },[open,step.n,step.title,attempt]);
  const {heading,turn,hasDetails,displayBody}=stepPresentation(b?.text,step.title,step.j,en);
  const previewOnly=b&&b.n===step.n&&!hasDetails&&!error;
  const text=h('span',{className:'ga-step-heading'},heading);
  const meta=turn&&h('small',{className:'ga-step-turn'},en?`Turn ${turn}`:`第 ${turn} 轮`);
  function toggle(){reading.open.set(readingKey,!open);setManual(!open);}
  const header=previewOnly ? h('div',{className:'ga-step-static'},text,meta) :
    h('button',{type:'button','aria-expanded':open,onClick:toggle},remoteIcon(h,open?'down':'right'),text,meta);
  return h('div',{className:'ga-remote-step'},header,
    open&&hasDetails&&h(RemoteMarkdown,{runtime,text:displayBody,heading,en}),
    open&&error&&h('button',{type:'button',onClick:()=>retry(n=>n+1)},en?'Retry':'重试'),
    open&&!b&&!error&&h('small',null,en?'Loading…':'正在载入…'));
}
// Share Desktop's model-* style slots, not its local chat/settings stores.
function RemoteModels({runtime,params,en,online,run}) {
  const {h,useState,useRef,useEffect}=runtime, [open,show]=useState(false),[models,setModels]=useState(null),[q,search]=useState(''),[busy,pending]=useState(false),[err,fail]=useState('');
  const root=useRef(null), lock=useRef(false),mounted=useRef(false);
  useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false;};},[]);
  const reported=typeof params.llm==='string'?params.llm.trim():'';
  useEffect(()=>{if(!online)show(false);},[online]);
  useEffect(()=>{
    if(!online||(!open&&(reported||models)))return;
    const ac=new AbortController();fail('');
    hubGet('llms',{name:params.name},ac.signal).then(r=>{if(!ac.signal.aborted)setModels(r);}).catch(()=>{if(!ac.signal.aborted)fail(en?'Model list unavailable':'暂时无法获取模型列表');});
    return ()=>ac.abort();
  },[open,online,params.name,reported]);
  useEffect(()=>{
    if(!open)return;
    search('');
    const outside=e=>{if(!root.current?.contains(e.target))show(false);},esc=e=>{if(e.key==='Escape')show(false);};
    document.addEventListener('mousedown',outside);document.addEventListener('keydown',esc);
    return ()=>{document.removeEventListener('mousedown',outside);document.removeEventListener('keydown',esc);};
  },[open,params.name]);
  async function select(no){
    if(lock.current||run||!online||!models)return;
    if(no===models.cur){show(false);return;}
    lock.current=true;pending(true);fail('');
    try{
      const d=await hubPost('llm',{name:params.name,no});
      if(!d.ok||d.cur!==no)throw Error(d.error==='busy'?'busy':'unknown');
      if(mounted.current){setModels({...models,cur:d.cur});show(false);}
    }catch(e){if(mounted.current)fail(e.message==='busy'?(en?'Session is running':'远端会话正在运行，不能切换模型'):(en?'Switch unconfirmed. Reopen to check.':'未确认切换，请重新打开菜单核对。'));}
    finally{lock.current=false;if(mounted.current)pending(false);}
  }
  const label=models?.items[models.cur]||reported||(err||!online?(en?'Model unknown':'模型未知'):(en?'Reading model…':'读取模型…')), slot=(name,props={})=>({'data-slot':name,...props});
  const rows=models?.items.map((name,no)=>({name,no})).filter(x=>x.name.toLowerCase().includes(q.trim().toLowerCase()));
  const caret=h('svg',{width:10,height:10,viewBox:'0 0 10 10','aria-hidden':true},
    h('path',{d:'M2.5 3.5L5 6.5l2.5-3',stroke:'currentColor',fill:'none'}));
  const chip=h('button',slot('model-chip',{
    type:'button',disabled:!online||busy,title:label,'aria-label':label,'aria-expanded':open,
    'data-open':open?'':undefined,onClick:()=>show(!open)
  }),h('span',slot('model-chip-label'),label),h('span',slot('model-chip-caret',{'data-open':open?'':undefined}),caret));
  const option=({name,no})=>h('button',slot('model-menu-item',{
    key:no,type:'button',disabled:busy||run||!online,'data-active':no===models.cur?'':undefined,onClick:()=>select(no)
  }),no===models.cur&&h('span',slot('model-check'),'✓'),h('span',slot('model-menu-name'),name));
  const searchLabel=en?'Search models':'搜索模型';
  const message=err||(run?(en?'Session is running':'运行中，不能切换模型'):
    !rows?.length?(models?(en?'No matches':'没有匹配的模型'):(en?'Loading…':'加载中…')):'');
  const menu=open&&h('div',slot('model-menu'),
    h('div',slot('model-menu-search'),h('input',slot('model-menu-search-input',{
      autoFocus:true,'aria-label':searchLabel,placeholder:searchLabel,value:q,onChange:e=>search(e.target.value)
    }))),
    h('div',slot('model-menu-body'),rows?.map(option),message&&h('div',slot('model-menu-empty',{role:'status'}),message)));
  return h('div',slot('model-selector',{ref:root}),chip,menu);
}
function RemoteComposer({runtime,params,en,live,status,onRefresh}) {
  const {run,suggest_mode:mode,suggestion,loop}=live;
  const {h,useRef,useState,useEffect}=runtime, [draft,setDraft]=useState(''),[pending,setPending]=useState(false),[notice,setNotice]=useState('');
  const lock=useRef(false),last=useRef(null),mounted=useRef(true);
  useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false;};},[]);
  useEffect(()=>{if(!notice)return;const timer=setTimeout(()=>setNotice(''),8000);return ()=>clearTimeout(timer);},[notice]);
  const caps=params.caps||[], online=status==='online', text=draft.trim();
  const steer=run&&caps.includes('inject'), can=caps.includes('put')||steer;
  const disabled=op=>!online||pending||!caps.includes(op==='intervene'?'inject':op)||(op!=='abort'&&!text);
  async function act(opName='put',options={}){
    if(lock.current||(opName!=='suggest'&&disabled(opName)))return;
    const body={name:params.name,...options};
    if(opName==='put'||opName==='intervene')body.text=text;
    if(opName==='put'){
      if(last.current?.text!==text)last.current={text,key:'ik'+Date.now().toString(36)+Math.random().toString(36).slice(2)};
      body.ikey=last.current.key;
    }
    lock.current=true;setPending(true);setNotice('');
    try {
      const data=await hubPost(opName,body);
      if(!mounted.current)return;
      if(!data.ok){if(data.error==='delivery_unknown')throw Error();setNotice(String(data.error));}
      else if(body.text||typeof options.loop==='string'){setDraft(s=>s===draft?'':s);last.current=null;}
    } catch { if(mounted.current)setNotice(en?'Delivery unconfirmed. Check history before retrying.':'未确认送达，请先查看会话再决定是否重试。'); }
    finally { lock.current=false;if(mounted.current){setPending(false);onRefresh();} }
  }
  const [dismissed,dismiss]=useState(false);
  useEffect(()=>dismiss(false),[live.sig, mode]);
  const show=!loop&&online&&can&&!run&&mode&&mode!=='off'&&!dismissed&&!draft;
  const available=online&&mode&&caps.includes('suggest');
  const selector=available&&h('select',{className:'ga-suggest','aria-label':'Suggest',value:mode,disabled:pending||!!loop,
    onChange:e=>act('suggest',{mode:e.target.value})},h('option',{value:'off'},'Suggest: Off'),h('option',{value:'fast'},'Fast'),h('option',{value:'full'},'Full'));
  const loopButton=available&&loop!==undefined&&h('button',{type:'button',className:'ga-suggest',disabled:pending,'aria-pressed':!!loop,
    title:loop?`Stop Loop · ${loop}`:(en?'Use draft as goal or leave blank to continue':'以输入内容启动 Loop，留空沿用当前目标'),
    onClick:()=>act('suggest',{loop:loop?null:text})},loop?'■ Looping':'⟳ Loop');
  const hint=!online?(en?'Not connected':'尚未连接'):!can?(en?'Action unavailable on this peer':'此会话不支持当前操作'):run?(en?'Task in progress':'远端任务运行中'):(en?'Message this session…':'给这个会话发消息…');
  const placeholder=online&&can&&loop?`⟳ ${loop}`:show&&suggestion===null?'Predicting…':show&&suggestion?'⇥ Tab   '+suggestion:hint;
  const editor=useRef(null);
  useEffect(()=>{const el=editor.current;if(el){el.style.height='auto';el.style.height=el.scrollHeight+'px';}},[draft]);
  const input = h('textarea',{'data-slot':'composer-rich-input',rows:1,ref:editor,'aria-label':en?'Remote message':'远端消息',placeholder,value:draft,disabled:pending||!online||!can,maxLength:65536,onChange:e=>{setDraft(e.target.value);dismiss(true);},onKeyDown:e=>{
      if(e.shiftKey||e.nativeEvent.isComposing||e.keyCode===229)return;
      if(show&&suggestion&&(e.key==='Tab'||e.key==='Escape')){e.preventDefault();dismiss(true);if(e.key==='Tab')setDraft(suggestion);}
      if(e.key==='Enter'&&!run){e.preventDefault();act();}
    }});
  const cta=(op,label,d)=>h('button',{type:'button','data-slot':'composer-cta','data-state':op==='abort'?'stop':'send',disabled:disabled(op),onClick:()=>act(op),'aria-label':label,title:label},
    h('svg',{width:16,height:16,viewBox:'0 0 16 16',fill:'none','aria-hidden':true},d?h('path',{d,stroke:'currentColor',strokeWidth:1.5,strokeLinecap:'round',strokeLinejoin:'round'}):h('rect',{x:3,y:3,width:10,height:10,rx:2,fill:'currentColor'})));
  return h('footer',{className:'ga-remote-compose'},
    h('div',{'data-slot':'composer-surface'},
      h('div',{'data-slot':'composer-input-row'},input),
      h('div',{'data-slot':'composer-toolbar'},
        h('div',{'data-slot':'composer-toolbar-left'},selector,loopButton),
        h('div',{'data-slot':'composer-toolbar-right'},
          caps.includes('llm')&&h(RemoteModels,{runtime,params,en,online,run}),
          steer&&cta('intervene',en?'Send without stopping':'插话','M5.5 14V3m-4 4 4-4 4 4M12.5 1v5M10 3.5h5'),
          run?cta('abort',en?'Stop':'停止'):cta('put',en?'Send':'发送','M8 14V2m0 0L3 7m5-5l5 5')))),
    notice&&h('div',{className:'ga-remote-toast'},h('span',{role:'alert'},notice),h('button',{type:'button','aria-label':en?'Dismiss':'关闭提示',onClick:()=>setNotice('')},'×')));
}
// Window-local UI state, scoped to the Hub and peer; never fetch historical bodies just to scroll.
const remoteReading=new Map();
function readingFor(key){
  const state=remoteReading.get(key)||{follow:true,top:0,open:new Map()};
  remoteReading.delete(key);remoteReading.set(key,state);
  if(remoteReading.size>64)remoteReading.delete(remoteReading.keys().next().value);
  return state;
}
function RemoteThread({runtime,params,lang}) {
  const {h,useState,useRef}=runtime,en=lang==='en', key=cachePrefix+JSON.stringify([params.scope,params.name]);
  const [c]=useState(()=>readSnapshot(key)), [,render]=useState(0),[status,setStatus]=useState('loading');
  const [reading]=useState(()=>readingFor(key)), viewport=useRef(null),content=useRef(null), [rev,refresh]=useState(0), [live,setLive]=useState(params), {run}=live;
  function persist(){saveSnapshot(key,c);render(n=>n+1);}
  useVisiblePoll(runtime,async signal=>{
    try {
      let since=c.tasks.at(-1)?.i||0;
      let r=await hubGet('messages',{name:params.name,since,sig:c.sig},signal);
      if(!r.same && since>0 && (r.nt<=since || r.tasks?.[0]?.i!==since || c.sig.split(':')[0].split('.').slice(0,since).join('.')!==String(r.sig).split(':')[0].split('.').slice(0,since).join('.'))) {
        since=0;r=await hubGet('messages',{name:params.name,since},signal);
      }
      if(signal.aborted)return;
      if(!r.same){if(!Array.isArray(r.tasks)||!Number.isInteger(r.nt))throw Error('Invalid index');mergeTasks(c,r,since);persist();}
      const {run,sig,suggest_mode,suggestion,loop,loop_prompt,loop_until}=r;
      c.run=!!run;setLive({run,sig,suggest_mode,suggestion,loop,loop_prompt,loop_until});setStatus('online');
      if(suggest_mode && suggestion===null)return 1200;
      if(loop_until)return Math.max(1000,Math.min(20000,loop_until*1000-Date.now()));
    } catch { if(!signal.aborted)setStatus('offline'); }
  },()=>c.run?5000:20000,rev);
  runtime.useEffect(()=>{
    const v=viewport.current,body=content.current;
    const align=()=>{if(reading.follow)v.scrollTop=v.scrollHeight;};
    if(reading.follow)align();else v.scrollTop=reading.top;
    let prev=v.scrollTop;
    const track=()=>{
      const y=v.scrollTop, gap=v.scrollHeight-v.clientHeight-y;
      if(gap<=3)reading.follow=true;else if(y<prev)reading.follow=false;
      prev=y;reading.top=y;
    };
    v.addEventListener('scroll',track,{passive:true});
    const ro=new ResizeObserver(()=>{align();prev=v.scrollTop;});ro.observe(body);ro.observe(v);
    return ()=>{ro.disconnect();v.removeEventListener('scroll',track);};
  },[reading]);
  const last=c.tasks.at(-1), tail=last?.steps?.at(-1);
  const waiting=live.loop_until?`⏳ ${Math.max(0,Math.ceil(live.loop_until-Date.now()/1000))}s · ${live.loop_prompt}`:'';
  return h('section',{className:'ga-remote-thread'},h('header',null,h('strong',null,params.title||params.name),h('small',{title:status==='online'?(waiting||live.loop_prompt):undefined},params.hub+' · '+(status==='offline'?(en?'Offline · cached history':'离线 · 已缓存历史'):status==='loading'?(en?'Connecting…':'连接中…'):waiting||(run?(en?'Running':'运行中')+(live.loop_prompt?' · '+live.loop_prompt:''):(en?'Online':'在线'))))),
    h('div',{className:'ga-remote-scroll',ref:viewport},h('div',{className:'ga-remote-scroll-content',ref:content},!c.tasks.length&&h('p',null,status==='loading'?(en?'Loading…':'正在载入…'):status==='offline'?(en?'No cached history':'暂无已缓存历史'):(en?'No history':'暂无历史')),
      c.tasks.map(t=>h('article',{key:t.i},h('div',{className:'ga-remote-prompt','data-role':'user'},t.input), (t.steps||[]).map(s=>h(RemoteStep,{key:JSON.stringify([s.j,t.input,s.title]),runtime,name:params.name,task:t,step:s,latest:last===t&&tail===s,c,persist,en,reading})))))),
    h(RemoteComposer,{runtime,params,en,live,status,onRefresh:()=>refresh(n=>n+1)}));
}
function RemotePage(props){ return props.runtime.h(RemoteThread,{...props,key:JSON.stringify([props.params.scope,props.params.name])}); }

const pages = {remoteHub:RemotePage};
function PairHub({runtime:{h, Fragment, Modal, Input, useState, useRef}, lang}) {
  const en = lang === 'en', title = en ? 'Pair remote Hub' : '配对远程 Hub';
  const [open, show] = useState(false), [value, set] = useState(''), [msg, message] = useState('');
  const [busy, wait] = useState(false), [done, finish] = useState(false), lock = useRef(false);
  const code = value.replace(/[\s-]/g, ''), valid = /^[0-9]{9}$/.test(code);
  function close() { if (!lock.current) { show(false); set(''); message(''); finish(false); } }
  async function submit() {
    if (done) return close();
    if (!valid || lock.current) return;
    lock.current = true; wait(true); message('');
    try {
      const reply = await hubPost('pair', {code});
      if (reply.ok) { set(''); finish(true); message(en ? 'Paired. Online sessions will appear in the sidebar.' : '配对成功。远端会话上线后会显示在侧栏。'); }
      else if (reply.error === 'pair_failed') message(en ? 'Could not pair. Check the remote Hub and request a fresh code.' : '配对失败。请确认远端 Hub 在线，并获取新的配对码。');
      else if (reply.error === 'busy') message(en ? 'Another pairing is in progress.' : '已有配对正在进行，请稍后再试。');
      else throw Error();
    } catch { message(en ? 'Pairing service unavailable. Restart the desktop bridge and Hub.' : '配对服务不可用，请检查桌面桥接和本机 Hub 是否已更新并启动。'); }
    finally { lock.current = false; wait(false); }
  }
  return h(Fragment,null,h('button',{type:'button',className:'ga-settings-btn',title,'aria-label':title,onClick:()=>show(true)},
    h('svg',{width:16,height:16,viewBox:'0 0 24 24',fill:'none',stroke:'currentColor',strokeWidth:2,strokeLinecap:'round','aria-hidden':true},
      h('path',{d:'M10 13a4 4 0 0 0 6 0l4-4a4 4 0 0 0-6-6l-2 2 M14 11a4 4 0 0 0-6 0l-4 4a4 4 0 0 0 6 6l2-2'}) )),
    h(Modal,{title,visible:open,width:380,onCancel:close,onOk:submit,confirmLoading:busy,
      okButtonProps:{disabled:!done && !valid},okText:done?(en?'Done':'完成'):(en?'Pair':'配对'),cancelText:en?'Cancel':'取消'},
      !done && h('p',null,en?'On the device you want to connect to, ask GA: “Use hub.py to get this device’s 9-digit Hub pairing code.”':'在你要连接的那台设备上，对 GA 说：“请根据 hub.py 获取这台设备的 9 位 Hub 配对码。”'),
      !done && h('label',null,en?'Enter the remote Hub’s 9-digit code. Pairing successfully replaces your current pairing.':'请输入远端 Hub 的 9 位一次性配对码。配对成功后会替换当前配对。',
        h(Input,{autoFocus:true,value,disabled:busy,inputMode:'numeric',placeholder:'123 456 789',maxLength:16,onChange:set,onEnterPress:submit})),
      msg && h('p',{role:'status'},msg)));
}
function Sidebar({ runtime, actions, state, t, lang }) {
  const { h, useState, Codicon, Input, IconSearchStroked } = runtime;
  const { activePage, sessions, activeSessionId, runningSessions } = state;
  const { navigate: setPage, newSession: handleNewSession, selectSession: handleSelectSession, openSettings } = actions;
  const [sessionsOpen, setSessionsOpen] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [olderOpen, setOlderOpen] = useState(false);
  const query = searchQuery.trim().toLowerCase();
  const time = s => Number(s.updatedAt || s.createdAt || 0);
  const sorted = [...sessions].sort((a,b) => time(b) - time(a));
  const visible = [], older = [];
  sorted.forEach((s, i) => {
    if (query && !s.title.toLowerCase().includes(query)) return;
    if (query || i < 15 || s.pinned || s.loaded || runningSessions.has(s.id) || s.id === activeSessionId) visible.push(s);
    else older.push(s);
  });
  visible.sort((a,b) => Number(!!b.pinned) - Number(!!a.pinned));
  const row = s => h(SessionRow, { runtime, actions, t, key:s.id, session:s,
    isActive:activePage === 'chat' && s.id === activeSessionId,
    isWorking:runningSessions.has(s.id), onClick:() => handleSelectSession(s.id) });
  const nav = NAV_ITEMS.map(([key,icon]) => {
    const active = key !== 'chat' && activePage === key;
    return h('button', {key, type:'button', className:'ga-nav-btn'+(active?' active':''),
      onClick:key==='chat'?handleNewSession:()=>setPage(key), 'aria-current':active?'page':undefined},
      h('span',{className:'ga-nav-icon'},h(Codicon,{name:icon,size:'1rem'})),
      h('span',{className:'ga-nav-label'},t('nav.'+key)));
  });
  return h("div", { className: "ga-left-sidebar" }, h("nav", { className: "ga-nav-rail", "aria-label": "Main navigation" }, nav), h("div", { className: "ga-sidebar-search" }, h(
    Input,
    {
      prefix: h(IconSearchStroked, { style: { fontSize: 14 } }),
      placeholder: t("search.placeholder"),
      size: "small",
      value: searchQuery,
      onChange: setSearchQuery
    }
  )), !searchQuery && h(
    SessionSectionHeader,
    {
      runtime,
      label: t("section.sessions"),
      count: sessions.length,
      open: sessionsOpen,
      onToggle: setSessionsOpen,
      onAction: handleNewSession
    }
  ), h('div', { className:'ga-session-section' }, (query || sessionsOpen) && (visible.length ?
    h('div', { className:'ga-session-list' }, visible.map(row),
      older.length > 0 && h(SessionSectionHeader, { runtime, label:lang === 'zh' ? '更早的会话' : 'Older sessions',
        count:older.length, open:olderOpen, onToggle:setOlderOpen }), olderOpen && older.map(row)) :
    h('div', { className:'ga-session-empty' }, h('p', null, t(query ? 'search.noResults' : 'conv.emptyList')))),
    h(RemoteList,{runtime,actions,state,lang,search:searchQuery})), h("div", { className: "ga-sidebar-footer" }, h(
    "button",
    {
      type: "button",
      className: "ga-settings-btn",
      onClick: openSettings,
      "aria-label": t("foot.settings")
    },
    h(Codicon, { name: "settings-gear", size: "1rem" })
  ), h(PairHub,{runtime,lang})));
}
export {
  Sidebar,
  apiVersion,
  pages
};

/* Offline dependency: marked 18.3.0 (Lexer bundled with esbuild).
# License information

## Contribution License Agreement

If you contribute code to this project, you are implicitly allowing your code
to be distributed under the MIT license. You are also implicitly verifying that
all code is your original work. `</legalese>`

## Marked

Copyright (c) 2018+, MarkedJS (https://github.com/markedjs/)
Copyright (c) 2011-2018, Christopher Jeffrey (https://github.com/chjj/)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.

## Markdown

Copyright © 2004, John Gruber
http://daringfireball.net/
All rights reserved.

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.
* Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.
* Neither the name “Markdown” nor the names of its contributors may be used to endorse or promote products derived from this software without specific prior written permission.

This software is provided by the copyright holders and contributors “as is” and any express or implied warranties, including, but not limited to, the implied warranties of merchantability and fitness for a particular purpose are disclaimed. In no event shall the copyright owner or contributors be liable for any direct, indirect, incidental, special, exemplary, or consequential damages (including, but not limited to, procurement of substitute goods or services; loss of use, data, or profits; or business interruption) however caused and on any theory of liability, whether in contract, strict liability, or tort (including negligence or otherwise) arising in any way out of the use of this software, even if advised of the possibility of such damage.

*/
var remoteMd=(()=>{var se=Object.defineProperty;var Ne=Object.getOwnPropertyDescriptor;var We=Object.getOwnPropertyNames;var Xe=Object.prototype.hasOwnProperty;var Ge=(r,e)=>{for(var t in e)se(r,t,{get:e[t],enumerable:!0})},Ue=(r,e,t,n)=>{if(e&&typeof e=="object"||typeof e=="function")for(let s of We(e))!Xe.call(r,s)&&s!==t&&se(r,s,{get:()=>e[s],enumerable:!(n=Ne(e,s))||n.enumerable});return r};var Ke=r=>Ue(se({},"__esModule",{value:!0}),r);var or={};Ge(or,{Lexer:()=>y});function ce(){return{async:!1,breaks:!1,extensions:null,gfm:!0,hooks:null,pedantic:!1,renderer:null,silent:!1,tokenizer:null,walkTokens:null}}var v=ce();function Ce(r){v=r}var B={exec:()=>null};function q(r){let e=[];return t=>{let n=Math.max(0,Math.min(3,t-1)),s=e[n];return s||(s=r(n),e[n]=s),s}}function g(r,e=""){let t=typeof r=="string"?r:r.source,n={replace:(s,l)=>{let i=typeof l=="string"?l:l.source;return i=i.replace(w.caret,"$1"),t=t.replace(s,i),n},getRegex:()=>new RegExp(t,e)};return n}var Ie=((r="")=>{try{return!!new RegExp("(?<=1)(?<!1)"+r)}catch{return!1}})(),qe="^ *([^\\n ].*)\\n {0,3}((?:\\| *)?:?-+:? *(?:\\| *:?-+:? *)*(?:\\| *)?)",w={codeRemoveIndent:/^(?: {0,3}\t| {1,4})/gm,listInterruptsParagraph:/^ {0,3}(?:[*+-]|1[.)])[ \t]+[^ \t\n]/,outputLinkReplace:/\\([\[\]])/g,indentCodeCompensation:/^(\s+)(?:```)/,beginningSpace:/^\s+/,endingHash:/#$/,startingSpaceChar:/^ /,endingSpaceChar:/ $/,endingSpaceTabChar:/[ \t]$/,nonSpaceChar:/[^ ]/,newLineCharGlobal:/\n/g,tabCharGlobal:/\t/g,leadingSpaceTab:/^[ \t]+/,multipleSpaceGlobal:/\s+/g,blankLine:/^[ \t]*$/,doubleBlankLine:/\n[ \t]*\n[ \t]*$/,textIndentedContinuation:/^(?:\n(?: {4}| {0,3}\t)[ \t]*[^ \t\n][^\n]*)+/,blockquoteStart:/^ {0,3}>/,blockquoteSetextReplace:/\n {0,3}((?:=+|-+)[ \t]*)(?=\n|$)/g,blockquoteSetextReplace2:/^ {0,3}>[ \t]?/gm,blockquoteMarkerWhitespace:/^( {0,3}>)(\t[ \t]*)/gm,blockquoteFenceOpen:/^ {0,3}(`{3,}(?=[^`]*$)|~{3,})/,blockquoteFenceClose:/^ {0,3}(`{3,}|~{3,})[ \t]*$/,blockquoteListItemStart:/^ {0,3}(?:[*+-]|\d{1,9}[.)])(?:[ \t]|$)/,nestedBlockMarker:/^ {0,3}(?:(?:[*+-]|\d{1,9}[.)])(?: |$)|> ?)/,listReplaceNesting:/^ {1,4}(?=( {4})*[^ ])/g,listIsTask:/^\[[ xX]\][ \t]+\S/,listReplaceTask:/^\[[ xX]\][ \t]+/,listTaskCheckbox:/\[[ xX]\]/,anyLine:/\n.*\n/,hrefBrackets:/^<(.*)>$/,tableHeader:new RegExp(qe+"(?:\\n|$)"),tableDelimiter:/[:|]/,tableAlignChars:/^\||\| *$/g,tableRowBlankLine:/\n[ \t]*$/,tableAlignRight:/^ *-+: *$/,tableAlignCenter:/^ *:-+: *$/,tableAlignLeft:/^ *:-+ *$/,startATag:/^<a /i,endATag:/^<\/a>/i,startPreScriptTag:/^<(pre|code|kbd|script)(\s|>)/i,endPreScriptTag:/^<\/(pre|code|kbd|script)(\s|>)/i,startAngleBracket:/^</,endAngleBracket:/>$/,pedanticHrefTitle:/^([^'"]*[^\s])\s+(['"])(.*)\2/,unicodeAlphaNumeric:/[\p{L}\p{N}]/u,numericCharacterReference:/&#(?:(\d{1,7})|[Xx]([A-Fa-f0-9]{1,6}));/,numericCharacterReferenceOrAmpersand:/&#(?:(\d{1,7})|[Xx]([A-Fa-f0-9]{1,6}));|&(?!(#\d{1,7}|#[Xx][a-fA-F0-9]{1,6}|\w+);)/g,escapeTest:/[&<>"']/,escapeReplace:/[&<>"']/g,escapeTestNoEncode:/[<>"']|&(?!(#\d{1,7}|#[Xx][a-fA-F0-9]{1,6}|\w+);)/,escapeReplaceNoEncode:/[<>"']|&(?!(#\d{1,7}|#[Xx][a-fA-F0-9]{1,6}|\w+);)/g,caret:/(^|[^\[])\^/g,percentDecode:/%25/g,findPipe:/\|/g,splitPipe:/ \|/,slashPipe:/\\\|/g,carriageReturn:/\r\n|\r/g,spaceLine:/^ +$/gm,notSpaceStart:/^\S*/,endingNewline:/\n$/,listItemRegex:r=>new RegExp(`^( {0,3}${r})((?:[	 ][^\\n]*)?(?:\\n|$))`),nextBulletRegex:q(r=>new RegExp(`^ {0,${r}}(?:[*+-]|\\d{1,9}[.)])((?:[ 	][^\\n]*)?(?:\\n|$))`)),hrRegex:q(r=>new RegExp(`^ {0,${r}}((?:-[ 	]*){3,}|(?:_[ 	]*){3,}|(?:\\*[ 	]*){3,})(?:\\n+|$)`)),fencesBeginRegex:q(r=>new RegExp(`^ {0,${r}}(?:\`\`\`|~~~)`)),headingBeginRegex:q(r=>new RegExp(`^ {0,${r}}#{1,6}(?:\\s|$)`)),pedanticHeadingBeginRegex:q(r=>new RegExp(`^ {0,${r}}#`)),htmlBeginRegex:q(r=>new RegExp(`^ {0,${r}}(?:</?(?:${pe})(?:[ \\t]+|$|/?>)|<(?:(?:script|pre|style|textarea)(?:[\\s>]|$)|!--)|<\\?|<![A-Za-z]|<!\\[CDATA\\[)`,"i")),blockquoteBeginRegex:q(r=>new RegExp(`^ {0,${r}}>`)),nestedContainerMarkers:/^(?: {0,3}(?:(?:[*+-]|\d{1,9}[.)])[ \t]+|>[ \t]?))+/},Je=/^(?:[ \t]*(?:\n|$))+/,Ve=/^((?: {4}| {0,3}\t)[^\n]+(?:\n(?:[ \t]*(?:\n|$))*)?)+/,Ye=/^ {0,3}(`{3,}(?=[^`\n]*(?:\n|$))|~{3,})([^\n]*)(?:\n|$)(?:|([\s\S]*?)(?:\n|$))(?: {0,3}(?:(?=`)\1`*|(?=~)\1~*)[ \t]*(?=\n|$)|$)/,W=/^ {0,3}((?:-[\t ]*){3,}|(?:_[ \t]*){3,}|(?:\*[ \t]*){3,})(?:\n+|$)/,et=/^ {0,3}(#{1,6})(?=\s|$)(.*)(?:\n+|$)/,he=/ {0,3}(?:[*+-]|\d{1,9}[.)])/,pe="address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd|details|dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|head|header|hr|html|iframe|legend|li|link|main|menu|menuitem|meta|nav|noframes|ol|optgroup|option|p|param|search|section|summary|table|tbody|td|tfoot|th|thead|title|tr|track|ul",X=g(" {0,3}(?:</?(?:tag)(?:[ \\t]+|\\n|/?>)|<(?:(?:script|pre|style|textarea)(?:[\\s>]|$)|!--)|<\\?|<![A-Za-z]|<!\\[CDATA\\[)").replace("tag",pe).getRegex(),Be=/^(?!bull |blockCode|fences|blockquote|heading|html|table)((?:.|\n(?!\s*?\n|bull |fences|blockquote|heading|hr|html|table))+?)\n {0,3}(=+|-+)[ \t]*(?:\n+|$)/,Le=g(Be).replace(/bull/g,he).replace(/blockCode/g,/(?: {4}| {0,3}\t)/).replace(/fences/g,/ {0,3}(?:`{3,}|~{3,})/).replace(/blockquote/g,/ {0,3}>/).replace(/heading/g,/ {0,3}#{1,6}(?:\s|$)/).replace(/hr/g,/ {0,3}(?:(?:-[\t ]*){3,}|(?:_[ \t]*){3,}|(?:\*[ \t]*){3,})(?:\n+|$)/).replace(/\|table/g,"").replace(/html/g,X).getRegex(),tt=g(Be).replace(/bull/g,he).replace(/blockCode/g,/(?: {4}| {0,3}\t)/).replace(/fences/g,/ {0,3}(?:`{3,}|~{3,})/).replace(/blockquote/g,/ {0,3}>/).replace(/heading/g,/ {0,3}#{1,6}(?:\s|$)/).replace(/hr/g,/ {0,3}(?:(?:-[\t ]*){3,}|(?:_[ \t]*){3,}|(?:\*[ \t]*){3,})(?:\n+|$)/).replace(/table/g,/ {0,3}\|?(?:[:\- ]*\|)+[\:\- ]*\n/).replace(/html/g,X).getRegex(),ue=/^([^\n]+(?:\n(?!hr|heading|lheading|blockquote|fences|list|html|table|[ \t]+\n)[^\n]+)*)/,rt=/^[^\n]+/,ge=/(?!\s*\])(?:\\[\s\S]|[^\[\]\\\n]|\n(?![ \t]*\n))+/,nt=g(/^ {0,3}\[(label)\]: *(?:\n[ \t]*)?([^<\s][^\s]*|<(?:\\.|[^\n<>\\])*>)(?:(?: +(?:\n[ \t]*)?| *\n[ \t]*)(title))? *(?:\n+|$)/).replace("label",ge).replace("title",/(?:"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\\n]|\n(?!\n))*'|\((?:\\[\s\S]|[^()\\])*\))/).getRegex(),st=g(/^(bull)([ \t][^\n]*?)?(?:\n|$)/).replace(/bull/g,he).getRegex(),ke=/<!--(?:-?>|[\s\S]*?(?:-->|$))/,it=g("^ {0,3}(?:<(script|pre|style|textarea)[\\s>][\\s\\S]*?(?:</\\1>[^\\n]*\\n*|$)|comment[^\\n]*(\\n+|$)|<\\?[\\s\\S]*?(?:\\?>[^\\n]*\\n*|$)|<![A-Z][\\s\\S]*?(?:>[^\\n]*\\n*|$)|<!\\[CDATA\\[[\\s\\S]*?(?:\\]\\]>[^\\n]*\\n*|$)|</?(tag)(?:[ \\t]+|\\n|/?>|$)[\\s\\S]*?(?:(?:\\n[ 	]*)+\\n|$)|<(?!(?:script|pre|style|textarea)(?![a-z0-9-]))([a-z][a-z0-9-]*)(?:attribute)*?[ \\t]*/?>(?=[ \\t]*(?:\\n|$))[\\s\\S]*?(?:(?:\\n[ 	]*)+\\n|$)|</[a-z][a-z0-9-]*\\s*>(?=[ \\t]*(?:\\n|$))[\\s\\S]*?(?:(?:\\n[ 	]*)+\\n|$))","i").replace("comment",ke).replace("tag",pe).replace("attribute",/[ \t]+[a-zA-Z:_][\w.:-]*(?:[ \t]*=[ \t]*"[^"\n]*"|[ \t]*=[ \t]*'[^'\n]*'|[ \t]*=[ \t]*[^\s"'=<>`]+)?/).getRegex(),Ee=r=>g(ue).replace("hr",W).replace("heading"," {0,3}#{1,6}(?:\\s|$)").replace("|lheading","").replace("|table","").replace("blockquote"," {0,3}>").replace("fences"," {0,3}(?:`{3,}(?=[^`\\n]*(?:\\n|$))|~~~)[^\\n]*(?:\\n|$)").replace("list",r).replace("html",X).getRegex(),lt=Ee(/ {0,3}(?:[*+-]|1[.)])[ \t]+[^ \t\n]/),at=Ee(/ {0,3}(?:[*+-]|\d{1,9}[.)])(?:[ \t]|\n|$)/),we=/ {0,3}> ?(?:(?!blank)(paragraph)|[^\n]*)(?:\n|$)/,ot=g(/^(first)(?:next)*/).replace("first",g(we).replace("blank",/[ \t]*(?:\n|$)| {4}/).getRegex()).replace("next",g(we).replace("blank",/[ \t]*(?:\n|$)/).getRegex()).replace(/paragraph/g,at).getRegex(),de={blockquote:ot,code:Ve,def:nt,fences:Ye,heading:et,hr:W,html:it,lheading:Le,list:st,newline:Je,paragraph:lt,table:B,text:rt},ct=g(qe+"(?:\\n((?:(?! *\\n|hr|heading|blockquote|code|fences|list|html).*(?:\\n|$))*)\\n*|$)").replace("hr",W).replace("heading"," {0,3}#{1,6}(?:\\s|$)").replace("blockquote"," {0,3}>").replace("code","(?: {4}| {0,3}	)[^\\n]").replace("fences"," {0,3}(?:`{3,}(?=[^`\\n]*(?:\\n|$))|~~~)[^\\n]*(?:\\n|$)").replace("list"," {0,3}(?:[*+-]|1[.)])[ \\t]").replace("html",X).getRegex(),ht={...de,lheading:tt,table:ct,paragraph:g(ue).replace("hr",W).replace("heading"," {0,3}#{1,6}(?:\\s|$)").replace("|lheading","").replace("table",w.tableHeader).replace("blockquote"," {0,3}>").replace("fences"," {0,3}(?:`{3,}(?=[^`\\n]*(?:\\n|$))|~~~)[^\\n]*(?:\\n|$)").replace("list"," {0,3}(?:[*+-]|1[.)])[ \\t]+[^ \\t\\n]").replace("html",X).getRegex()},pt={...de,html:g(`^ *(?:comment(?: *\\n|\\s*$)|<(tag)[\\s\\S]+?</\\1>(?: *\\n{2,}|\\s*$)|<tag(?:"[^"]*"|'[^']*'|\\s[^'"/>\\s]*)*?/?>(?: *\\n{2,}|\\s*$))`).replace("comment",ke).replace(/tag/g,"(?!(?:a|em|strong|small|s|cite|q|dfn|abbr|data|time|code|var|samp|kbd|sub|sup|i|b|u|mark|ruby|rt|rp|bdi|bdo|span|br|wbr|ins|del|img)\\b)\\w+(?!:|[^\\w\\s@]*@)\\b").getRegex(),def:/^ *\[([^\]]+)\]: *<?([^\s>]+)>?(?: +(["(][^\n]+[")]))? *(?:\n+|$)/,heading:/^(#{1,6})(.*)(?:\n+|$)/,fences:B,lheading:/^(.+?)\n {0,3}(=+|-+) *(?:\n+|$)/,paragraph:g(ue).replace("hr",W).replace("heading",` *#{1,6} *[^
]`).replace("|table","").replace("blockquote"," {0,3}>").replace("|fences","").replace("|list","").replace("|html","").replace("|tag","").replace("lheading",Le).getRegex()},ut=/^\\([!"#$%&'()*+,\-./:;<=>?@\[\]\\^_`{|}~])/,gt=/^(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)/,ve=/^( {2,}|\\)\n(?!\s*$)[ \t]*/,kt=/^(`+|[^`])(?:(?= {2,}\n)|[\s\S]*?(?:(?=[\\<!\[`*_]|\b_|$)|[^ ](?= {2,}\n)))/,z=/[\p{P}\p{S}]/u,j=/[\s\p{P}\p{S}]/u,G=/[^\s\p{P}\p{S}]/u,dt=g(/^((?![*_])punctSpace)/,"u").replace(/punctSpace/g,j).getRegex(),ft=/[\p{Pi}\p{Ps}"']/u,Ze=/(?!~)[\p{P}\p{S}]/u,xt=/(?!~)[\s\p{P}\p{S}]/u,bt=/(?:[^\s\p{P}\p{S}]|~)/u,mt=g(/link|precode-code|html/,"g").replace("link",/\[(?:[^\[\]`]|(?<a>`+)[^`]+\k<a>(?!`))*?\]\((?:\\[\s\S]|[^\\\(\)]|\((?:\\[\s\S]|[^\\\(\)])*\))*\)/).replace("precode-",Ie?"(?<!`)()":"(^^|[^`])").replace("code",/(?<b>`+)[^`]+\k<b>(?!`)/).replace("html",/<(?! )[^<>]*?>/).getRegex(),Oe=/^(?:\*+(?:((?!\*)punct)|([^\s*]))?)|^_+(?:((?!_)punct)|([^\s_]))?/,wt=g(Oe,"u").replace(/punct/g,z).getRegex(),St=g(Oe,"u").replace(/punct/g,Ze).getRegex(),$t=/^(?:\*+(?:((?!\*)(?!openQuote)punct)|([^\s*]))?)|^_+(?:((?!_)(?!openQuote)punct)|([^\s_]))?/,yt=g($t,"u").replace(/openQuote/g,ft).replace(/punct/g,z).getRegex(),De="^[^_*]*?__[^_*]*?\\*[^_*]*?(?=__)|[^*]+(?=[^*])|(?!\\*)punct(\\*+)(?=[\\s]|$)|notPunctSpace(\\*+)(?!\\*)(?=punctSpace|$)|(?!\\*)punctSpace(\\*+)(?=notPunctSpace)|[\\s](\\*+)(?!\\*)(?=punct)|(?!\\*)punct(\\*+)(?!\\*)(?=punct)|notPunctSpace(\\*+)(?=notPunctSpace)",Rt=g(De,"gu").replace(/notPunctSpace/g,G).replace(/punctSpace/g,j).replace(/punct/g,z).getRegex(),At=g(De,"gu").replace(/notPunctSpace/g,bt).replace(/punctSpace/g,xt).replace(/punct/g,Ze).getRegex(),Tt="^[^_*]*?__[^_*]*?\\*[^_*]*?(?=__)|[^*]+(?=[^*])|(?!\\*)punct(\\*+)(?=[\\s]|$)|notPunctSpace(\\*+)(?!\\*)(?=punctSpace|$)|(?!\\*)[\\s](\\*+)(?=notPunctSpace)|[\\s](\\*+)(?!\\*)(?=punct)|(?!\\*)punct(\\*+)(?!\\*)(?=punct)|(?:(?!\\*)punct|notPunctSpace)(\\*+)(?!\\*)(?=notPunctSpace)",zt=g(Tt,"gu").replace(/notPunctSpace/g,G).replace(/punctSpace/g,j).replace(/punct/g,z).getRegex(),_t=g("^[^_*]*?\\*\\*[^_*]*?_[^_*]*?(?=\\*\\*)|[^_]+(?=[^_])|(?!_)punct(_+)(?=[\\s]|$)|notPunctSpace(_+)(?!_)(?=punctSpace|$)|(?!_)punctSpace(_+)(?=notPunctSpace)|[\\s](_+)(?!_)(?=punct)|(?!_)punct(_+)(?!_)(?=punct)","gu").replace(/notPunctSpace/g,G).replace(/punctSpace/g,j).replace(/punct/g,z).getRegex(),Pt="^[^_*]*?\\*\\*[^_*]*?_[^_*]*?(?=\\*\\*)|[^_]+(?=[^_])|(?!_)punct(_+)(?=[\\s]|$)|notPunctSpace(_+)(?!_)(?=punctSpace|$)|(?!_)[\\s](_+)(?=notPunctSpace)|[\\s](_+)(?!_)(?=punct)|(?!_)punct(_+)(?!_)(?=punct)|(?:(?!_)punct|notPunctSpace)(_+)(?!_)(?=notPunctSpace)",Ct=g(Pt,"gu").replace(/notPunctSpace/g,G).replace(/punctSpace/g,j).replace(/punct/g,z).getRegex(),It=g(/^~~?(?:((?!~)punct)|[^\s~])/,"u").replace(/punct/g,z).getRegex(),qt="^[^~]+(?=[^~])|(?!~)punct(~~?)(?=[\\s]|$)|notPunctSpace(~~?)(?!~)(?=punctSpace|$)|(?!~)punctSpace(~~?)(?=notPunctSpace)|[\\s](~~?)(?!~)(?=punct)|(?!~)punct(~~?)(?!~)(?=punct)|notPunctSpace(~~?)(?=notPunctSpace)",Bt=g(qt,"gu").replace(/notPunctSpace/g,G).replace(/punctSpace/g,j).replace(/punct/g,z).getRegex(),Lt=g(/\\(punct)/,"gu").replace(/punct/g,z).getRegex(),Et=g(/(`+)(?:[^`]|[^`][\s\S]*?[^`])\1(?!`)|`+|\\(punct)/,"gu").replace(/punct/g,z).getRegex(),vt=g(/^<(scheme:[^\s\x00-\x1f<>]*|email)>/).replace("scheme",/[a-zA-Z][a-zA-Z0-9+.-]{1,31}/).replace("email",/[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+(@)[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)+(?![-_])/).getRegex(),Zt=g(ke).replace("(?:-->|$)","-->").getRegex(),Ot=g("^comment|^</[a-zA-Z][a-zA-Z0-9-]*\\s*>|^<[a-zA-Z][a-zA-Z0-9-]*(?:attribute)*?\\s*/?>|^<\\?[\\s\\S]*?\\?>|^<![a-zA-Z]+\\s[\\s\\S]*?>|^<!\\[CDATA\\[[\\s\\S]*?\\]\\]>").replace("comment",Zt).replace("attribute",/\s+[a-zA-Z:_][\w.:-]*(?:\s*=\s*"[^"]*"|\s*=\s*'[^']*'|\s*=\s*[^\s"'=<>`]+)?/).getRegex(),Me=/\[(?:\\[\s\S]|[^\[\]\\])*\]/,Y=g(/(?:\[(?:brackets|\\[\s\S]|[^\[\]\\])*\]|\\[\s\S]|`+(?!`)[^`]*?`+(?!`)|``+(?=\])|[^\[\]\\`])*?/).replace("brackets",Me).getRegex(),re=/\\[^ \t\n\x00-\x1f]|\\(?=[ \t\n])|[^ \t\n\x00-\x1f\\()]/,Dt=g(/\((?:char)*\)/).replace("char",re).getRegex(),Mt=g(/\((?:char|p1)*\)/).replace("char",re).replace("p1",Dt).getRegex(),jt=g(/\((?:char|p2)*\)/).replace("char",re).replace("p2",Mt).getRegex(),Ht=g(/(?!<)(?:char|p3)+/).replace("char",re).replace("p3",jt).getRegex(),Qt=g(/^!?\[(label)\]\([ \t\n]*(href)(?:(?:[ \t]+(?:\n[ \t]*)?|\n[ \t]*)(title))?[ \t\n]*\)/).replace("label",Y).replace("href",g(/<(?:\\.|[^\n<>\\])*>|bareHref|(?=\))/).replace("bareHref",Ht).getRegex()).replace("title",/"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*'|\((?:\\[\s\S]|[^)\\])*\)/).getRegex(),Ft=g(/^!?\[(label)\]\[(ref)\]/).replace("label",Y).replace("ref",ge).getRegex(),Nt=g(/^!?\[(ref)\](?:\[\])?/).replace("ref",ge).getRegex(),Se=/(?!\s*\])(?:\\[\s\S]|[^\[\]\\]){1,999}/,Wt=g(/(?:[^\[\]\\`]*(?:\[(?:brackets|\\[\s\S]|[^\[\]\\])*\]|\\[\s\S]|`+(?!`)[^`]*?`+(?!`)|``+(?=\]))){0,999}?[^\[\]\\`]*?/).replace("brackets",Me).getRegex(),Xt=g("reflink|nolink(?!\\()","g").replace("reflink",g(/^!?\[(label)\]\[(ref)\]/).replace("label",Wt).replace("ref",Se).getRegex()).replace("nolink",g(/^!?\[(ref)\](?:\[\])?/).replace("ref",Se).getRegex()).getRegex(),$e=/[hH][tT][tT][pP][sS]?|[fF][tT][pP]/,Gt=/[A-Za-z0-9._+-]+@[a-zA-Z0-9-_]+(?:\.[a-zA-Z0-9-_]*[a-zA-Z0-9])+(?![\w-])/,Ut=g(/(?:mailto:email|xmpp:email(?:\/[A-Za-z0-9@.]+)?)/).replace(/email/g,Gt).getRegex(),fe={_backpedal:B,anyPunctuation:Lt,anyPunctuationOutsideCode:Et,autolink:vt,blockSkip:mt,br:ve,code:gt,del:B,delLDelim:B,delRDelim:B,emStrongLDelim:wt,emStrongRDelimAst:Rt,emStrongRDelimUnd:_t,escape:ut,link:Qt,nolink:Nt,punctuation:dt,reflink:Ft,reflinkSearch:Xt,tag:Ot,text:kt,url:B},Kt={...fe,emStrongLDelim:yt,emStrongRDelimAst:zt,emStrongRDelimUnd:Ct,link:g(/^!?\[(label)\]\((.*?)\)/).replace("label",Y).getRegex(),reflink:g(/^!?\[(label)\]\s*\[([^\]]*)\]/).replace("label",Y).getRegex()},le={...fe,emStrongRDelimAst:At,emStrongLDelim:St,delLDelim:It,delRDelim:Bt,url:g(/^emailProtocol|^((?:protocol):\/\/|www\.)(?:[a-zA-Z0-9\-]+\.?)+[^\s<]*|^email/).replace("emailProtocol",Ut).replace("protocol",$e).replace("email",/[A-Za-z0-9._+-]+(@)[a-zA-Z0-9-_]+(?:\.[a-zA-Z0-9-_]*[a-zA-Z0-9])+(?![\w-])/).getRegex(),_backpedal:/(?:[^?!.,:;*_'"~()&]+|\([^)]*\)|&(?![a-zA-Z0-9]+;$)|[?!.,:;*_'"~)]+(?!$))+/,del:/^(~~?)(?=[^\s~])((?:\\[\s\S]|[^\\])*?(?:\\[\s\S]|[^\s~\\]))\1(?=[^~]|$)/,text:g(/^(?:[A-Za-z0-9.+-]+(?=@)|[^a-zA-Z0-9](?=emailProtocol)|(`+|~+|[^`~])(?:(?=[`~])|(?= {2,}\n)|(?=[a-zA-Z0-9.!#$%&'*+\/=?_`{\|}~-]+@)|[\s\S]*?(?:(?=[\\<!\[`*~_]|\b_|protocol:\/\/|wwwStart|$)|[^ ](?= {2,}\n)|[^a-zA-Z0-9](?=emailProtocol)|[^a-zA-Z0-9.!#$%&'*+\/=?_`{\|}~-](?=[a-zA-Z0-9.!#$%&'*+\/=?_`{\|}~-]+@))))/).replace("protocol",$e).replace(/emailProtocol/g,/(?:mailto|xmpp):/).replace("wwwStart",Ie?"(?<![^\\s*_~(])www\\.":"www\\.").getRegex()},Jt={...le,br:g(ve).replace("{2,}","*").getRegex(),text:g(le.text).replace("\\b_","\\b_| {2,}\\n").replace(/\{2,\}/g,"*").getRegex()},J={normal:de,gfm:ht,pedantic:pt},F={normal:fe,gfm:le,breaks:Jt,pedantic:Kt},Vt={"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"},ye=r=>Vt[r];function $(r,e){if(e){if(w.escapeTest.test(r))return r.replace(w.escapeReplace,ye)}else if(w.escapeTestNoEncode.test(r))return r.replace(w.escapeReplaceNoEncode,ye);return r}function Yt(r){return w.numericCharacterReference.test(r)?r.replace(w.numericCharacterReferenceOrAmpersand,(e,t,n)=>{if(t===void 0&&n===void 0)return"&amp;";let s=t===void 0?Number.parseInt(n,16):Number.parseInt(t,10);return s===0||s>1114111||s>=55296&&s<=57343?"\uFFFD":s===38?"&amp;":String.fromCodePoint(s)}):r}function Re(r){try{r=encodeURI(r).replace(w.percentDecode,"%")}catch{return null}return r}function ie(r,e){let t=r.replace(w.findPipe,(l,i,a)=>{let o=!1,p=i;for(;--p>=0&&a[p]==="\\";)o=!o;return o?"|":" |"}),n=t.split(w.splitPipe),s=0;if(n[0].trim()||n.shift(),n.length>0&&!n.at(-1)?.trim()&&n.pop(),e)if(n.length>e)n.splice(e);else for(;n.length<e;)n.push("");for(;s<n.length;s++)n[s]=n[s].trim().replace(w.slashPipe,"|");return n}function P(r,e,t){let n=r.length;if(n===0)return"";let s=0;for(;s<n;){let l=r.charAt(n-s-1);if(l===e&&!t)s++;else if(l!==e&&t)s++;else break}return r.slice(0,n-s)}function Ae(r){let e=r.split(`
`),t=e.length-1;for(;t>=0&&w.blankLine.test(e[t]);)t--;return e.length-t<=2?r:e.slice(0,t+1).join(`
`)}function ee(r){return r.trim().replace(w.multipleSpaceGlobal," ").toLowerCase().toUpperCase().toLowerCase()}function Te(r,e){if(r.indexOf(e[0])===-1&&r.indexOf(e[1])===-1)return-1;let t=0;for(let n=0;n<r.length;n++)if(r[n]==="\\")n++;else if(r[n]===e[0])t++;else if(r[n]===e[1]&&(t--,t<0))return n;return t>0?-2:-1}var M=new WeakMap;function xe(r){let e={"*":-1,_:-1},t=-1,n=r.length;for(let s=0;s<n;s++){let l=r[s];if(l!=="*"&&l!=="_"&&l!=="~")continue;let i=s===0?`
`:r[s-1],a=s+1;for(;a<n&&r[a]===l;)a++;i!==" "&&i!=="	"&&i!==`
`&&i!=="\r"&&i!=="\f"&&(l==="~"?t=s:e[l]=s),s=a-1}return{maskedSrc:r,lastPossibleEmStrongCloserIndex:e,lastPossibleDelCloserIndex:t}}function er(r,e){let t=xe(e),n=M.get(r);n?n.push(t):M.set(r,[t])}function tr(r){let e=M.get(r);e&&(e.pop(),e.length===0&&M.delete(r))}function je(r,e,t){let n=M.get(r)?.at(-1);return n&&n.maskedSrc===e?n.lastPossibleEmStrongCloserIndex[t]:xe(e).lastPossibleEmStrongCloserIndex[t]}function He(r,e){let t=M.get(r)?.at(-1);return t&&t.maskedSrc===e?t.lastPossibleDelCloserIndex:xe(e).lastPossibleDelCloserIndex}function V(r,e=0){let t=e,n="";for(let s of r)if(s==="	"){let l=4-t%4;n+=" ".repeat(l),t+=l}else n+=s,t++;return n}function rr(r){let e,t=!1;return r.map(n=>{if(t)return n;let{depth:s,expanded:l,keptIndent:i,content:a}=nr(n,e?.depth??1/0);if(e?.depth!==s&&(e=void 0),e){let p=w.blockquoteFenceClose.exec(a)?.[1];return!p||p[0]!==e.marker[0]||p.length<e.marker.length?i:(e=void 0,l)}if(t=w.blockquoteListItemStart.test(a),t)return n;let o=w.blockquoteFenceOpen.exec(a)?.[1];return o&&(e={marker:o,depth:s}),l}).join(`
`)}function nr(r,e){let t=0,n=0,s=0,l=0,i="";for(;s<e;){let c=t,u=n;for(;r[c]===" "||r[c]==="	";)u+=ze(r[c],u),c++;if(r[c]!==">"||u-l>3)break;i+=" ".repeat(u-n)+">",s++,t=c+1,n=u+1,l=r[t]===" "||r[t]==="	"?n+1:n}if(s===0)return{depth:s,expanded:r,keptIndent:r,content:r};let a="",o="";for(;(r[t]===" "||r[t]==="	")&&n<l+4;){let c=ze(r[t],n);a+=" ".repeat(c),o+=n<l&&c>1?" ".repeat(c):r[t],n+=c,t++}let p=r.slice(t);return{depth:s,expanded:i+a+p,keptIndent:i+o+p,content:" ".repeat(Math.max(0,n-l))+p}}function ze(r,e){return r==="	"?4-e%4:1}function sr(r,e){let t="";for(let n=0;n<r.length;n++){if(r[n]==="`"){let s=e.inline.code.exec(r.slice(n));if(s){t+=s[0],n+=s[0].length-1;continue}}if(r[n]==="\\"&&(r[n+1]==="["||r[n+1]==="]")){t+=r[n+1],n++;continue}t+=r[n]}return t}function _e(r,e,t,n,s){let l=e.href,i=e.title||null,a=sr(r[1],s),o=r[0].charAt(0)==="!",p=n.state.inLink,c=n.state.linkEmitted,u=n.state.inRawBlock;n.state.inLink=!0,n.state.linkEmitted=!1;let h=n.inlineTokens(a),k=n.state.linkEmitted;if(n.state.linkEmitted=c,n.state.inLink=p,!o){if(k){n.state.inRawBlock=u;return}n.state.linkEmitted=!0}return{type:o?"image":"link",raw:t,href:l,title:i,text:a,tokens:h}}function ir(r,e,t){let n=r.match(t.other.indentCodeCompensation);if(n===null)return e;let s=n[1];return e.split(`
`).map(l=>{let i=l.match(t.other.beginningSpace);if(i===null)return l;let[a]=i;return l.slice(Math.min(a.length,s.length))}).join(`
`)}function Pe(r,e,t,n){if(!e.includes("<"))return!1;for(let s=0;s<e.length;s++){if(e[s]==="\\"){s++;continue}if(e[s]==="`"){let a=n.inline.code.exec(e.slice(s));if(a){s+=a[0].length-1;continue}}if(e[s]!=="<")continue;let l=r.slice(t+s),i=n.inline.tag.exec(l)||n.inline.autolink.exec(l);if(i){if(i[0].length>e.length-s)return!0;s+=i[0].length-1}}return!1}var L=class{options;rules;lexer;constructor(r){this.options=r||v}space(r){let e=this.rules.block.newline.exec(r);if(e&&e[0].length>0)return{type:"space",raw:e[0]}}code(r){let e=this.rules.block.code.exec(r);if(e){let t=this.options.pedantic?e[0]:Ae(e[0]),n=t.replace(this.rules.other.codeRemoveIndent,"");return{type:"code",raw:t,codeBlockStyle:"indented",text:n}}}fences(r){let e=this.rules.block.fences.exec(r);if(e){let t=e[0],n=ir(t,e[3]||"",this.rules);return e[3]!==void 0&&(n===""||n.endsWith(`
`))&&(n+=`
`),{type:"code",raw:t,lang:e[2]?e[2].trim().replace(this.rules.inline.anyPunctuation,"$1"):e[2],text:n}}}heading(r){let e=this.rules.block.heading.exec(r);if(e){let t=e[2].trim();if(this.rules.other.endingHash.test(t)){let n=P(t,"#");(this.options.pedantic||!n||this.rules.other.endingSpaceTabChar.test(n))&&(t=n.trim())}return{type:"heading",raw:P(e[0],`
`),depth:e[1].length,text:t,tokens:this.lexer.inline(t)}}}hr(r){let e=this.rules.block.hr.exec(r);if(e)return{type:"hr",raw:P(e[0],`
`)}}blockquote(r){let e=this.rules.block.blockquote.exec(r);if(e){let t=P(e[0],`
`).split(`
`),n="",s="",l=[];for(;t.length>0;){let i=!1,a=[],o;for(o=0;o<t.length;o++)if(this.rules.other.blockquoteStart.test(t[o]))a.push(t[o]),i=!0;else if(!i)a.push(t[o]);else break;t=t.slice(o);let p=a.join(`
`),c=(this.lexer.state.top&&!this.lexer.state.inBlockquote&&p.includes("	")?rr(a):p).replace(this.rules.other.blockquoteMarkerWhitespace,(f,S,d)=>d.startsWith(" ")?S+" "+d.slice(1):S+V(d,S.length)).replace(this.rules.other.blockquoteSetextReplace,`
    $1`).replace(this.rules.other.blockquoteSetextReplace2,"");n=n?`${n}
${p}`:p,s=s?`${s}
${c}`:c;let u=this.lexer.state.top,h=this.lexer.state.inBlockquote;if(this.lexer.state.top=!0,this.lexer.state.inBlockquote=!0,this.lexer.blockTokens(c,l,!0),this.lexer.state.top=u,this.lexer.state.inBlockquote=h,t.length===0)break;let k=l.at(-1);if(k?.type==="code"||k?.type==="heading"||k?.type==="hr"||k?.type==="html"||k?.type==="table")break;if(k?.type==="blockquote"){let f=k,S=t.join(`
`),d=f.raw+`
`+S.replace(this.rules.other.blockquoteSetextReplace2,"");this.lexer.state.inBlockquote=!0;let x=this.blockquote(d);this.lexer.state.inBlockquote=h,l[l.length-1]=x;let R=d.substring(x.raw.length).replace(/^\n/,""),m=R?R.split(`
`).length:0,_=m?t.slice(0,-m):t;if(_.length>0&&(n=`${n}
${_.join(`
`)}`),s=s.substring(0,s.length-f.text.length)+x.text,t=t.slice(_.length),t.length>0&&this.rules.other.blockquoteStart.test(t[0]))continue;break}else if(k?.type==="list"){let f=k,S=f.raw+`
`+t.join(`
`),d=this.list(S);l[l.length-1]=d;let x=d.raw.length>f.raw.length?S.slice(f.raw.length+1,d.raw.length).split(`
`).length:0;if(x>0){let R=t.slice(0,x).join(`
`);n=`${n}
${R}`,s=`${s}
${R}`}if(t=t.slice(x),t.length>0&&!this.rules.other.blockquoteStart.test(t[0]))break;continue}}return{type:"blockquote",raw:n,tokens:l,text:s}}}list(r){let e=this.rules.block.list.exec(r);if(e){if(!this.options.pedantic&&this.lexer.state.lastToken?.type==="text"&&!this.rules.other.listInterruptsParagraph.test(r))return;let t=r,n=()=>t.length-r.length,s=e[1].trim(),l=s.length>1,i={type:"list",raw:"",ordered:l,start:l?+s.slice(0,-1):"",loose:!1,items:[]};s=l?`\\d{1,9}\\${s.slice(-1)}`:`\\${s}`,this.options.pedantic&&(s=l?s:"[*+-]");let a=this.rules.other.listItemRegex(s),o=!1;for(;r;){let u=!1,h="";if(!(e=a.exec(r))||this.rules.block.hr.test(r))break;let k=n();r=r.substring(e[0].length);let f=e[2].split(`
`,1)[0],S=e[1].length,d=this.options.pedantic?V(f,S):f.replace(this.rules.other.leadingSpaceTab,Z=>V(Z,S)),x=r.split(`
`,1)[0],R=!d.trim(),m=0;if(this.options.pedantic?(m=2,h=d.trimStart()):R?m=S+1:(m=d.search(this.rules.other.nonSpaceChar),m=m>4?1:m,h=d.slice(m),m+=S),R&&this.rules.other.blankLine.test(x)&&(r=r.substring(x.length+1),u=!0),!u){let Z=this.rules.other.nextBulletRegex(m),H=this.rules.other.hrRegex(m),U=this.rules.other.fencesBeginRegex(m),I=this.options.pedantic?this.rules.other.pedanticHeadingBeginRegex(m):this.rules.other.headingBeginRegex(m),Q=this.rules.other.htmlBeginRegex(m),K=this.rules.other.blockquoteBeginRegex(m),ne=!1;for(;r;){let me=r.split(`
`,1)[0],O;if(x=me,this.options.pedantic?(x=x.replace(this.rules.other.listReplaceNesting,"  "),O=x):O=x.replace(this.rules.other.leadingSpaceTab,A=>V(A)),U.test(x)||I.test(x)||Q.test(x)||K.test(x)||Z.test(x)||H.test(x))break;if(O.search(this.rules.other.nonSpaceChar)>=m||!x.trim())h+=`
`+O.slice(m),ne=!1;else{if(R)break;let A=d;if(!this.options.pedantic&&!h.includes(`
`)&&!d.includes("	")){let D;for(;!H.test(A)&&(D=this.rules.other.nestedBlockMarker.exec(A));)A=A.slice(D[0].length);if(!A.trim())break}if(A.replace(this.rules.other.tabCharGlobal,"    ").search(this.rules.other.nonSpaceChar)>=4||U.test(A)||I.test(A)||Q.test(A)||H.test(A))break;if(!this.options.pedantic&&!ne){let D=d.replace(this.rules.other.nestedContainerMarkers,"");if(this.rules.block.fences.test(D)||this.rules.block.heading.test(D)||this.rules.block.hr.test(D))break}let Fe=!this.options.pedantic&&/^ {0,3}(?:=+|-+) *$/.test(x)&&this.rules.block.lheading.test(`${d}
${x}`)?`    ${O.replace(/^ {0,3}/,"")}`:x;h+=`
`+Fe,ne=!0}R=!x.trim(),r=r.substring(me.length+1),d=O.slice(m)}}let _=t.slice(k,n());i.loose||(o?i.loose=!0:this.rules.other.doubleBlankLine.test(_)&&(o=!0)),i.items.push({type:"list_item",raw:_,task:!!this.options.gfm&&this.rules.other.listIsTask.test(h),loose:!1,text:h,tokens:[]})}let p=i.items.at(-1);if(p)p.raw=p.raw.trimEnd(),p.text=p.text.trimEnd();else return;i.raw=t.slice(0,n()).trimEnd();let c=[];for(let u of i.items)if(this.lexer.state.top=!1,c.push(this.lexer.inlineQueue.length),u.tokens=this.lexer.blockTokens(u.text,[]),!i.loose){let h=u.tokens.filter(f=>f.type==="space"),k=h.length>0&&h.some(f=>this.rules.other.anyLine.test(f.raw));i.loose=k}for(let u=0;u<i.items.length;u++){let h=i.items[u],k=h.tokens[0];if(h.task&&(k?.type==="text"||k?.type==="paragraph")){h.text=h.text.replace(this.rules.other.listReplaceTask,""),k.raw=k.raw.replace(this.rules.other.listReplaceTask,""),k.text=k.text.replace(this.rules.other.listReplaceTask,"");let f=this.lexer.inlineQueue;for(let d=c[u];d<f.length;d++)if(f[d].tokens===k.tokens){f[d].src=f[d].src.replace(this.rules.other.listReplaceTask,"");break}let S=this.rules.other.listTaskCheckbox.exec(h.raw);if(S){let d={type:"checkbox",raw:S[0]+" ",checked:S[0]!=="[ ]"};h.checked=d.checked,i.loose?h.tokens[0]&&["paragraph","text"].includes(h.tokens[0].type)&&"tokens"in h.tokens[0]&&h.tokens[0].tokens?(h.tokens[0].raw=d.raw+h.tokens[0].raw,h.tokens[0].text=d.raw+h.tokens[0].text,h.tokens[0].tokens.unshift(d)):h.tokens.unshift({type:"paragraph",raw:d.raw,text:d.raw,tokens:[d]}):h.tokens.unshift(d)}}else h.task&&(h.task=!1)}if(i.loose)for(let u of i.items){u.loose=!0;for(let h of u.tokens)h.type==="text"&&(h.type="paragraph")}return i}}html(r){let e=this.rules.block.html.exec(r);if(e){if(this.lexer.state.lastToken?.type==="paragraph"&&!this.rules.other.htmlBeginRegex(4).test(r))return;let t=Ae(e[0]);return{type:"html",block:!0,raw:t,pre:e[1]==="pre"||e[1]==="script"||e[1]==="style",text:t}}}def(r){let e=this.rules.block.def.exec(r);if(e){if(!this.rules.other.startAngleBracket.test(e[2])&&Te(e[2],"()")!==-1)return;let t=ee(e[1]),n=e[2]?e[2].replace(this.rules.other.hrefBrackets,"$1").replace(this.rules.inline.anyPunctuation,"$1"):"",s=e[3]?e[3].substring(1,e[3].length-1).replace(this.rules.inline.anyPunctuation,"$1"):e[3];return{type:"def",tag:t,raw:P(e[0],`
`),href:n,title:s}}}table(r){let e,t;if(this.options.gfm&&!this.options.pedantic){let i=this.rules.other.tableHeader.exec(r);if(!i||!this.rules.other.tableDelimiter.test(i[2])||(e=ie(i[1]),t=i[2].replace(this.rules.other.tableAlignChars,"").split("|"),e.length!==t.length))return}let n=this.rules.block.table.exec(r);if(!n||!this.rules.other.tableDelimiter.test(n[2]))return;e??=ie(n[1]),t??=n[2].replace(this.rules.other.tableAlignChars,"").split("|");let s=n[3]?.trim()?n[3].replace(this.rules.other.tableRowBlankLine,"").split(`
`):[],l={type:"table",raw:P(n[0],`
`),header:[],align:[],rows:[]};if(e.length===t.length){for(let i of t)this.rules.other.tableAlignRight.test(i)?l.align.push("right"):this.rules.other.tableAlignCenter.test(i)?l.align.push("center"):this.rules.other.tableAlignLeft.test(i)?l.align.push("left"):l.align.push(null);for(let i=0;i<e.length;i++)l.header.push({text:e[i],tokens:this.lexer.inline(e[i]),header:!0,align:l.align[i]});for(let i of s)l.rows.push(ie(i,l.header.length).map((a,o)=>({text:a,tokens:this.lexer.inline(a),header:!1,align:l.align[o]})));return l}}lheading(r){let e=this.rules.block.lheading.exec(r);if(e){let t=e[1].trim();return{type:"heading",raw:P(e[0],`
`),depth:e[2].charAt(0)==="="?1:2,text:t,tokens:this.lexer.inline(t)}}}paragraph(r){let e=this.rules.block.paragraph.exec(r);if(e){let t=e[1].charAt(e[1].length-1)===`
`?e[1].slice(0,-1):e[1];return{type:"paragraph",raw:e[0],text:t,tokens:this.lexer.inline(t)}}}text(r){let e=this.rules.block.text.exec(r);if(e){let t=e[0],n=e[0],s=this.rules.other.textIndentedContinuation.exec(r.slice(t.length));return s&&(t+=s[0],n+=s[0].replace(this.rules.other.codeRemoveIndent,"")),{type:"text",raw:t,text:n,tokens:this.lexer.inline(n)}}}escape(r){if(r.charCodeAt(0)!==92)return;let e=this.rules.inline.escape.exec(r);if(e)return{type:"escape",raw:e[0],text:e[1]}}tag(r){if(r.charCodeAt(0)!==60)return;let e=this.rules.inline.tag.exec(r);if(e)return!this.lexer.state.inLink&&this.rules.other.startATag.test(e[0])?this.lexer.state.inLink=!0:this.lexer.state.inLink&&this.rules.other.endATag.test(e[0])&&(this.lexer.state.inLink=!1),!this.lexer.state.inRawBlock&&this.rules.other.startPreScriptTag.test(e[0])?this.lexer.state.inRawBlock=!0:this.lexer.state.inRawBlock&&this.rules.other.endPreScriptTag.test(e[0])&&(this.lexer.state.inRawBlock=!1),{type:"html",raw:e[0],inLink:this.lexer.state.inLink,inRawBlock:this.lexer.state.inRawBlock,block:!1,text:e[0]}}link(r){if(this.lexer.state.linkParenPossible===!1)return;let e=r.charCodeAt(0);if(e!==91&&e!==33)return;let t=this.rules.inline.link.exec(r);if(t){let n=t[0].charAt(0)==="!"?2:1;if(!this.options.pedantic&&Pe(r,t[1],n,this.rules))return;let s=t[2].trim();if(!this.options.pedantic&&this.rules.other.startAngleBracket.test(s)){if(!this.rules.other.endAngleBracket.test(s))return;let o=P(s.slice(0,-1),"\\");if((s.length-o.length)%2===0)return}else{let o=Te(t[2],"()");if(o===-2)return;if(o>-1){let p=(t[0].indexOf("!")===0?5:4)+t[1].length+o;t[2]=t[2].substring(0,o),t[0]=t[0].substring(0,p).trim(),t[3]=""}}let l=P(t[0].slice(0,-1),"\\");if((t[0].length-l.length)%2===0)return;let i=t[2],a="";if(this.options.pedantic){let o=this.rules.other.pedanticHrefTitle.exec(i);o&&(i=o[1],a=o[3])}else a=t[3]?t[3].slice(1,-1):"";return i=i.trim(),this.rules.other.startAngleBracket.test(i)&&(this.options.pedantic&&!this.rules.other.endAngleBracket.test(s)?i=i.slice(1):i=i.slice(1,-1)),_e(t,{href:i&&i.replace(this.rules.inline.anyPunctuation,"$1"),title:a&&a.replace(this.rules.inline.anyPunctuation,"$1")},t[0],this.lexer,this.rules)}}reflink(r,e){let t=r.charCodeAt(0);if(t!==91&&t!==33)return;let n;if((n=this.rules.inline.reflink.exec(r))||(n=this.rules.inline.nolink.exec(r))){let s=n[0].charAt(0)==="!"?2:1;if(!this.options.pedantic&&Pe(r,n[1],s,this.rules))return;let l=e[ee(n[2]||n[1])];if(!l){let i=n[0].charAt(0);return{type:"text",raw:i,text:i}}return _e(n,l,n[0],this.lexer,this.rules)}}emStrong(r,e,t=""){let n=this.rules.inline.emStrongLDelim.exec(r);if(!n||!n[1]&&!n[2]&&!n[3]&&!n[4])return;let s=n[0][0],l=t===s,i=e.length-r.length,a=i;for(;!this.options.pedantic&&a>0&&e[a-1]===s;)a--;let o=[...e.slice(Math.max(0,a-2),a)].at(-1)??"",p=o==="*"||o==="_"||!!this.rules.inline.punctuation.exec(o);a<i&&(t=o);let c=a<i?p:t==="*"||t==="_"||!!this.rules.inline.punctuation.exec(t);if(n[4]&&t.match(this.rules.other.unicodeAlphaNumeric))return;let u=n[1]||n[3]||"";if(!u||!t||c){let h=[...n[0]].length-1,k,f,S=h,d=0,x=i-a+h,R=!this.options.pedantic&&!!o.trim()&&(!!u||s==="*"&&!p);if(s!=="*"&&s!=="_")return;let m=s==="*"?this.rules.inline.emStrongRDelimAst:this.rules.inline.emStrongRDelimUnd,_=je(this,e,s),Z=e.length-r.length+h;if(_<Z)return;e=e.slice(-1*r.length+h);let H=_-Z;for(m.lastIndex=0;(n=m.exec(e))!==null&&!(n.index>H);){if(k=n[1]||n[2]||n[3]||n[4]||n[5]||n[6],!k)continue;if(f=[...k].length,n[3]||n[4]){S+=f;continue}else if((n[5]||n[6]||R)&&x%3&&!((x+f)%3)){if(l&&(n[5]||n[6]))break;d+=f;continue}if(S-=f,S>0)continue;f=Math.min(f,f+S+d);let U=[...n[0]][0].length,I=r.slice(0,h+n.index+U+f);if(Math.min(h,f)%2){let K=I.slice(1,-1);return{type:"em",raw:I,text:K,tokens:this.lexer.inlineTokens(K)}}let Q=I.slice(2,-2);return{type:"strong",raw:I,text:Q,tokens:this.lexer.inlineTokens(Q)}}}}codespan(r){if(r.charCodeAt(0)!==96)return;let e=this.rules.inline.code.exec(r);if(e){let t=e[2].replace(this.rules.other.newLineCharGlobal," "),n=this.rules.other.nonSpaceChar.test(t),s=this.rules.other.startingSpaceChar.test(t)&&this.rules.other.endingSpaceChar.test(t);return n&&s&&(t=t.substring(1,t.length-1)),{type:"codespan",raw:e[0],text:t}}}br(r){let e=r.charCodeAt(0);if(e!==32&&e!==92&&e!==10)return;let t=this.rules.inline.br.exec(r);if(t)return{type:"br",raw:t[0]}}del(r,e,t=""){if(r.charCodeAt(0)!==126)return;let n=this.rules.inline.delLDelim.exec(r);if(n&&(!n[1]||!t||this.rules.inline.punctuation.exec(t))){let s=[...n[0]].length-1,l,i,a=s,o=this.rules.inline.delRDelim,p=He(this,e),c=e.length-r.length+s;if(p<c)return;e=e.slice(-1*r.length+s);let u=p-c;for(o.lastIndex=0;(n=o.exec(e))!==null&&!(n.index>u);){if(l=n[1]||n[2]||n[3]||n[4]||n[5]||n[6],!l||(i=[...l].length,i!==s))continue;if(n[3]||n[4]){a+=i;continue}if(a-=i,a>0)continue;i=Math.min(i,i+a);let h=[...n[0]][0].length,k=r.slice(0,s+n.index+h+i),f=k.slice(s,-s);return{type:"del",raw:k,text:f,tokens:this.lexer.inlineTokens(f)}}}}autolink(r){if(r.charCodeAt(0)!==60)return;let e=this.rules.inline.autolink.exec(r);if(e){let t,n;return e[2]==="@"?(t=e[1],n="mailto:"+t):(t=e[1],n=t),{type:"link",raw:e[0],text:t,href:n,autolink:!0,tokens:[{type:"text",raw:t,text:t}]}}}url(r){let e;if(e=this.rules.inline.url.exec(r)){let t,n;if(e[2]==="@")t=e[0],n="mailto:"+t;else{let s;do s=e[0],e[0]=this.rules.inline._backpedal.exec(e[0])?.[0]??"";while(s!==e[0]);t=e[0],e[1]==="www."?n="http://"+e[0]:n=e[0]}return{type:"link",raw:e[0],text:t,href:n,autolink:!0,tokens:[{type:"text",raw:t,text:t}]}}}inlineText(r){let e=this.rules.inline.text.exec(r);if(e){let t=this.lexer.state.inRawBlock;return{type:"text",raw:e[0],text:t?e[0]:Yt(e[0]),escaped:t}}}},y=class ae{tokens;options;state;inlineQueue;tokenizer;constructor(e){this.tokens=[],this.tokens.links=Object.create(null),this.options=e||v,this.options.tokenizer=this.options.tokenizer||new L,this.tokenizer=this.options.tokenizer,this.tokenizer.options=this.options,this.tokenizer.lexer=this,this.inlineQueue=[],this.state={inLink:!1,inRawBlock:!1,linkEmitted:!1,linkParenPossible:!0,top:!0,inBlockquote:!1};let t={other:w,block:J.normal,inline:F.normal};this.options.pedantic?(t.block=J.pedantic,t.inline=F.pedantic):this.options.gfm&&(t.block=J.gfm,this.options.breaks?t.inline=F.breaks:t.inline=F.gfm),this.tokenizer.rules=t}static get rules(){return{block:J,inline:F}}static lex(e,t){return new ae(t).lex(e)}static lexInline(e,t){return new ae(t).inlineTokens(e)}lex(e){e=e.replace(w.carriageReturn,`
`),this.blockTokens(e,this.tokens);for(let t=0;t<this.inlineQueue.length;t++){let n=this.inlineQueue[t];this.state.inRawBlock=!1,this.inlineTokens(n.src,n.tokens)}return this.inlineQueue=[],this.tokens}blockTokens(e,t=[],n=!1){this.tokenizer.lexer=this;let s=this.state.lastToken;this.options.pedantic&&(e=e.replace(w.tabCharGlobal,"    ").replace(w.spaceLine,""));let l=1/0,i,a=this.options.gfm&&!this.options.pedantic&&this.tokenizer.paragraph===L.prototype.paragraph;for(;e;){if(e.length<l)l=e.length;else{this.infiniteLoopError(e.charCodeAt(0));break}this.state.lastToken=t.at(-1);let o;if(this.options.extensions?.block?.some(c=>(o=c.call({lexer:this},e,t))?(e=e.substring(o.raw.length),t.push(o),!0):!1))continue;if(o=this.tokenizer.space(e)){e=e.substring(o.raw.length);let c=t.at(-1);o.raw.length===1&&c!==void 0?c.raw+=`
`:t.push(o);continue}if(o=this.tokenizer.code(e)){e=e.substring(o.raw.length);let c=t.at(-1);c?.type==="paragraph"||c?.type==="text"?(c.raw+=(c.raw.endsWith(`
`)?"":`
`)+o.raw,c.text+=`
`+o.text,this.inlineQueue.at(-1).src=c.text):t.push(o);continue}if(o=this.tokenizer.fences(e)){e=e.substring(o.raw.length),t.push(o);continue}if(o=this.tokenizer.heading(e)){e=e.substring(o.raw.length),t.push(o);continue}if(o=this.tokenizer.hr(e)){e=e.substring(o.raw.length),t.push(o);continue}if(o=this.tokenizer.blockquote(e)){e=e.substring(o.raw.length),t.push(o);continue}if(o=this.tokenizer.list(e)){e=e.substring(o.raw.length),t.push(o);continue}if(o=this.tokenizer.html(e)){e=e.substring(o.raw.length),t.push(o);continue}if(o=this.tokenizer.def(e)){e=e.substring(o.raw.length);let c=t.at(-1);c?.type==="paragraph"||c?.type==="text"?(c.raw+=(c.raw.endsWith(`
`)?"":`
`)+o.raw,c.text+=`
`+o.raw,this.inlineQueue.at(-1).src=c.text):(this.tokens.links[o.tag]||(this.tokens.links[o.tag]={href:o.href,title:o.title}),t.push(o));continue}if(o=this.tokenizer.table(e)){e=e.substring(o.raw.length),t.push(o);continue}if(o=this.tokenizer.lheading(e)){e=e.substring(o.raw.length),t.push(o);continue}let p=e;if(this.options.extensions?.startBlock){let c=1/0,u=e.slice(1),h;this.options.extensions.startBlock.forEach(k=>{h=k.call({lexer:this},u),typeof h=="number"&&h>=0&&(c=Math.min(c,h))}),c<1/0&&c>=0&&(p=e.substring(0,c+1))}if(this.state.top&&(o=this.tokenizer.paragraph(p))){let c=t.at(-1);(n||c===i&&a)&&c?.type==="paragraph"?(c.raw+=(c.raw.endsWith(`
`)?"":`
`)+o.raw,c.text+=`
`+o.text,this.inlineQueue.pop(),this.inlineQueue.at(-1).src=c.text,i=c):(t.push(o),i=o),n=p.length!==e.length,e=e.substring(o.raw.length);continue}if(o=this.tokenizer.text(e)){e=e.substring(o.raw.length);let c=t.at(-1);c?.type==="text"?(c.raw+=(c.raw.endsWith(`
`)?"":`
`)+o.raw,c.text+=`
`+o.text,this.inlineQueue.pop(),this.inlineQueue.at(-1).src=c.text):t.push(o);continue}if(e){this.infiniteLoopError(e.charCodeAt(0));break}}return this.state.top=!0,this.state.lastToken=s,t}inline(e,t=[]){return this.inlineQueue.push({src:e,tokens:t}),t}linkInText(e){if(!e.includes("["))return!1;let t=this.tokenizer.rules.inline.link;for(let n of e.matchAll(this.tokenizer.rules.inline.blockSkip))if(t.test(n[0])&&e.charAt(n.index-1)!=="!")return!0;for(let n of e.matchAll(this.tokenizer.rules.inline.reflinkSearch)){let s=n[0],l=s.lastIndexOf("[");if(!(s.charAt(0)==="!"||!Object.hasOwn(this.tokens.links,ee(s.slice(l+1,-1))))&&!(l>1&&this.linkInText(s.slice(1,l-1))))return!0}return!1}inlineTokens(e,t=[]){this.tokenizer.lexer=this;let n=this.state.linkParenPossible;this.state.linkParenPossible=e.includes(")");try{return this.#t(e,t)}finally{this.state.linkParenPossible=n}}#t(e,t){let n=e.includes("*")||e.includes("_")||e.includes("~"),s=n||this.options.hooks?.emStrongMask||this.tokenizer.emStrong!==L.prototype.emStrong||this.tokenizer.del!==L.prototype.del?this.#n(e):e;if(!n)return this.#e(e,s,t);er(this.tokenizer,s);try{return this.#e(e,s,t)}finally{tr(this.tokenizer)}}#e(e,t,n){let s=!1,l="",i=1/0;for(;e;){if(e.length<i)i=e.length;else{this.infiniteLoopError(e.charCodeAt(0));break}s||(l=""),s=!1;let a;if(this.options.extensions?.inline?.some(c=>(a=c.call({lexer:this},e,n))?(e=e.substring(a.raw.length),n.push(a),!0):!1))continue;if(a=this.tokenizer.escape(e)){e=e.substring(a.raw.length),n.push(a);continue}if(a=this.tokenizer.tag(e)){e=e.substring(a.raw.length),n.push(a);continue}if(a=this.tokenizer.link(e)){e=e.substring(a.raw.length),n.push(a);continue}if(a=this.tokenizer.reflink(e,this.tokens.links)){e=e.substring(a.raw.length);let c=n.at(-1);a.type==="text"&&c?.type==="text"?(c.raw+=a.raw,c.text+=a.text):n.push(a);continue}let o=e[0];if(o==="*"||o==="_"){let c=t.length-e.length;if(je(this.tokenizer,t,o)<=c){let u=1;for(;u<e.length&&e.charCodeAt(u)===o.charCodeAt(0);)u++;let h=e.substring(0,u),k=n.at(-1);k?.type==="text"&&!k.escaped?(k.raw+=h,k.text+=h):n.push({type:"text",raw:h,text:h,escaped:!1}),e=e.substring(u),l=o,s=!0;continue}}else if(o==="~"){let c=t.length-e.length;if(He(this.tokenizer,t)<=c){let u=1;for(;u<e.length&&e.charCodeAt(u)===126;)u++;let h=e.substring(0,u),k=n.at(-1);k?.type==="text"&&!k.escaped?(k.raw+=h,k.text+=h):n.push({type:"text",raw:h,text:h,escaped:!1}),e=e.substring(u),l=o,s=!0;continue}}if(a=this.tokenizer.emStrong(e,t,l)){e=e.substring(a.raw.length),n.push(a);continue}if(a=this.tokenizer.codespan(e)){e=e.substring(a.raw.length),n.push(a);continue}if(a=this.tokenizer.br(e)){e=e.substring(a.raw.length),n.push(a);continue}if(a=this.tokenizer.del(e,t,l)){e=e.substring(a.raw.length),n.push(a);continue}if(a=this.tokenizer.autolink(e)){e=e.substring(a.raw.length),n.push(a);continue}if(!this.state.inLink&&(a=this.tokenizer.url(e))){e=e.substring(a.raw.length),n.push(a);continue}let p=e;if(this.options.extensions?.startInline){let c=1/0,u=e.slice(1),h;this.options.extensions.startInline.forEach(k=>{h=k.call({lexer:this},u),typeof h=="number"&&h>=0&&(c=Math.min(c,h))}),c<1/0&&c>=0&&(p=e.substring(0,c+1))}if(a=this.tokenizer.inlineText(p)){e=e.substring(a.raw.length),a.raw.slice(-1)!=="_"&&(l=a.raw.slice(-1)),s=!0;let c=n.at(-1);c?.type==="text"?(c.raw+=a.raw,c.text+=a.text):n.push(a);continue}if(e){this.infiniteLoopError(e.charCodeAt(0));break}}return n}#r(e){let{blockSkip:t,tag:n,autolink:s}=this.tokenizer.rules.inline,l="",i=0,a;for(t.lastIndex=0;a=t.exec(e);){let o=a.index+(a[2]?a[2].length:0),p=a.index+a[0].length;if(e.charAt(o)==="<"){let c=e.slice(o),u=n.exec(c)||s.exec(c);if(!u){t.lastIndex=o+1;continue}p=o+u[0].length,t.lastIndex=p}l+=e.slice(i,o)+"["+"a".repeat(p-o-2)+"]",i=p}return l+e.slice(i)}#n(e){let t=e;if(this.tokens.links&&e.includes("[")){let n=this.tokenizer.rules.inline.reflinkSearch,s=l=>{let i=l.lastIndexOf("[");if(!Object.hasOwn(this.tokens.links,ee(l.slice(i+1,-1))))return l;if(i>1&&l.charAt(0)!=="!"){let a=l.slice(1,i-1);if(this.linkInText(a))return"["+a.replace(n,s)+"]["+"a".repeat(l.length-i-2)+"]"}return"["+"a".repeat(l.length-2)+"]"};t=t.replace(n,s)}return t=t.replace(this.tokenizer.rules.inline.anyPunctuationOutsideCode,(n,s,l)=>l?"+".repeat(n.length):s?s+n.slice(s.length,-s.length).replace(/`/g,"+")+s:n),t=this.#r(t),t=this.options.hooks?.emStrongMask?.call({lexer:this},t)??t,t}infiniteLoopError(e){let t="Infinite loop on byte: "+e;if(this.options.silent)console.error(t);else throw new Error(t)}};function Qe(r){return r.map(e=>e.type==="codespan"||e.type==="escape"?{...e,text:$(e.text,!0)}:"tokens"in e&&e.tokens?{...e,tokens:Qe(e.tokens)}:e)}var te=class{options;parser;constructor(r){this.options=r||v}space(r){return""}code({text:r,lang:e,escaped:t}){let n=(e||"").match(w.notSpaceStart)?.[0],s=r?r.replace(w.endingNewline,"")+`
`:"";return n?'<pre><code class="language-'+$(n)+'">'+(t?s:$(s,!0))+`</code></pre>
`:"<pre><code>"+(t?s:$(s,!0))+`</code></pre>
`}blockquote({tokens:r}){return`<blockquote>
${this.parser.parse(r)}</blockquote>
`}html({text:r}){return r}def(r){return""}heading({tokens:r,depth:e}){return`<h${e}>${this.parser.parseInline(r)}</h${e}>
`}hr(r){return`<hr>
`}list(r){let e=r.ordered,t=r.start,n="";for(let i=0;i<r.items.length;i++){let a=r.items[i];n+=this.listitem(a)}let s=e?"ol":"ul",l=e&&t!==1?' start="'+t+'"':"";return"<"+s+l+`>
`+n+"</"+s+`>
`}listitem(r){return`<li>${this.parser.parse(r.tokens)}</li>
`}checkbox({checked:r}){return"<input "+(r?'checked="" ':"")+'disabled="" type="checkbox"> '}paragraph({tokens:r}){return`<p>${this.parser.parseInline(r)}</p>
`}table(r){let e="",t="";for(let s=0;s<r.header.length;s++)t+=this.tablecell(r.header[s]);e+=this.tablerow({text:t});let n="";for(let s=0;s<r.rows.length;s++){let l=r.rows[s];t="";for(let i=0;i<l.length;i++)t+=this.tablecell(l[i]);n+=this.tablerow({text:t})}return n&&(n=`<tbody>${n}</tbody>`),`<table>
<thead>
`+e+`</thead>
`+n+`</table>
`}tablerow({text:r}){return`<tr>
${r}</tr>
`}tablecell(r){let e=this.parser.parseInline(r.tokens),t=r.header?"th":"td";return(r.align?`<${t} align="${r.align}">`:`<${t}>`)+e+`</${t}>
`}strong({tokens:r}){return`<strong>${this.parser.parseInline(r)}</strong>`}em({tokens:r}){return`<em>${this.parser.parseInline(r)}</em>`}codespan({text:r}){return`<code>${$(r,!0)}</code>`}br(r){return"<br>"}del({tokens:r}){return`<del>${this.parser.parseInline(r)}</del>`}link({href:r,title:e,text:t,tokens:n,autolink:s}){let l=s?$(t,!0):this.parser.parseInline(n),i=Re(r);if(i===null)return l;r=$(i,s);let a='<a href="'+r+'"';return e&&(a+=' title="'+$(e)+'"'),a+=">"+l+"</a>",a}image({href:r,title:e,text:t,tokens:n}){n&&(t=this.parser.parseInline(Qe(n),this.parser.textRenderer));let s=Re(r);if(s===null)return $(t);r=s;let l=`<img src="${$(r)}" alt="${$(t)}"`;return e&&(l+=` title="${$(e)}"`),l+=">",l}text(r){return"tokens"in r&&r.tokens?this.parser.parseInline(r.tokens):"escaped"in r&&r.escaped?r.text:$(r.text)}},be=class{parser;strong({text:r,tokens:e}){return e?this.parser.parseInline(e,this):r}em({text:r,tokens:e}){return e?this.parser.parseInline(e,this):r}codespan({text:r}){return r}del({text:r,tokens:e}){return e?this.parser.parseInline(e,this):r}html({text:r}){return r}text({text:r}){return r}link({text:r,tokens:e}){return e?this.parser.parseInline(e,this):r}image({text:r,tokens:e}){return e?this.parser.parseInline(e,this):r}br(){return`
`}checkbox({raw:r}){return r}},T=class oe{options;renderer;textRenderer;constructor(e){this.options=e||v,this.options.renderer=this.options.renderer||new te,this.renderer=this.options.renderer,this.renderer.options=this.options,this.renderer.parser=this,this.textRenderer=new be,this.textRenderer.parser=this}static parse(e,t){return new oe(t).parse(e)}static parseInline(e,t){return new oe(t).parseInline(e)}parse(e){this.renderer.parser=this;let t="";for(let n=0;n<e.length;n++){let s=e[n],l=this.options.extensions?.renderers;if(l&&Object.hasOwn(l,s.type)&&l[s.type]){let a=s,o=l[a.type].call({parser:this},a);if(o!==!1||!["space","hr","heading","code","table","blockquote","list","checkbox","html","def","paragraph","text"].includes(a.type)){t+=o===!1?"":o??"";continue}}let i=s;switch(i.type){case"space":{t+=this.renderer.space(i);break}case"hr":{t+=this.renderer.hr(i);break}case"heading":{t+=this.renderer.heading(i);break}case"code":{t+=this.renderer.code(i);break}case"table":{t+=this.renderer.table(i);break}case"blockquote":{t+=this.renderer.blockquote(i);break}case"list":{t+=this.renderer.list(i);break}case"checkbox":{t+=this.renderer.checkbox(i);break}case"html":{t+=this.renderer.html(i);break}case"def":{t+=this.renderer.def(i);break}case"paragraph":{t+=this.renderer.paragraph(i);break}case"text":{t+=this.renderer.text(i);break}default:{let a='Token with "'+i.type+'" type was not found.';if(this.options.silent)return console.error(a),"";throw new Error(a)}}}return t}parseInline(e,t=this.renderer){this.renderer.parser=this;let n="";for(let s=0;s<e.length;s++){let l=e[s],i=this.options.extensions?.renderers;if(i&&Object.hasOwn(i,l.type)&&i[l.type]){let o=i[l.type].call({parser:this},l);if(o!==!1||!["escape","html","link","image","checkbox","strong","em","codespan","br","del","text"].includes(l.type)){n+=o===!1?"":o??"";continue}}let a=l;switch(a.type){case"escape":{n+=t.text(a);break}case"html":{n+=t.html(a);break}case"link":{n+=t.link(a);break}case"image":{n+=t.image(a);break}case"checkbox":{n+=t.checkbox(a);break}case"strong":{n+=t.strong(a);break}case"em":{n+=t.em(a);break}case"codespan":{n+=t.codespan(a);break}case"br":{n+=t.br(a);break}case"del":{n+=t.del(a);break}case"text":{n+=t.text(a);break}default:{let o='Token with "'+a.type+'" type was not found.';if(this.options.silent)return console.error(o),"";throw new Error(o)}}}return n}},N=class{options;block;constructor(r){this.options=r||v}static passThroughHooks=new Set(["preprocess","postprocess","processAllTokens","emStrongMask"]);static passThroughHooksRespectAsync=new Set(["preprocess","postprocess","processAllTokens"]);preprocess(r){return r}postprocess(r){return r}processAllTokens(r){return r}emStrongMask(r){return r}provideLexer(r=this.block){return r?y.lex:y.lexInline}provideParser(r=this.block){return r?T.parse:T.parseInline}};function C(r,e){if(Array.isArray(e))for(let t=0;t<e.length;t++)r.push(e[t]);else r.push(e)}var lr=class{defaults=ce();options=this.setOptions;parse=this.parseMarkdown(!0);parseInline=this.parseMarkdown(!1);Parser=T;Renderer=te;TextRenderer=be;Lexer=y;Tokenizer=L;Hooks=N;constructor(...r){this.use(...r)}walkTokens(r,e){let t=[];for(let n of r)switch(C(t,e.call(this,n)),n.type){case"table":{let s=n;for(let l of s.header)C(t,this.walkTokens(l.tokens,e));for(let l of s.rows)for(let i of l)C(t,this.walkTokens(i.tokens,e));break}case"list":{let s=n;C(t,this.walkTokens(s.items,e));break}default:{let s=n;this.defaults.extensions?.childTokens?.[s.type]?this.defaults.extensions.childTokens[s.type].forEach(l=>{if(s[l]){let i=s[l].flat(1/0);C(t,this.walkTokens(i,e))}}):s.tokens&&C(t,this.walkTokens(s.tokens,e))}}return t}use(...r){let e=this.defaults.extensions||{renderers:Object.create(null),childTokens:Object.create(null)};return r.forEach(t=>{let n={...t};if(n.async=this.defaults.async||n.async||!1,t.extensions&&(t.extensions.forEach(s=>{if(!s.name)throw new Error("extension name required");if("renderer"in s){let l=e.renderers[s.name];l?e.renderers[s.name]=function(...i){let a=s.renderer.apply(this,i);return a===!1&&(a=l.apply(this,i)),a}:e.renderers[s.name]=s.renderer}if("tokenizer"in s){if(!s.level||s.level!=="block"&&s.level!=="inline")throw new Error("extension level must be 'block' or 'inline'");let l=e[s.level];l?l.unshift(s.tokenizer):e[s.level]=[s.tokenizer],s.start&&(s.level==="block"?e.startBlock?e.startBlock.push(s.start):e.startBlock=[s.start]:s.level==="inline"&&(e.startInline?e.startInline.push(s.start):e.startInline=[s.start]))}"childTokens"in s&&s.childTokens&&(e.childTokens[s.name]=s.childTokens)}),n.extensions=e),t.renderer){let s=this.defaults.renderer||new te(this.defaults);for(let l in t.renderer){if(!(l in s))throw new Error(`renderer '${l}' does not exist`);if(["options","parser"].includes(l))continue;let i=l,a=t.renderer[i],o=s[i];s[i]=(...p)=>{let c=a.apply(s,p);return c===!1&&(c=o.apply(s,p)),c===!1?"":c??""}}n.renderer=s}if(t.tokenizer){let s=this.defaults.tokenizer||new L(this.defaults);for(let l in t.tokenizer){if(!(l in s))throw new Error(`tokenizer '${l}' does not exist`);if(["options","rules","lexer"].includes(l))continue;let i=l,a=t.tokenizer[i],o=s[i];s[i]=(...p)=>{let c=a.apply(s,p);return c===!1&&(c=o.apply(s,p)),c}}n.tokenizer=s}if(t.hooks){let s=this.defaults.hooks||new N;for(let l in t.hooks){if(!(l in s))throw new Error(`hook '${l}' does not exist`);if(["options","block"].includes(l))continue;let i=l,a=t.hooks[i],o=s[i];N.passThroughHooks.has(l)?s[i]=p=>{if(s.options.async&&N.passThroughHooksRespectAsync.has(l))return(async()=>{let u=await a.call(s,p);return o.call(s,u)})();let c=a.call(s,p);return o.call(s,c)}:s[i]=(...p)=>{if(s.options.async)return(async()=>{let u=await a.apply(s,p);return u===!1&&(u=await o.apply(s,p)),u})();let c=a.apply(s,p);return c===!1&&(c=o.apply(s,p)),c}}n.hooks=s}if(t.walkTokens){let s=this.defaults.walkTokens,l=t.walkTokens;n.walkTokens=function(i){let a=[];return C(a,l.call(this,i)),s&&C(a,s.call(this,i)),a}}this.defaults={...this.defaults,...n}}),this}setOptions(r){return this.defaults={...this.defaults,...r},this}lexer(r,e){return y.lex(r,e??this.defaults)}parser(r,e){return T.parse(r,e??this.defaults)}parseMarkdown(r){return(e,t)=>{let n={...t},s={...this.defaults,...n},l=this.onError(!!s.silent,!!s.async);if(this.defaults.async===!0&&n.async===!1)return l(new Error("marked(): The async option was set to true by an extension. Remove async: false from the parse options object to return a Promise."));if(typeof e>"u"||e===null)return l(new Error("marked(): input parameter is undefined or null"));if(typeof e!="string")return l(new Error("marked(): input parameter is of type "+Object.prototype.toString.call(e)+", string expected"));if(s.hooks&&(s.hooks.options=s,s.hooks.block=r),s.async)return(async()=>{let i=s.hooks?await s.hooks.preprocess(e):e,a=await(s.hooks?await s.hooks.provideLexer(r):r?y.lex:y.lexInline)(i,s),o=s.hooks?await s.hooks.processAllTokens(a):a;s.walkTokens&&await Promise.all(this.walkTokens(o,s.walkTokens));let p=await(s.hooks?await s.hooks.provideParser(r):r?T.parse:T.parseInline)(o,s);return s.hooks?await s.hooks.postprocess(p):p})().catch(l);try{s.hooks&&(e=s.hooks.preprocess(e));let i=(s.hooks?s.hooks.provideLexer(r):r?y.lex:y.lexInline)(e,s);s.hooks&&(i=s.hooks.processAllTokens(i)),s.walkTokens&&this.walkTokens(i,s.walkTokens);let a=(s.hooks?s.hooks.provideParser(r):r?T.parse:T.parseInline)(i,s);return s.hooks&&(a=s.hooks.postprocess(a)),a}catch(i){return l(i)}}}onError(r,e){return t=>{if(t.message+=`
Please report this to https://github.com/markedjs/marked.`,r){let n="<p>An error occurred:</p><pre>"+$(t.message+"",!0)+"</pre>";return e?Promise.resolve(n):n}if(e)return Promise.reject(t);throw t}}},E=new lr;function b(r,e){return E.parse(r,e)}b.options=b.setOptions=function(r){return E.setOptions(r),b.defaults=E.defaults,Ce(b.defaults),b};b.getDefaults=ce;b.defaults=v;function ar(...r){return E.use(...r),b.defaults=E.defaults,Ce(b.defaults),b}b.use=ar;b.walkTokens=function(r,e){return E.walkTokens(r,e)};b.parseInline=E.parseInline;b.Parser=T;b.parser=T.parse;b.Renderer=te;b.TextRenderer=be;b.Lexer=y;b.lexer=y.lex;b.Tokenizer=L;b.Hooks=N;b.parse=b;var hr=b.options,pr=b.setOptions,ur=b.walkTokens,gr=b.parseInline;var kr=T.parse,dr=y.lex;return Ke(or);})();
