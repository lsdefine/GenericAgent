"""Opt-in, task-local GA Live. In inline_eval: from plugins.ga_live import attach; _r = attach(handler)

Only attach with the user's consent: new audio and the latest screen or camera frame go to the model.
No background inference. The original recording stays in the returned directory for replay.
"""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time

import ga_media
from . import recorder


def _text(value):
    return {'type': 'text', 'text': f'[Live {value}]'}


class _Reader:
    # Measure cursor and decoded sample counts on the same clock, even for older recordings.
    def __init__(self, path, video='screen'):
        self.source = 'screen' if video == 'screen' else 'camera'
        self.path = path
        self.cursor = 0  # first unconsumed audio sample, not wall time
        self.frame = -1
        self.last_sent = None

    def _run(self, seek, *args):
        cmd = [ga_media._ffmpeg(), '-nostdin', '-hide_banner', '-nostats', '-y', '-copyts',
               *seek, '-f', 'mpegts', '-i', str(self.path), *args]
        return subprocess.run(cmd, capture_output=True, check=True, timeout=15,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def _audio_from(self, start, filters, *output):
        # Seek a little early, then trim exactly in sample units. Do not count PTS gaps as sound.
        hz = recorder.AUDIO_HZ
        seek = ['-ss', str(start / hz - 2)] if start > 2 * hz else []
        return self._run(seek, '-map', '0:a:0', '-af',
                         f'aresample={hz},asettb=1/{hz},atrim=start_pts={start},{filters}', *output)

    def _levels(self, start):
        # Metadata only. Recheck the last (possibly partial) 100 ms window next poll.
        block = recorder.AUDIO_HZ // 10
        result = self._audio_from(start,
            f'asetnsamples=n={block}:p=0,astats=metadata=1:reset=1:measure_perchannel=none:'
            'measure_overall=RMS_level,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-',
            '-f', 'null', '-')
        for pts, level in re.findall(rb'pts:\s*(\d+)[^\n]*\nlavfi.astats.Overall.RMS_level=(\S+)', result.stdout):
            yield int(pts), float(level) > -42

    def _audio(self):
        hz = recorder.AUDIO_HZ
        result = self._audio_from(self.cursor, 'ashowinfo', '-f', 'flac', 'pipe:1')
        times = re.findall(rb'pts:(\d+) .*?nb_samples:(\d+)', result.stderr)
        if not times: return []
        first = int(times[0][0]); end = sum(map(int, times[-1]))
        ref = ga_media.snapshot(result.stdout, 'audio')
        if ref['type'] != 'audio_ref': return [ref]
        self.cursor = end
        return [_text(f'audio {first/hz:.3f}–{end/hz:.3f}s'), ref]

    def _video(self, *, probe=False):
        # Overwrite one temporary image, not the TS. Preserve the native video PTS.
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / 'last.jpg'
            result = self._run(['-sseof', '-2'], '-map', '0:v:0', '-vf',
                               'settb=AVTB,showinfo=checksum=0',
                               '-fps_mode', 'passthrough', '-q:v', '3', '-update', '1', str(image))
            times = re.findall(rb'\bpts:\s*(\d+)\s+pts_time:', result.stderr)
            if not times or int(times[-1]) <= self.frame: return False if probe else []
            pts = int(times[-1])
            label = f'{self.source} {pts/1e6:.3f}s'
            # Compare to the last delivered image, not the last sample: small edits accumulate.
            from PIL import Image, ImageChops
            with Image.open(image) as src:
                preview = src.reduce(4)
            if self.last_sent is not None and self.last_sent.size == preview.size:
                # Take absolute differences before luma conversion to retain color changes.
                hist = ImageChops.difference(preview, self.last_sent).convert('L').histogram()
                if sum(hist[16:]) < 16 and sum(hist[6:]) < 256:
                    if probe: return False
                    self.frame = pts
                    return [_text(f'{label} 无变化')]
            if probe: return True
            ref = ga_media.snapshot(image)
            if ref['type'] != 'image_ref': return [ref]
            self.frame, self.last_sent = pts, preview
            return [_text(label), ref]

    def wait_for_change(self, proc, audio, interrupted):
        # Local probe state only: read() still gets every sample, including silence.
        scan = self.cursor
        last_sound = deadline = None
        while proc.poll() is None and not interrupted():
            now = time.monotonic()
            if deadline is not None and now >= deadline: return
            if self.path.exists() and self.path.stat().st_size:
                if audio:
                    for scan, loud in self._levels(scan):
                        if loud: last_sound = scan
                if last_sound is not None:
                    # Start of last loud block + 100 ms block + 300 ms quiet.
                    if scan - last_sound >= recorder.AUDIO_HZ * 4 // 10: return
                    if deadline is None: deadline = now + 5
                elif self._video(probe=True):
                    return
            # Deduct probe time and wake immediately on recorder exit.
            wake = min(now + 0.5, deadline) if deadline is not None else now + 0.5
            try: proc.wait(timeout=max(0, wake - time.monotonic()))
            except subprocess.TimeoutExpired: pass

    def read(self, audio=True):
        if not self.path.exists() or not self.path.stat().st_size: return []
        blocks = []
        for extract in ([self._audio, self._video] if audio else [self._video]):
            try:
                blocks.extend(extract())
            except (OSError, subprocess.SubprocessError) as exc:
                source = self.source if extract == self._video else 'audio'
                blocks.append(_text(f'{source} unavailable: {type(exc).__name__}'))
        return blocks


def _launch(path, audio, demo, video):
    cmd = [sys.executable, recorder.__file__, str(path), '--audio', audio, f'--video={video}']
    if demo: cmd += ['--demo', '--seconds', '120']
    env = os.environ.copy()
    if sys.platform == 'darwin':
        from .mac import PANEL
        if not PANEL.is_file():
            raise RuntimeError('Run python plugins/ga_live/mac.py [/path/to/ffmpeg-9.1] first')
        if not recorder.is_stream(video):  # bundled capture build has no network protocols
            env['PATH'] = str(PANEL.parent) + os.pathsep + env.get('PATH', '')
    preview = sys.platform == 'darwin' and video != 'screen'
    if preview: cmd.append('--preview')
    with path.with_suffix('.log').open('wb') as log:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=log, env=env,
                                stdout=subprocess.PIPE if preview else None,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    panel = None
    if sys.platform == 'darwin':
        # Both GA and the stop button can write q directly to FFmpeg's stdin.
        try:
            flags = ['--demo'] if demo else []
            if preview: flags.append('--camera')
            panel = subprocess.Popen([PANEL, path] + flags,
                                     stdin=subprocess.DEVNULL, stdout=proc.stdin)
        except OSError:
            proc.kill()
            proc.wait()
            raise
    return proc, panel


def attach(handler, *, video='screen', audio='default', demo=False):
    """Start once per task and return the recording path. Demo uses no devices.

    With explicit consent, video='camera' or a camera name replaces screen capture.
    HTTP(S)/RTSP(S) video URLs are video-only; authenticate outside Live.
    Use audio='none' for silent video. On Linux select cameras by /dev/videoN.
    """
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
        ffmpeg = ga_media._ffmpeg()
    except (ImportError, RuntimeError) as exc:
        raise RuntimeError('Install FFmpeg with libopus or pip install imageio-ffmpeg') from exc
    path = Path(tempfile.mkdtemp(prefix='live_', dir=handler.cwd)).resolve() / 'live.ts'
    reader = _Reader(path, video)
    proc, panel = _launch(path, audio, demo, video)
    done = threading.Event()
    idle = '[Live] Continue observing.'

    def close():
        if idle in handler._done_hooks: handler._done_hooks.remove(idle)
        if hooks.get(key) is turn_end: hooks.pop(key, None)
        done.set()

    def relay(preview):
        # Always drain the recorder, even if the decoder stalls or exits. A
        # congested preview can resync at the next TS headers and keyframe.
        sink = preview.stdin if preview else None
        with proc.stdout as source:
            while data := source.read1(65536):
                if sink is None: continue
                try:
                    while data:
                        data = data[os.write(sink.fileno(), data):]
                except BlockingIOError:
                    continue
                except OSError:
                    sink.close()
                    sink = None
        if sink: sink.close()

    def supervise():
        # agentmain signals cancellation in finally, including on backend failures.
        preview = None
        thumb = path.with_suffix('.jpg')
        if proc.stdout:
            try:
                preview = subprocess.Popen([
                    ffmpeg, '-nostdin', '-loglevel', 'quiet', '-analyzeduration', '100000',
                    '-threads', '1', '-f', 'mpegts', '-i', 'pipe:0', '-fps_mode', 'passthrough',
                    '-threads', '1', '-update', '1', '-atomic_writing', '1', str(thumb)],
                    stdin=subprocess.PIPE)
                os.set_blocking(preview.stdin.fileno(), False)
            except OSError:
                if preview:
                    preview.kill()
                    preview.wait()
            threading.Thread(target=relay, args=(preview,), name='ga_live_preview', daemon=True).start()
        while not handler.code_stop_signal and not done.wait(0.25):
            if proc.poll() is not None or (panel and panel.poll() is not None): break
        if proc.poll() is None:
            try: proc.stdin.write(b'q\n')
            except OSError: pass
        try: proc.stdin.close()
        except OSError: pass
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        if panel and panel.poll() is None:
            panel.terminate()
            panel.wait()
        if preview:
            preview.terminate()
            try: preview.wait(timeout=1)
            except subprocess.TimeoutExpired:
                preview.kill()
                preview.wait()
            try: thumb.unlink(missing_ok=True)
            except OSError: pass
        # Keep the tail for the next turn unless the task itself was cancelled.
        while not handler.code_stop_signal and not done.wait(0.25): pass
        close()

    def interrupted():
        parent = handler.parent
        if done.is_set() or handler.code_stop_signal or parent.intervene or parent.extrakeyinfo:
            return True
        return parent.task_dir and any((Path(parent.task_dir) / name).exists()
                                       for name in ('_intervene', '_keyinfo'))

    def turn_end(ctx):
        if ctx['self'] is not handler or done.is_set(): return
        if (ctx['exit_reason'] and not ctx['next_prompt']) or ctx['turn'] >= handler.max_turns:
            return close()
        # A bare Python pass is also an idle turn, not a multi-step action.
        calls = ctx.get('tool_calls') or []
        waiting = ctx['exit_reason'] and idle in ctx['next_prompt']
        if len(calls) == 1 and calls[0]['tool_name'] == 'code_run':
            args = calls[0]['args']
            if (args.get('type') or 'python') == 'python' and (args.get('code') or args.get('script') or '').strip() == 'pass':
                waiting = True
        if waiting and not (ctx.get('injprompt') or ctx.get('injkeyinfo')):
            try: reader.wait_for_change(proc, audio != 'none', interrupted)
            except (OSError, subprocess.SubprocessError): pass  # fall back to normal read
            if done.is_set() or handler.code_stop_signal: return close()
        ended = proc.poll() is not None
        if not ended and idle not in handler._done_hooks:
            handler._done_hooks.append(idle)
        try:
            handler._media.extend(reader.read(audio != 'none'))
            if ended:
                msg = 'ended' if path.exists() and path.stat().st_size else f'failed; check {path.parent}'
                handler._media.append(_text(msg))
        except Exception as exc:
            handler._media.append(_text(f'error: {exc}'))
        finally:
            if ended: close()

    turn_end.source = (video, audio, demo)
    turn_end.path = str(path)
    hooks[key] = turn_end
    threading.Thread(target=supervise, name='ga_live', daemon=True).start()
    return turn_end.path
