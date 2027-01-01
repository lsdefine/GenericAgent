# Desktop sidebar API v1

The selected **trusted GA project** owns `frontends/desktop/sidebar.js` and `sidebar.css`. Edit these ordinary files; no frontend build is required. Reload the files with Ctrl+Alt+R (Cmd+Option+R on macOS), or `window.dispatchEvent(new Event('ga:reload-sidebar'))`. This remounts the project UI, not the bridge or chat store. Component-local UI state may reset. Older shells ignore these files; new shells use their built-in sidebar for missing or invalid modules.

Export `apiVersion = 1`, `Sidebar(props)` and optionally `pages = { [id]: PageComponent }`. The module is imported from a Blob URL; use standalone JS without relative imports or bundle into this entry point. No remote code is required. Scope CSS selectors to your sidebar/page.

- `runtime`: `h` (React.createElement), Fragment, useState, useRef, useEffect, useCallback, Codicon, Input, IconSearchStroked, Dropdown, Modal.
- `state` (read only): sessions, activeSessionId, runningSessions, activePage and externalPage (`{id, params}` or null).
- `actions`: navigate('chat' | 'services' | 'collab' | 'token'), newSession(), selectSession(id), renameSession(id, title), pinSession(id, pinned), deleteSession(id), openSettings(), openPage(id, params?). Ask for confirmation before deletion.
- `t(key, params?)`, `lang` and external page `params`.

For example, add `pages.detail = ({runtime: {h}, params}) => h('article', null, params.title)` and call `actions.openPage('detail', {title: 'Example'})` from a sidebar button. This does not select, create, or restore a local session. Window chrome, resizing and bridge ownership stay with the shell.
