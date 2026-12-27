// Default desktop chat UI. Native ES module: no JSX, npm or build step.
// h is React.createElement; slots are live host elements (not HTML strings).
export function chatLayout({ h, empty, body, composer }) {
  return h('div', { className: 'chat-view-root', 'data-empty': empty || undefined }, body, composer);
}

// Main chat only. Arrange the live controls here; keep the editor's ref and handlers.
export function composerLayout(props) {
  const { h, status, files, popovers, menu, skills, modelSelector, submit } = props;
  const { input, selector, btw } = useComposerControls(props);
  const row = (name, ...children) => h('div', { key: name, 'data-slot': `composer-${name}` }, ...children);
  return [
    row('meta', status, h(TurnStats, { ...props, key: props.sid })),
    row('surface', files, popovers, row('input-row', input),
      row('toolbar', row('toolbar-left', menu, skills, selector), row('toolbar-right', modelSelector, btw, submit))),
  ];
}

function TurnStats({ h, last, turnStartedAt, isGenerating, disabled, useState, useEffect }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!isGenerating) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [isGenerating]);
  const start = last?.turn_started ? last.turn_started * 1000 : isGenerating && turnStartedAt;
  const ms = start ? now - start : last?.executionMs;
  if (disabled || !Number.isFinite(ms) || (isGenerating && !start)) return null;
  const secs = Math.max(0, Math.floor(ms / 1000));
  const clock = [Math.floor(secs / 60), secs % 60].map(n => String(n).padStart(2, '0')).join(':');
  const [usage, title] = (isGenerating && !last?.turn_started ? null : last?.usageLabel) || [];
  const text = `${isGenerating ? '' : '✓ '}${clock}${usage ? ` · ${usage}` : ''}`;
  return h('span', { className: 'ga-turn-stats', title: [text, title].filter(Boolean).join('\n') }, text);
}

function useComposerControls({ h, cloneElement, useEffect, bridgeFetch, sid, turn,
                      draft, editorRef, isGenerating, disabled, input }) {
  const { suggestMode: mode = 'off', suggestHint: hint = '', text, attachments, steering } = draft.getState();
  const dismiss = () => draft.setState({ suggestHint: '', dismissed: turn });
  async function request(query = '', next = mode) {
    const url = `/session/${sid ?? 'new'}/suggest${query}`;
    const r = await bridgeFetch(url, { method: 'POST' }).catch(() => ({ text: '' }));
    const d = draft.getState();
    if ((d.suggestMode ?? 'off') !== next) return;
    draft.setState({ suggestMode: r.mode ?? next, suggestHint: d.text || d.dismissed === turn ? '' : r.text });
  }
  useEffect(() => {
    if (sid && draft.getState().suggestNew) { // Adopt the new draft without predicting twice.
      if (draft.getState().suggestNew !== true) return;
      draft.setState({ suggestNew: 'pending' });
      request(`?init=${mode}`).finally(() => draft.setState({ suggestNew: false }));
    } else if (sid && !disabled && !isGenerating) {
      if (mode !== 'off' && turn && !hint && !text && draft.getState().dismissed !== turn)
        draft.setState({ suggestHint: null });
      request(); // Read only, including replies completed while another session was open.
    }
  }, [sid, turn, disabled, isGenerating]);
  useEffect(() => {
    if (isGenerating) draft.setState({ suggestHint: '', dismissed: undefined });
    else if (text) dismiss();
  }, [!!text, isGenerating]);
  function change(e) {
    const next = e.target.value, start = sid || next === 'full';
    draft.setState({ suggestMode: next, suggestNew: !sid, dismissed: undefined,
      suggestHint: start && next !== 'off' && !isGenerating && !text ? null : '' });
    if (start) request(`?mode=${next}`, next);
  }
  const selector = h('select', { className: 'ga-suggest', 'aria-label': 'Suggest', title: 'Suggest', value: mode,
    onChange: change },
    h('option', { value: 'off' }, 'Suggest: Off'), h('option', { value: 'fast' }, 'Fast'), h('option', { value: 'full' }, 'Full'));
  const value = text.trim(), message = value.replace(/^\/btw(?:\s+|$)/, '');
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
  const placeholder = hint === null ? 'Predicting...' : hint ? `⇥ Tab   ${hint}` : input.props.placeholder;
  return { selector, btw, input: cloneElement(input, { placeholder, onKeyDown }) };
}

export function assistantMessage({ h, isStreaming, parts, actions }) {
  return h('div', {
    'data-slot': 'aui_assistant-message-root', 'data-role': 'assistant',
    'data-streaming': isStreaming || undefined,
  }, parts, actions);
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

export function userMessage({ h, Fragment, content, msgId, images, files, imageUrl, skill, clamped, textRef }) {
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
        h('div', slot('user-bubble-text', { ref: textRef }), skill
          ? h(Fragment, null, h('span', { className: 'skill-chip' }, `/${skill.id}`),
              skill.rest && h(Fragment, null, ' ', skill.rest))
          : content))));
}
