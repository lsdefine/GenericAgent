// Default desktop chat UI. Native ES module: no JSX, npm or build step.
// h is React.createElement; slots are live host elements (not HTML strings).
export function chatLayout({ h, empty, body, composer }) {
  return h('div', { className: 'chat-view-root', 'data-empty': empty || undefined }, body, composer);
}

// Main chat only. Arrange the live controls here; keep the editor's ref and handlers.
export function composerLayout(props) {
  const { h, status, files, popovers, menu, skills, modelSelector, submit } = props;
  const { input, selector } = useSuggest(props);
  const row = (name, ...children) => h('div', { 'data-slot': `composer-${name}` }, ...children);
  return row('surface', status, files, popovers, row('input-row', input),
    row('toolbar', row('toolbar-left', menu, skills, selector), row('toolbar-right', modelSelector, submit)));
}

function useSuggest({ h, cloneElement, useState, useEffect, bridgeFetch, sid, turn, model,
                      draft, editorRef, isGenerating, disabled, input }) {
  const { suggestMode: mode = 'off', suggestHint: hint = '', text } = draft.getState();
  const setHint = suggestHint => draft.setState({ suggestHint });
  const [prev] = useState({ mode, turn });
  useEffect(() => {
    const trigger = mode !== prev.mode || (mode !== 'off' && prev.running && turn && turn !== prev.turn);
    Object.assign(prev, { mode, turn, running: isGenerating || (prev.running && !turn && !disabled) });
    if (hint !== '' && (isGenerating || text || mode === 'off' || (!sid && mode !== 'full'))) setHint('');
    if (!trigger || disabled || (!sid && mode !== 'full')) return;
    if (mode !== 'off' && !isGenerating && !text) setHint(null);
    bridgeFetch(`/session/${sid ?? 'new'}/suggest?mode=${mode}`, { method: 'POST' })
      .catch(() => ({ text: '' })).then(({ text }) => {
        const state = draft.getState();
        if (state.suggestMode === mode && state.suggestHint === null) setHint(text);
      });
  }, [sid, turn, model, mode, draft, isGenerating, disabled, !!text]);

  const selector = h('select', { className: 'ga-suggest', 'aria-label': 'Suggest', title: 'Suggest', value: mode,
    onChange: e => draft.setState({ suggestMode: e.target.value }) },
    h('option', { value: 'off' }, 'Suggest: Off'), h('option', { value: 'fast' }, 'Fast'), h('option', { value: 'full' }, 'Full'));
  function onKeyDown(e) {
    if (!hint || e.shiftKey || editorRef.current.getText() || !['Tab', 'Escape'].includes(e.key)) return input.props.onKeyDown(e);
    e.preventDefault();
    if (e.key === 'Tab') editorRef.current.setText(hint);
    setHint('');
  }
  const placeholder = hint === null ? 'Predicting...' : hint ? `⇥ Tab   ${hint}` : input.props.placeholder;
  return { selector, input: cloneElement(input, { placeholder, onKeyDown }) };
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
