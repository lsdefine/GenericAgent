"""Build the standalone panel: python plugins/ga_live/mac.py [/path/to/ffmpeg-9.1]"""
from pathlib import Path
import shutil
import subprocess
import sys

PANEL = Path(__file__).resolve().parents[2] / 'temp' / 'ga_live' / 'Panel'

if __name__ == '__main__':
    PANEL.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['swiftc', Path(__file__).with_name('Panel.swift'), '-o', PANEL], check=True)
    if len(sys.argv) > 1:
        source = Path(sys.argv[1]).resolve()
        target = PANEL.with_name('ffmpeg').resolve()
        if source != target:
            shutil.copy2(source, target)
