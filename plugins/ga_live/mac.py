"""Build the optional stop panel once: python plugins/ga_live/mac.py /path/to/ffmpeg
Use a local FFmpeg 9.1+ with AVFoundation and libx264. Rebuild after recorder changes.
"""
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile

APP = Path(__file__).resolve().parents[2] / 'temp' / 'GA Live.app'


def build(exe):
    src = Path(__file__).resolve().parent
    APP.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=APP.parent) as tmp:
        app = Path(tmp) / APP.name
        contents = app / 'Contents'
        resources = contents / 'Resources'
        resources.mkdir(parents=True)
        (contents / 'MacOS').mkdir()
        shutil.copyfile(exe, resources / 'ffmpeg')
        (resources / 'ffmpeg').chmod(0o755)
        shutil.copyfile(src / 'recorder.py', resources / 'recorder.py')
        (resources / 'python').symlink_to(sys.executable)
        (contents / 'Info.plist').write_bytes(plistlib.dumps(dict(
            CFBundleName='GA Live', CFBundleIdentifier='local.ga.live.recorder',
            CFBundleExecutable='Panel', CFBundlePackageType='APPL', LSUIElement=True,
            CFBundleVersion='1', NSMicrophoneUsageDescription='录制麦克风，增量音频会随任务发送给模型。',
            NSScreenCaptureUsageDescription='录制屏幕，最新画面会随任务发送给模型。点击浮窗停止。')))
        subprocess.run(['swiftc', src / 'Panel.swift', '-o', contents / 'MacOS' / 'Panel'], check=True)
        subprocess.run(['codesign', '--force', '--sign', '-', app], check=True)
        if APP.exists(): raise FileExistsError(f'Move the previous {APP} before rebuilding')
        app.rename(APP)
    print(APP)


if __name__ == '__main__':
    build(sys.argv[1] if len(sys.argv) > 1 else shutil.which('ffmpeg') or 'ffmpeg')
