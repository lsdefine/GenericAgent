// Default desktop chat UI. Native ES module: no JSX, npm or build step.
// h is React.createElement; slots are live host elements (not HTML strings).
export function chatLayout(props) {
  const { h, empty, body, composer, loading, bridgeStatus = 'ready', lang, t } = props;
  const notice = loading ? (lang === 'en' ? 'Restoring session…' : '正在恢复会话…')
    : empty && bridgeStatus !== 'ready' && t(bridgeStatus === 'connecting' ? 'bridge.connecting' : 'bridge.offline');
  return h('div', { className: 'chat-view-root', 'data-empty': empty || undefined },
    notice ? h('div', { className: 'ga-chat-offline', role: 'status' }, notice)
      : body ?? (empty && welcome(props)), composer);
}

function welcome({ h, lang, icons, wordmarkLight, wordmarkDark, editorRef }) {
  const presets = [
    [icons.flag, '目标模式', 'Goal mode',
      'Enter Goal mode: read L3 goal mode SOP, autonomously achieve the goal I describe next.'],
    [icons.lightning, '自主行动', 'Autonomous mode',
      'Enter autonomous mode: read memory/autonomous_operation_sop.md, select or plan tasks, execute independently and produce a report.'],
    [icons.share, '集群协作', 'Hive',
      'Start Goal Hive mode: follow hive SOP, spawn multiple workers to collaboratively achieve my next goal.'],
    [icons.shield, '深度复核', 'Deep review',
      'Enter reviewer mode: rigorously critique the latest output, check each item and report issues.'],
    [icons.search, '找点事做', 'Find me work',
      'Analyze my situation using the autonomous planning approach, generate a batch of TODOs that would interest me.'],
  ];
  function insert(prompt) {
    const editor = editorRef.current;
    editor?.focus();
    editor?.setText(`${prompt} ${editor.getText()}`);
  }
  return h('div', { 'data-slot': 'empty-state-root' },
    h('div', { 'data-slot': 'empty-state-wordmark' },
      h('img', { src: wordmarkLight, alt: 'GenericAgent', className: 'empty-state-wordmark-light' }),
      h('img', { src: wordmarkDark, alt: 'GenericAgent', className: 'empty-state-wordmark-dark' })),
    h('div', { 'data-slot': 'empty-state-presets' }, presets.map(([Icon, zh, en, prompt]) =>
      h('button', { key: en, type: 'button', className: 'empty-state-preset-btn', onClick: () => insert(prompt) },
        h(Icon, { size: 'small', className: 'empty-state-preset-icon' }), lang === 'en' ? en : zh))));
}

// Main chat only. Arrange the live controls here; keep the editor's ref and handlers.
export function composerLayout(props) {
  const { h, files, menu, modelSelector, submit } = props;
  const { input, selector, loopButton, btw } = useComposerControls(props);
  const row = (name, ...children) => h('div', { key: name, 'data-slot': `composer-${name}` }, ...children);
  return [
    row('meta', h(TurnStats, { ...props, key: props.sid })),
    row('surface', files, row('input-row', input),
      row('toolbar', row('toolbar-left', menu, selector, loopButton), row('toolbar-right', modelSelector, btw, submit))),
  ];
}

function TurnStats({ h, draft, last, turnStartedAt, isGenerating, disabled, useState, useEffect }) {
  const { loopPrompt, loopUntil } = draft.getState();
  const until = !isGenerating && loopUntil;
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!isGenerating && !until) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [isGenerating, until]);
  const start = last?.turn_started ? last.turn_started * 1000 : isGenerating && turnStartedAt;
  const ms = until ? until * 1000 - now : start ? now - start : last?.executionMs;
  if (disabled || !Number.isFinite(ms) || (isGenerating && !start)) return null;
  const secs = Math.max(0, until ? Math.ceil(ms / 1000) : Math.floor(ms / 1000));
  const clock = [Math.floor(secs / 60), secs % 60].map(n => String(n).padStart(2, '0')).join(':');
  const [usage, title] = (isGenerating && !last?.turn_started ? null : last?.usageLabel) || [];
  const text = until ? `⏳ ${clock} · ${loopPrompt}` : [isGenerating ? clock : `✓ ${clock}`, isGenerating && loopPrompt, usage].filter(Boolean).join(' · ');
  return h('span', { className: 'ga-turn-stats', title: [text, title].filter(Boolean).join('\n') }, text);
}

