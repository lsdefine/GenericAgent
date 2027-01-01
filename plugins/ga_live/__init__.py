"""Opt-in, task-local GA Live. In inline_eval: from plugins.ga_live import attach; _r = attach(handler)

Only attach with the user's consent: new audio and the latest screen or camera frame go to the model.
No background inference. The original recording stays in the returned directory for replay.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import ga_media
from . import recorder
from ga_live_core import bind, _Reader


def _start(path, cmd, env=None):
    with path.with_suffix('.log').open('wb') as log:
        return subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=log, env=env,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def _launch(path, audio, demo, video, mic_path):
    track = 'none' if mic_path else audio
    cmd = [sys.executable, recorder.__file__, str(path), '--audio', track, f'--video={video}']
    flags = ['--demo'] if demo else []
    if demo: cmd += ['--seconds', '120']
    env = os.environ.copy()
    if sys.platform == 'darwin':
        from .mac import PANEL
        if not PANEL.is_file():
            raise RuntimeError('Run python plugins/ga_live/mac.py [/path/to/ffmpeg-9.1] first')
        if video != 'screen': flags.append('--preview')
        if not recorder.is_stream(video):  # bundled capture build has no network protocols
            env['PATH'] = str(PANEL.parent) + os.pathsep + env.get('PATH', '')
    proc = _start(path, cmd + flags, env)
    panel = None
    try:
        if sys.platform == 'darwin':
            panel = subprocess.Popen([PANEL, path, *flags], stdin=subprocess.DEVNULL, stdout=proc.stdin)
        mic = _start(mic_path, recorder.mic_command(mic_path, audio)) if mic_path else None
    except BaseException:
        for p in (panel, proc):
            if p:
                p.kill()
                p.wait()
        raise
    return proc, mic, panel


def attach(handler, *, video='screen', audio='default', demo=False):
    """Start once per task and return the recording path. Demo uses no devices.
    With consent, use 'camera' or a device name (/dev/videoN on Linux) instead of screen.
    Authenticate HTTP(S)/RTSP(S) outside Live. Audio selects a local microphone.
    """
    if not isinstance(audio, str) or audio.strip().lower() in ('', 'none'):
        raise ValueError('Specify a microphone or use default')
    if not isinstance(video, str) or not video.strip() or (demo and video != 'screen'):
        raise ValueError('Specify a video source or demo mode, not both')
    if recorder.is_stream(video) and sys.platform != 'darwin':
        audio = 'none'
    hooks = vars(handler.parent).setdefault('_turn_end_hooks', {})
    key = ('ga_live', id(handler))
    if key in hooks:
        if hooks[key].source != (video, audio, demo):
            raise RuntimeError('Stop the current Live before switching sources')
        return hooks[key].path
    try:
        ga_media._ffmpeg()
    except (ImportError, RuntimeError) as exc:
        raise RuntimeError('Install FFmpeg with libopus or pip install imageio-ffmpeg') from exc
    path = Path(tempfile.mkdtemp(prefix='live_', dir=handler.cwd)).resolve() / 'live.ts'
    # Network stalls must not block Mac microphone capture.
    mic_path = path.with_suffix('.mic.ts') if recorder.is_stream(video) and audio != 'none' else None
    proc, mic, panel = _launch(path, audio, demo, video, mic_path)
    return bind(handler, proc, path, video, audio, demo, mic=mic, panel=panel, mic_path=mic_path)
