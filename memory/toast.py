# 文件通知：python toast.py note.md；macOS 屏幕批注：import toast; toast.at(800, 400, '点这里', 3)
import sys, re

def at(x, y, text, seconds=3):
    """macOS 定点批注，坐标同 macljqCtrl（左上角为原点，物理像素）。异步返回进程。"""
    import subprocess as sp
    if sys.platform != 'darwin':
        raise NotImplementedError('toast.at requires macOS')
    if not 0 < float(seconds) < float('inf'):
        raise ValueError('seconds must be positive and finite')
    return sp.Popen([sys.executable, __file__, '--at', str(int(x)), str(int(y)), str(text), str(seconds)],
                    stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL, start_new_session=True)


def _mark(x, y, text, seconds):
    import AppKit as a, Quartz
    app = a.NSApplication.sharedApplication()
    app.setActivationPolicy_(a.NSApplicationActivationPolicyAccessory)
    screens = a.NSScreen.screens()
    scale = screens[0].backingScaleFactor()
    x, y = int(x)/scale, screens[0].frame().size.height - int(y)/scale
    f = next((s.frame() for s in screens if a.NSPointInRect((x, y-.01), s.frame())), screens[0].frame())

    def panel(rect, color, radius):
        win = a.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, a.NSWindowStyleMaskNonactivatingPanel, a.NSBackingStoreBuffered, False)
        win.setOpaque_(False)
        win.setBackgroundColor_(a.NSColor.clearColor())
        win.setIgnoresMouseEvents_(True)
        win.setHidesOnDeactivate_(False)
        win.setLevel_(a.NSPopUpMenuWindowLevel)
        win.setCollectionBehavior_(a.NSWindowCollectionBehaviorCanJoinAllSpaces | a.NSWindowCollectionBehaviorFullScreenAuxiliary)
        win.contentView().setWantsLayer_(True)
        layer = win.contentView().layer()
        layer.setBackgroundColor_(color.CGColor())
        layer.setCornerRadius_(radius)
        win.orderFrontRegardless()
        return win

    dot = panel(((x-5, y-5), (10, 10)), a.NSColor.systemTealColor(), 5)
    dot.contentView().layer().setBorderColor_(a.NSColor.whiteColor().CGColor())
    dot.contentView().layer().setBorderWidth_(1.5)
    label = a.NSTextField.wrappingLabelWithString_(text)
    label.setFont_(a.NSFont.systemFontOfSize_weight_(15, a.NSFontWeightMedium))
    label.setTextColor_(a.NSColor.whiteColor())
    w = min(360, int(label.attributedStringValue().size().width)+10)
    h = min(int(f.size.height)-24, int(label.cell().cellSizeForBounds_(((0, 0), (w, 10000))).height)+1)
    left = x+12 if x+w+40 <= a.NSMaxX(f) else x-w-36
    bottom = max(f.origin.y+4, min(y-h/2-8, a.NSMaxY(f)-h-20))
    box = panel(((left, bottom), (w+24, h+16)), a.NSColor.colorWithWhite_alpha_(.10, .95), 10)
    label.setFrame_(((12, 8), (w, h)))
    box.contentView().addSubview_(label)
    box.displayIfNeeded()
    dot.displayIfNeeded()
    a.NSRunLoop.currentRunLoop().runUntilDate_(a.NSDate.dateWithTimeIntervalSinceNow_(float(seconds)))


if __name__ == '__main__' and sys.argv[1:2] == ['--at']:
    _mark(*sys.argv[2:])
    sys.exit(0)


