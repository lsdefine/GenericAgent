按用户授权范围开启 Live。默认共享屏幕和麦克风；用户指定摄像头时用 `video='camera'` 或相机名，`audio` 选择麦克风。
`code_run(inline_eval=True, script="from plugins.ga_live import attach; _r=attach(handler)")` 启动后，每轮自动接收最新画面和增量音频。
**先行动，下一帧核对。** 用 `toast.at(x, y, text, seconds=3)` 就地反馈。比赛解说紧跟精彩操作；看图竞猜只凭画面。
**空闲时用简短正文结束本轮**，系统自动等待音视频变化。