function useComposerControls({ h, cloneElement, useEffect, bridgeFetch, sid, turn,
                      draft, editorRef, isGenerating, disabled, input, onSend }) {
  const { suggestMode: mode = 'off', suggestHint: hint = '', suggestNew, suggestRequest,
    text, attachments, steering, sending, loop } = draft.getState();
  const dismiss = () => draft.setState({ suggestHint: '', dismissed: turn });
  async function request(cmd = {}) {
    draft.setState({ suggestRequest: cmd });
    const url = `/session/${sid ?? 'new'}/suggest`;
    const r = await bridgeFetch(url, { method: 'POST', body: JSON.stringify(cmd) }).catch(error => ({ error }));
    const d = draft.getState();
    if (d.suggestRequest !== cmd) return;
    if (r.error && ('loop' in cmd || cmd.mode)) window.alert(`Suggest: ${r.error.message}`);
    draft.setState({ suggestRequest: null, suggestMode: r.suggest_mode ?? d.suggestMode, loop: r.error ? d.loop : r.loop,
      loopPrompt: r.error ? d.loopPrompt : r.loop_prompt, loopUntil: r.error ? d.loopUntil : r.loop_until,
      suggestHint: r.loop || d.text || d.dismissed === turn ? '' : r.suggestion ?? '' });
    if ('loop' in cmd && r.loop && r.suggestion === null) request();
    if (!r.error && cmd.loop && !cmd.init && d.text === text) draft.setState({ text: '', html: '' });
  }
  useEffect(() => {
    if (!sid || sending || disabled) return;
    const { suggestNew: init, dismissed } = draft.getState();
    if (init) draft.setState({ suggestNew: null });
    else if (mode !== 'off' && !loop && turn && !hint && !text && dismissed !== turn)
      draft.setState({ suggestHint: null });
    const refresh = () => { if (!draft.getState().suggestRequest) request(); };
    if (init) request(init); else refresh();
    window.addEventListener('focus', refresh);
    return () => window.removeEventListener('focus', refresh);
  }, [sid, turn, disabled, isGenerating, sending, !!suggestNew]);
  useEffect(() => {
    if (isGenerating) draft.setState({ suggestHint: '', dismissed: undefined });
    else if (text) dismiss();
    if (text && draft.getState().needGoal) draft.setState({ needGoal: false });
  }, [!!text, isGenerating]);
  function change(e) {
    const next = e.target.value, start = sid || next === 'full';
    draft.setState({ suggestMode: next, suggestRequest: null, suggestNew: !sid && { init: next }, dismissed: undefined,
      suggestHint: start && next !== 'off' && !isGenerating && !text ? null : '' });
    if (start) request({ mode: next });
  }
  const starting = suggestRequest?.loop !== undefined;
  const selector = h('select', { className: 'ga-suggest', 'aria-label': 'Suggest', title: 'Suggest', value: mode,
    disabled: !!loop || starting, onChange: change },
    h('option', { value: 'off' }, 'Suggest: Off'), h('option', { value: 'fast' }, 'Fast'), h('option', { value: 'full' }, 'Full'));
  const value = text.trim(), message = value.replace(/^\/btw(?:\s+|$)/, '');
  const loopButton = h('button', { type: 'button', className: 'ga-suggest', 'aria-pressed': !!loop,
    disabled: starting || (!loop && (disabled || sending || steering || !!attachments.length)),
    title: loop ? `Stop Loop · ${loop}` : attachments.length ? 'Text only' : 'Use draft as Loop goal · Leave blank to continue',
    onClick: async () => {
      if (sid) return request({ loop: loop ? null : value });
      if (!value) { draft.setState({ needGoal: true }); return editorRef.current.focus(); }
      await onSend(); // Adopt the goal along with the new draft's Suggest mode.
      if (!draft.getState().text) draft.setState({ suggestNew: { init: mode, loop: value } });
    } }, loop ? '■ Looping' : '⟳ Loop');
  const canSteer = isGenerating && sid && message && !attachments.length && !disabled && !steering;
  async function intervene() {
    if (!canSteer) return;
    draft.setState({ steering: true });
    try {
      await bridgeFetch(`/session/${sid}/intervene`, { method: 'POST', body: JSON.stringify({ text: message }) });
      if (draft.getState().text === text) draft.setState({ text: '', html: '' });
    } catch { window.alert('Message not sent. Draft kept.'); }
    finally { draft.setState({ steering: false }); }
  }
  const btw = isGenerating && h('button', { type: 'button', className: 'ga-btw', disabled: !canSteer,
    'aria-label': 'Send without stopping', title: attachments.length ? 'Text only' : 'Send without stopping · /btw', onClick: intervene },
    h('svg', { width: 16, height: 16, viewBox: '0 0 16 16', fill: 'none', 'aria-hidden': true },
      h('path', { d: 'M5.5 14V3m-4 4 4-4 4 4M12.5 1v5M10 3.5h5', stroke: 'currentColor', strokeWidth: 1.5, strokeLinecap: 'round', strokeLinejoin: 'round' })));
  function onKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey && message !== value && (isGenerating || !message)) {
      e.preventDefault();
      return intervene();
    }
    if (!hint || e.shiftKey || editorRef.current.getText() || !['Tab', 'Escape'].includes(e.key)) return input.props.onKeyDown(e);
    e.preventDefault();
    if (e.key === 'Tab') editorRef.current.setText(hint);
    dismiss();
  }
  const placeholder = loop ? `⟳ ${loop}` : !sid && draft.getState().needGoal ? '输入目标后再点 Loop' : hint === null ? 'Predicting...' : hint ? `⇥ Tab   ${hint}` : input.props.placeholder;
  return { selector, loopButton, btw, input: cloneElement(input, { placeholder, onKeyDown }) };
}

