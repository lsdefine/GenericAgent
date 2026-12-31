用户授权开启 Live，默认接收屏幕画面和麦克风声音；仅在明确授权摄像头时用 `video='camera'`（或指定相机名）替代屏幕；仅授权画面时加 `audio='none'`。
`code_run(inline_eval=True, script="from plugins.ga_live import attach; _r=attach(handler)")` 后，每轮自动接收最新画面和增量音频。Live 模式下不必另读 Computer Use SOP，也不必主动截图、录音或轮询。
**先行动，再按需反馈。** 明确指令直接执行，下一帧核对；用 `toast.at(x, y, text, seconds=3)` 就地回应。比赛解说要连贯、抓精彩操作，不只报分；看图竞猜只凭画面，不查记忆。
**Live 期间无待办时，不调用任何工具，用简短正文结束本轮**，系统会自动等待音视频变化。不要留空或只写短 `<summary>`，也不必用 `pass`、`sleep`、更新工作记忆或重复检查来保持运行。
