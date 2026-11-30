# Desktop chat view

`chat-view.js` and `chat.css` are the default desktop chat presentation, not overrides. Edit these trusted local files in the active GA source. Opening or switching chats reads both again; no desktop build, npm or bridge restart is needed. Plain ES module, no JSX or relative imports. Do not install untrusted scripts: this code runs in the desktop window.

`chatLayout` composes the body and composer. `userMessage` renders user text and attachments. `assistantMessage` composes the rendered parts and actions; its props also include `message` and `segments`. Return elements with `h(tag, props, ...children)`. Keep the original data-slot attributes, refs and supplied elements when retaining scrolling, attachment previews and actions. CSS defines the conversation typography variables at its top. Stream processing, Markdown, tools, composer state and native operations remain in the desktop host.