export function question({ h, content, candidates, current, draft, sending, send }) {
  async function answer(text) {
    if (draft.getState().sending) return;
    draft.setState({ sending: true });
    try { await send(text); }
    finally { draft.setState({ sending: false }); }
  }
  return h('div', { className: 'ga-question' }, content,
    current && candidates?.length > 0 && h('div', { className: 'ga-answers' },
      candidates.map((text, key) => h('button', { key, type: 'button', disabled: sending,
        className: 'empty-state-preset-btn', onClick: () => answer(text) }, text))));
}

export function assistantMessage({ h, isStreaming, segments, parts, actions }) {
  return h('div', {
    'data-slot': 'aui_assistant-message-root', 'data-role': 'assistant',
    'data-streaming': isStreaming || undefined,
  }, isStreaming && !segments.length ? h('span', { 'data-slot': 'dither-square' }) : parts, actions);
}

function fmtSize(bytes) {
  if (!bytes) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function iconForExt(name) {
  const ext = name.split('.').pop()?.toLowerCase() || '';
  if (['js', 'ts', 'tsx', 'jsx', 'py', 'rs', 'go', 'c', 'cpp', 'java'].includes(ext)) return '◇';
  if (['json', 'yaml', 'yml', 'toml', 'xml'].includes(ext)) return '{}';
  if (['md', 'txt', 'log', 'csv'].includes(ext)) return '¶';
  if (['pdf'].includes(ext)) return '⊞';
  return '◎';
}

export function userMessage({ h, Fragment, content, msgId, images, files, imageUrl, clamped, textRef }) {
  if (!content && !images?.length && !files?.length) return null;
  const slot = (name, props = {}) => ({ 'data-slot': name, ...props });
  return h(Fragment, null,
    !!images?.length && h('div', slot('user-images'), images.map((img, i) =>
      h('img', slot('user-image-thumb', { key: i, src: imageUrl(img.path), alt: img.name })))),
    !!files?.length && h('div', slot('user-files'), files.map((f, i) =>
      h('div', slot('user-file-chip', { key: i }),
        h('span', slot('user-file-icon'), iconForExt(f.name)),
        h('span', slot('user-file-name'), f.name),
        f.size != null && f.size > 0 && h('span', slot('user-file-size'), fmtSize(f.size))))),
    h('div', slot('aui_user-message-root', { id: msgId ? `msg-${msgId}` : undefined,
      'data-msg-id': msgId || undefined, 'data-role': 'user' }),
      h('div', slot('user-bubble', { 'data-clamped': clamped || undefined }),
        h('div', slot('user-bubble-text', { ref: textRef }), content))));
}
