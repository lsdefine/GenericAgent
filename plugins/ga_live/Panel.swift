import AppKit

let app = NSApplication.shared
let args = CommandLine.arguments
guard args.count >= 2 else { exit(1) }
let out = URL(fileURLWithPath: args[1])
let demo = args.contains("--demo")

final class StopButton: NSButton {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}
final class Panel: NSObject, NSApplicationDelegate {
    let clock = NSTextField(labelWithString: "启动中")
    let stop = StopButton(frame: NSMakeRect(81, 2, 33, 32))
    let window = NSPanel(contentRect: NSMakeRect(0, 0, 118, 36), styleMask: [.borderless,.nonactivatingPanel], backing: .buffered, defer: false)
    var started: Date?
    func applicationDidFinishLaunching(_ note: Notification) {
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
        stop.target = app; stop.action = #selector(NSApplication.terminate(_:)); stop.toolTip = "停止并退出"
        view.addSubview(dot); view.addSubview(clock); view.addSubview(stop)
        window.orderFrontRegardless()
        Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { _ in self.tick() }
    }
    // stdout is the recorder's control pipe. Stop even if the host exits abruptly.
    func applicationWillTerminate(_ note: Notification) {
        try? FileHandle.standardOutput.write(contentsOf: Data("q\n".utf8))
    }
    func tick() {
        if getppid() == 1 { return app.terminate(nil) }
        guard let size = try? out.resourceValues(forKeys:[.fileSizeKey]).fileSize, size > 0 else { return }
        if started == nil { started = Date() }
        let t = Int(-started!.timeIntervalSinceNow)
        clock.stringValue = String(format:"%02d:%02d", t/60, t%60)
    }
}
let control = Panel()
app.setActivationPolicy(.accessory)
app.delegate = control
app.run()
