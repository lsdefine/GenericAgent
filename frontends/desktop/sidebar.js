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
  const { h, Fragment, useState, useRef, useEffect, useCallback, Dropdown, Modal, Codicon } = runtime;
  const { renameSession, deleteSession, pinSession } = actions;
  const [menuOpen, setMenuOpen] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [renameValue, setRenameValue] = useState("");
  const inputRef = useRef(null);
  useEffect(() => {
    if (renaming) {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [renaming]);
  const handleRenameStart = useCallback(() => {
    setRenameValue(session.title || "");
    setRenaming(true);
    setMenuOpen(false);
  }, [session.title]);
  const handleRenameConfirm = useCallback(() => {
    const trimmed = renameValue.trim();
    if (trimmed && trimmed !== session.title) {
      renameSession(session.id, trimmed);
    }
    setRenaming(false);
  }, [renameValue, session.id, session.title, renameSession]);
  const handleRenameCancel = useCallback(() => {
    setRenaming(false);
  }, []);
  const handleRenameKeyDown = useCallback((e) => {
    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
    if (e.key === "Enter") {
      e.preventDefault();
      handleRenameConfirm();
    } else if (e.key === "Escape") {
      e.preventDefault();
      handleRenameCancel();
    }
  }, [handleRenameConfirm, handleRenameCancel]);
  const handlePin = useCallback(() => {
    setMenuOpen(false);
    setTimeout(() => pinSession(session.id, !session.pinned), 0);
  }, [session.id, session.pinned, pinSession]);
  const handleDelete = useCallback(() => {
    setMenuOpen(false);
    setTimeout(() => {
      Modal.confirm({
        title: t("session.delete"),
        content: t("session.deleteConfirm"),
        okType: "danger",
        onOk: () => deleteSession(session.id)
      });
    }, 0);
  }, [session.id, deleteSession, t]);
  const menu = h(Dropdown.Menu, { className: "ga-session-menu" }, h(Dropdown.Item, { onClick: handleRenameStart }, h(Codicon, { name: "edit", size: "0.875rem" }), h("span", null, t("session.rename"))), h(Dropdown.Item, { onClick: handlePin }, h(Codicon, { name: "pin", size: "0.875rem" }), h("span", null, session.pinned ? t("session.unpin") : t("session.pin"))), h(Dropdown.Item, { type: "danger", onClick: handleDelete }, h(Codicon, { name: "trash", size: "0.875rem" }), h("span", null, t("session.delete"))));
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
        onKeyDown: handleRenameKeyDown,
        onBlur: handleRenameConfirm,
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
      h(
        Dropdown,
        {
          trigger: "click",
          position: "bottomRight",
          visible: menuOpen,
          onVisibleChange: setMenuOpen,
          render: menu
        },
        h(
          "button",
          {
            type: "button",
            className: "ga-session-actions-btn",
            onClick: (e) => e.stopPropagation(),
            "aria-label": "Session actions"
          },
          h(Codicon, { name: "kebab-vertical", size: "0.875rem" })
        )
      )
    ))
  );
}
function SessionSectionHeader({ runtime, label, count, open: controlledOpen, onToggle, onAction, defaultOpen = true }) {
  const { h, useState, Codicon } = runtime;
  const [internalOpen, setInternalOpen] = useState(defaultOpen);
  const isOpen = controlledOpen ?? internalOpen;
  function toggle() {
    const next = !isOpen;
    setInternalOpen(next);
    onToggle?.(next);
  }
  function handleAction(e) {
    e.stopPropagation();
    onAction?.();
  }
  return h("div", { className: "ga-section-header", onClick: toggle }, h("span", { className: "ga-section-dot" }), h("span", { className: "ga-section-label" }, label), h("span", { className: "ga-section-count" }, count), h("span", { className: `ga-section-chevron${isOpen ? " open" : ""}` }, h(Codicon, { name: "chevron-right", size: "0.625rem" })), onAction && h("button", { type: "button", className: "ga-section-action", onClick: handleAction }, h(Codicon, { name: "add", size: "0.75rem" })));
}
const NAV_ITEMS = [
  { key: "services", icon: "symbol-misc", textKey: "nav.services" },
  { key: "collab", icon: "robot", textKey: "nav.collab" },
  { key: "token", icon: "graph", textKey: "nav.token" }
];
const apiVersion = 1;
// Directory polling never loads message or step bodies. Controls target one selected peer.
const hubBase = 'http://127.0.0.1:14168/remote-hub/';
async function hubGet(route, params, signal) {
  const r = await fetch(hubBase + route + '?' + new URLSearchParams(params), {signal, cache:'no-store'});
  if (!r.ok) throw Error('Hub unavailable');
  return r.json();
}
function useVisiblePoll(runtime, tick, delay, revision=0) {
  runtime.useEffect(() => {
    const ac = new AbortController(); let timer, busy = false;
    async function poll() {
      clearTimeout(timer);
      if (busy || document.hidden || ac.signal.aborted) return;
      busy = true;
      try { await tick(ac.signal); } finally {
        busy = false;
        if (!ac.signal.aborted && !document.hidden) timer = setTimeout(poll, delay());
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
function RemoteList({runtime, actions, state, search, lang}) {
  const {h, useState} = runtime;
  const [result, setResult] = useState({rows:[]}), [open,setOpen] = useState(true), [folded,fold]=useState({});
  useVisiblePoll(runtime, async signal => {
    try { const d = await hubGet('sessions', {}, signal); if (!signal.aborted) setResult(d); }
    catch { if (!signal.aborted) setResult({rows:[]}); }
  }, () => 20000);
  if (!result.rows.length) return null;
  const rows = result.rows.filter(r => `${r.title} ${r.name}`.toLowerCase().includes(search.trim().toLowerCase()));
  if (!rows.length) return null;
  const groups = new Map();
  for (const r of rows) { if (!groups.has(r.hub)) groups.set(r.hub, []); groups.get(r.hub).push(r); }
  return h('section',{className:'ga-remote-list'},h(SessionSectionHeader,{runtime,label:lang==='en'?'Remote Hub':'远端 Hub',count:rows.length,open,onToggle:setOpen}),
    (open || search) && [...groups].map(([hub,peers])=>h('div',{key:hub},h('button',{type:'button',className:'ga-remote-machine','aria-expanded':!folded[hub]||!!search,onClick:()=>fold(f=>({...f,[hub]:!f[hub]}))},remoteIcon(h,folded[hub]&&!search?'right':'down'),remoteIcon(h,'monitor'),h('span',{title:hub},hub)), (!folded[hub]||search) && peers.map(r=>h('button',{
      key:r.name,type:'button',title:r.name,className:'ga-session-item'+(state.activePage==='external'&&state.externalPage?.params?.name===r.name?' active':''),
      onClick:()=>actions.openPage('remoteHub',{...r,scope:result.scope})}, h('span',{className:'ga-session-content'},h('span',{className:'ga-status-dot'+(r.run?' working':'')}),h('span',{className:'ga-session-title'},r.title || r.name)))))));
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
function RemoteStep({runtime, name, task, step, latest, c, persist, en}) {
  const {h,useEffect,useState}=runtime, key=stepKey(task.i,step.j);
  const [manual,setManual]=useState(null), [error,setError]=useState(false), [attempt,retry]=useState(0);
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
  return h('div',{className:'ga-remote-step'}, h('button',{type:'button','aria-expanded':open,onClick:()=>setManual(!open)}, remoteIcon(h,open?'down':'right'),h('span',null,step.title||`Step ${step.j+1}`)),
    open && b && h('pre',null,b.text),open && error && h('button',{type:'button',onClick:()=>retry(n=>n+1)},en?'Retry':'重试'),open && !b && !error && h('small',null,en?'Loading…':'正在载入…'));
}
function RemoteComposer({runtime,params,en,run,status,onRefresh}) {
  const {h,useRef,useState,useEffect}=runtime, [draft,setDraft]=useState(''),[pending,setPending]=useState(false),[notice,setNotice]=useState('');
  const lock=useRef(false),last=useRef(null),mounted=useRef(true);
  useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false;};},[]);
  const caps=params.caps||[], op=run?'abort':'put', online=status==='online',can=caps.includes(op);
  const disabled=!online||!can||pending||(!run&&!draft.trim());
  const label=run?(en?'Stop':'停止'):(en?'Send':'发送');
  async function act(){
    if(disabled||lock.current)return;
    const body={name:params.name},text=draft.trim();
    if(op==='put'){
      if(last.current?.text!==text)last.current={text,key:'ik'+Date.now().toString(36)+Math.random().toString(36).slice(2)};
      Object.assign(body,{text,ikey:last.current.key});
    }
    lock.current=true;setPending(true);setNotice('');
    try {
      const res=await fetch(hubBase+op,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      const data=await res.json();if(!mounted.current)return;
      if(!res.ok||!data.ok){if(!data.error||data.error==='delivery_unknown')throw Error();setNotice(String(data.error));}
      else {if(op==='put'){setDraft('');last.current=null;}setNotice(op==='put'?(en?'Sent':'已发送'):(en?'Stop requested':'已请求停止'));}
    } catch { if(mounted.current)setNotice(en?'Delivery unconfirmed. Check history before retrying.':'未确认送达，请先查看会话再决定是否重试。'); }
    finally { lock.current=false;if(mounted.current){setPending(false);onRefresh();} }
  }
  const hint=!online?(en?'Not connected':'尚未连接'):!can?(en?'Action unavailable on this peer':'此会话不支持当前操作'):run?(en?'Task in progress':'远端任务运行中'):(en?'Message this session…':'给这个会话发消息…');
  return h('footer',{className:'ga-remote-compose'},h('div',{'data-slot':'composer-surface'},h('div',{'data-slot':'composer-input-row'},
    h('textarea',{'data-slot':'composer-rich-input',rows:2,'aria-label':en?'Remote message':'远端消息',placeholder:hint,value:draft,disabled:pending||!online||!caps.includes('put'),maxLength:65536,onChange:e=>setDraft(e.target.value),onKeyDown:e=>{
      if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing&&e.keyCode!==229&&!run){e.preventDefault();act();}
    }}),h('button',{type:'button','data-slot':'composer-cta','data-state':run?'stop':disabled?'disabled':'send',disabled,onClick:act,'aria-label':label,title:label},h('svg',{width:16,height:16,viewBox:'0 0 16 16',fill:'none','aria-hidden':true},run?h('rect',{x:3,y:3,width:10,height:10,rx:2,fill:'currentColor'}):h('path',{d:'M8 14V2m0 0L3 7m5-5l5 5',stroke:'currentColor',strokeWidth:1.5,strokeLinecap:'round',strokeLinejoin:'round'}))))),notice&&h('small',{role:'status'},notice));
}
function RemoteThread({runtime,params,lang}) {
  const {h,useState,useRef}=runtime,en=lang==='en', key=cachePrefix+JSON.stringify([params.scope,params.name]);
  const [c]=useState(()=>readSnapshot(key)), [,render]=useState(0),[status,setStatus]=useState('loading');
  const viewport=useRef(null),first=useRef(true), [rev,refresh]=useState(0), [run,setRun]=useState(Boolean(params.run));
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
      c.run=Boolean(r.run);setRun(c.run);setStatus('online');
    } catch { if(!signal.aborted)setStatus('offline'); }
  },()=>c.run?5000:20000,rev);
  runtime.useEffect(()=>{if(c.tasks.length&&first.current){first.current=false;const v=viewport.current;if(v)v.scrollTop=v.scrollHeight;}},[c.tasks.length]);
  const last=c.tasks.at(-1), tail=last?.steps?.at(-1);
  return h('section',{className:'ga-remote-thread'},h('header',null,h('strong',null,params.title||params.name),h('small',null,params.hub+' · '+(status==='offline'?(en?'Offline · cached history':'离线 · 已缓存历史'):status==='loading'?(en?'Connecting…':'连接中…'):run?(en?'Running':'运行中'):(en?'Online':'在线')))),
    h('div',{className:'ga-remote-scroll',ref:viewport},!c.tasks.length&&h('p',null,status==='loading'?(en?'Loading…':'正在载入…'):status==='offline'?(en?'No cached history':'暂无已缓存历史'):(en?'No history':'暂无历史')),
      c.tasks.map(t=>h('article',{key:t.i},h('div',{className:'ga-remote-prompt','data-role':'user'},t.input), (t.steps||[]).map(s=>h(RemoteStep,{key:JSON.stringify([s.j,t.input,s.title]),runtime,name:params.name,task:t,step:s,latest:last===t&&tail===s,c,persist,en}))))),
    h(RemoteComposer,{runtime,params,en,run,status,onRefresh:()=>refresh(n=>n+1)}));
}
function RemotePage(props){ return props.runtime.h(RemoteThread,{...props,key:JSON.stringify([props.params.scope,props.params.name])}); }

