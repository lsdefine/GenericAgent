import AppKit
import AVFoundation

let app = NSApplication.shared
let demo = CommandLine.arguments.contains("--demo")

let args = CommandLine.arguments
let resources = Bundle.main.resourceURL!
guard args.count >= 2 else { exit(1) }
let directory = URL(fileURLWithPath:args[1], isDirectory:true)
let out = directory.appendingPathComponent("live.ts")
let silent = args.contains("--silent")
// Python renews the lease only while this task is active. Fail closed on host death.
func cancelled() -> Bool {
    let lease = directory.appendingPathComponent("attached")
    guard let date = try? lease.resourceValues(forKeys:[.contentModificationDateKey]).contentModificationDate else { return true }
    return -date.timeIntervalSinceNow > 10
}

final class StopButton: NSButton {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}
final class Panel: NSObject, NSApplicationDelegate {
    let task = Process(), input = Pipe()
    let clock = NSTextField(labelWithString: "启动中")
    let stop = StopButton(frame: NSMakeRect(81, 2, 33, 32))
    let window = NSPanel(contentRect: NSMakeRect(0, 0, 118, 36), styleMask: [.borderless,.nonactivatingPanel], backing: .buffered, defer: false)
    var started: Date?, stopping: Date?, errorText: String?
    func applicationDidFinishLaunching(_ note: Notification) {

        if cancelled() { return app.terminate(nil) }
        if !demo {
            guard CGPreflightScreenCaptureAccess() || CGRequestScreenCaptureAccess() else { return fail("请在系统设置中允许 GA Live 录屏，之后重新打开。") }

            if silent { return begin() }
            AVCaptureDevice.requestAccess(for: .audio) { ok in
                DispatchQueue.main.async { ok ? self.begin() : self.fail("请允许 GA Live 使用麦克风，之后重新打开。") }
            }
        } else { begin() }
    }
    func begin() {

        if cancelled() { return app.terminate(nil) }
        let screen = NSScreen.screens[0].visibleFrame
        window.setFrameTopLeftPoint(NSPoint(x:screen.maxX-134, y:screen.maxY-12))
        window.level = .floating; window.hidesOnDeactivate = false
        window.collectionBehavior = [.canJoinAllSpaces,.fullScreenAuxiliary,.ignoresCycle]
        window.isMovableByWindowBackground = true; window.isOpaque = false; window.backgroundColor = .clear
        let view = window.contentView!; view.wantsLayer = true
        view.layer?.backgroundColor = NSColor(white:0.08,alpha:0.9).cgColor; view.layer?.cornerRadius = 18
        let dot = NSView(frame:NSMakeRect(12,14,8,8)); dot.wantsLayer = true; dot.layer?.cornerRadius = 4
        dot.layer?.backgroundColor = (demo ? NSColor.systemTeal : NSColor.systemRed).cgColor
        clock.font = .monospacedDigitSystemFont(ofSize:13,weight:.semibold); clock.textColor = .white
        clock.frame = NSMakeRect(26,9,56,18); clock.alignment = .center
        stop.isBordered = false; stop.title = ""; stop.image = NSImage(systemSymbolName:"stop.circle.fill",accessibilityDescription:"停止并退出")
        stop.symbolConfiguration = .init(pointSize:19,weight:.medium); stop.contentTintColor = .systemRed
        stop.target = self; stop.action = #selector(finish); stop.toolTip = "停止并退出"
        view.addSubview(dot); view.addSubview(clock); view.addSubview(stop)
        window.orderFrontRegardless()
        task.executableURL = resources.appendingPathComponent("python")

        task.arguments = [resources.appendingPathComponent("recorder.py").path,out.path] + (demo ? ["--demo","--seconds","120"] : []) + (silent ? ["--audio","none"] : [])
        task.environment = ProcessInfo.processInfo.environment.merging(["PATH":resources.path + ":/usr/bin:/bin"]) { _,b in b }
        task.standardInput = input

        let log = directory.appendingPathComponent("record.log")
        FileManager.default.createFile(atPath:log.path,contents:nil,attributes:[.posixPermissions:0o600])
        task.standardError = try? FileHandle(forWritingTo:log)
        task.terminationHandler = { proc in
            DispatchQueue.main.async {
                if proc.terminationStatus != 0 && self.stopping == nil { self.fail("录制失败，请查看 \(log.lastPathComponent)。") }
                else { app.terminate(nil) }
            }
        }
        do { try task.run() } catch { return fail(error.localizedDescription) }
        Timer.scheduledTimer(withTimeInterval:0.2,repeats:true) { _ in self.tick() }.tolerance = 0.02
    }
    func tick() {
        if let end = stopping {
            if task.isRunning && -end.timeIntervalSinceNow > 3 { task.terminate() }
            return
        }

        if cancelled() { return finish() }
        guard let size = try? out.resourceValues(forKeys:[.fileSizeKey]).fileSize, size > 0 else { return }
        if started == nil { started = Date() }
        let t = Int(-started!.timeIntervalSinceNow)
        clock.stringValue = String(format:"%02d:%02d", t/60, t%60)

    }
    @objc func finish() {
        guard stopping == nil else { return }
        stopping = Date(); clock.stringValue = "保存中"; stop.isEnabled = false
        try? input.fileHandleForWriting.write(contentsOf:Data("q\n".utf8))
    }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if task.isRunning { finish(); return .terminateCancel }
        return .terminateNow
    }
    func fail(_ msg:String) {

        try? Data(msg.utf8).write(to:directory.appendingPathComponent("error.txt"))
        if !demo && !cancelled() { let box = NSAlert(); box.messageText = "GA Live"; box.informativeText = msg; box.runModal() }
        app.terminate(nil)
    }
}
let control = Panel()
app.setActivationPolicy(.accessory); app.delegate = control; app.run()
