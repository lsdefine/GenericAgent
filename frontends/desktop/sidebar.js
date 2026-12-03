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
const pages = {};
function Sidebar({ runtime, actions, state, t }) {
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
  ))))), h("div", { className: "ga-sidebar-footer" }, h(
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