const pages = {remoteHub:RemotePage};
function Sidebar({ runtime, actions, state, t, lang }) {
  const { h, useState, Codicon, Input, IconSearchStroked } = runtime;
  const { activePage, sessions, activeSessionId, runningSessions } = state;
  const { navigate: setPage, newSession: handleNewSession, selectSession: handleSelectSession, openSettings } = actions;
  const [sessionsOpen, setSessionsOpen] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const sorted = [...sessions].sort((a, b) => {
    if (a.pinned && !b.pinned) return -1;
    if (!a.pinned && b.pinned) return 1;
    const ta = Number(a.updatedAt || a.createdAt || 0);
    const tb = Number(b.updatedAt || b.createdAt || 0);
    return tb - ta;
  });
  const filtered = searchQuery.trim() ? sorted.filter((s) => s.title.toLowerCase().includes(searchQuery.trim().toLowerCase())) : sorted;
  return h("div", { className: "ga-left-sidebar" }, h("nav", { className: "ga-nav-rail", "aria-label": "Main navigation" }, h(
    "button",
    {
      type: "button",
      className: "ga-nav-btn",
      onClick: handleNewSession
    },
    h("span", { className: "ga-nav-icon" }, h(Codicon, { name: "comment", size: "1rem" })),
    h("span", { className: "ga-nav-label" }, t("nav.chat"))
  ), NAV_ITEMS.map((item) => h(
    "button",
    {
      key: item.key,
      type: "button",
      className: `ga-nav-btn${activePage === item.key ? " active" : ""}`,
      onClick: () => setPage(item.key),
      "aria-current": activePage === item.key ? "page" : void 0
    },
    h("span", { className: "ga-nav-icon" }, h(Codicon, { name: item.icon, size: "1rem" })),
    h("span", { className: "ga-nav-label" }, t(item.textKey))
  ))), h("div", { className: "ga-sidebar-search" }, h(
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
  ), h("div", { className: "ga-session-section" }, (searchQuery || sessionsOpen) && (filtered.length === 0 ? h("div", { className: "ga-session-empty" }, h("p", null, searchQuery ? t("search.noResults") : t("conv.emptyList"))) : h("div", { className: "ga-session-list" }, filtered.map((s) => h(
    SessionRow,
    {
      runtime,
      actions,
      t,
      key: s.id,
      session: s,
      isActive: activePage === "chat" && s.id === activeSessionId,
      isWorking: runningSessions.has(s.id),
      onClick: () => handleSelectSession(s.id)
    }
  )))), h(RemoteList,{runtime,actions,state,lang,search:searchQuery})), h("div", { className: "ga-sidebar-footer" }, h(
    "button",
    {
      type: "button",
      className: "ga-settings-btn",
      onClick: openSettings,
      "aria-label": t("foot.settings")
    },
    h(Codicon, { name: "settings-gear", size: "1rem" })
  )));
}
export {
  Sidebar,
  apiVersion,
  pages
};