# macOS 自带 Tk 8.5 可能只画出空窗；用系统 AppKit 显示可滚动的纯文本。
if sys.platform == 'darwin' and __name__ == '__main__':
    import os, subprocess
    script = """ObjC.import('AppKit'); function run(args) {
      const app = $.NSApplication.sharedApplication, alert = $.NSAlert.alloc.init;
      app.setActivationPolicy($.NSApplicationActivationPolicyAccessory);
      alert.messageText = '通知'; alert.addButtonWithTitle('关闭');
      const rect = $.NSMakeRect(0, 0, 640, 360), scroll = $.NSScrollView.alloc.initWithFrame(rect);
      const text = $.NSTextView.alloc.initWithFrame(rect);
      const body = args.length ? $.NSString.stringWithContentsOfFileEncodingError(args[0], $.NSUTF8StringEncoding, Ref()) : null;
      text.string = !body || body.isNil() ? '无法读取通知文件。' : (ObjC.unwrap(body) || '通知文件没有正文。');
      text.editable = false; text.font = $.NSFont.systemFontOfSize(15);
      text.textColor = $.NSColor.textColor; text.backgroundColor = $.NSColor.textBackgroundColor;
      text.textContainerInset = $.NSMakeSize(12, 10); text.autoresizingMask = $.NSViewWidthSizable;
      scroll.hasVerticalScroller = true; scroll.documentView = text; alert.accessoryView = scroll;
      app.activateIgnoringOtherApps(true); alert.runModal;
    }"""
    args = [os.path.abspath(sys.argv[1])] if len(sys.argv) > 1 else []
    sys.exit(subprocess.run(['/usr/bin/osascript', '-l', 'JavaScript', '-', *args], input=script, text=True).returncode)

def render_md(text_widget, md):
    import tkinter.font as tkfont
    t = text_widget
    bold_font = tkfont.Font(family='Microsoft YaHei UI', size=10, weight='bold')
    t.tag_configure('h1', font=('Microsoft YaHei UI', 18, 'bold'), spacing3=8)
    t.tag_configure('h2', font=('Microsoft YaHei UI', 15, 'bold'), spacing3=6)
    t.tag_configure('h3', font=('Microsoft YaHei UI', 12, 'bold'), spacing3=4)
    t.tag_configure('bold', font=bold_font)
    t.tag_configure('code', font=('Consolas', 9), background='#f0f0f0')
    t.tag_configure('codeblock', font=('Consolas', 9), background='#f0f0f0',
                    lmargin1=20, lmargin2=20, spacing1=4, spacing3=4)
    t.tag_configure('hr', font=('Arial', 1), foreground='#ccc')
    t.tag_configure('bullet', lmargin1=20, lmargin2=35)
    t.tag_configure('star', foreground='#e6a817')

    in_code = False
    for line in md.split('\n'):
        if line.startswith('```'):
            in_code = not in_code
            continue
        if in_code:
            t.insert('end', line + '\n', 'codeblock')
            continue
        if re.match(r'^---+\s*$', line):
            t.insert('end', '─' * 60 + '\n', 'hr')
            continue
        # 标题
        m = re.match(r'^(#{1,3})\s+(.*)', line)
        if m:
            level = len(m.group(1))
            insert_rich(t, m.group(2), f'h{level}')
            t.insert('end', '\n')
            continue
        # 列表
        m = re.match(r'^[\-\*]\s+(.*)', line)
        if m:
            t.insert('end', '  • ', 'bullet')
            insert_rich(t, m.group(1), 'bullet')
            t.insert('end', '\n')
            continue
        # 普通行
        insert_rich(t, line)
        t.insert('end', '\n')

def insert_rich(t, text, base_tag=None):
    # 处理 **bold** 和 `code` 和 ⭐
    tags = (base_tag,) if base_tag else ()
    parts = re.split(r'(\*\*.*?\*\*|`[^`]+`|⭐)', text)
    for p in parts:
        if p.startswith('**') and p.endswith('**'):
            t.insert('end', p[2:-2], tags + ('bold',))
        elif p.startswith('`') and p.endswith('`'):
            t.insert('end', p[1:-1], tags + ('code',))
        elif '⭐' in p:
            t.insert('end', p, tags + ('star',))
        else:
            t.insert('end', p, tags)

if __name__ == '__main__':
    import tkinter as tk
    md = open(sys.argv[1], encoding='utf-8').read() if len(sys.argv) > 1 else '# No file\n请传入 .md 文件路径'
    root = tk.Tk()
    root.title('通知')
    w, h = 700, 500
    x, y = (root.winfo_screenwidth() - w) // 2, (root.winfo_screenheight() - h) // 2
    root.geometry(f'{w}x{h}+{x}+{y}')
    root.attributes('-topmost', True)
    text = tk.Text(root, wrap='word', padx=16, pady=12, font=('Microsoft YaHei UI', 10),
                   bd=0, highlightthickness=0, spacing1=2, spacing3=2)
    scroll = tk.Scrollbar(root, command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right', fill='y')
    text.pack(fill='both', expand=True)
    render_md(text, md)
    text.configure(state='disabled')
    root.mainloop()