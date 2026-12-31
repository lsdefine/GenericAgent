"""Record the desktop or a camera and one audio input to a growing MPEG-TS file. Stop with q or Ctrl+C.

    python recorder.py --list
    python recorder.py live.ts                         # macOS / Linux X11, default audio
    python recorder.py live.ts --audio "Microphone (...)"  # Windows DirectShow name
    python recorder.py face.ts --video camera          # default camera instead of screen
    python recorder.py silent.ts --audio none
    python recorder.py test.ts --demo --seconds 5      # synthetic, no devices

Requires FFmpeg (PATH or optional imageio-ffmpeg) with platform capture drivers; preview needs mjpeg, image2, tee, fifo and null.
"""
import argparse
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys


def ffmpeg():
    if exe := shutil.which('ffmpeg'):
        return exe
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        return get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        raise SystemExit('Install FFmpeg or run: python -m pip install imageio-ffmpeg')


def device_list(exe):
    if sys.platform == 'darwin':
        args = ['-f', 'avfoundation', '-list_devices', 'true', '-i', '']
    elif sys.platform == 'win32':
        args = ['-f', 'dshow', '-list_devices', 'true', '-i', 'dummy']
    elif sys.platform.startswith('linux'):
        args = ['-sources', 'pulse']
    else:
        raise SystemExit(f'Unsupported platform: {sys.platform}')
    # DirectShow and AVFoundation normally finish enumeration with AVERROR_EXIT.
    result = subprocess.run([exe, '-hide_banner', *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = result.stdout.decode('utf-8', errors='replace')
    return text, 0 if 'Immediate exit requested' in text else result.returncode


def is_stream(source):
    return source.lower().startswith(('http://', 'https://', 'rtsp://', 'rtsps://'))


def inputs(fps, audio, demo, source='screen'):
    if not source.strip() or (demo and source != 'screen'):
        raise SystemExit('Specify a video source or --demo, not both')
    if is_stream(source):
        rtsp = source.lower().startswith(('rtsp:', 'rtsps:'))
        transport = ['-rtsp_transport', 'tcp'] if rtsp else []
        return [*transport, '-protocol_whitelist', 'http,https,tcp,tls,udp,rtp,crypto',
                '-timeout' if rtsp else '-rw_timeout', '5000000', '-i', source]
    if demo:
        video = ['-re', '-f', 'lavfi', '-i', f'testsrc2=size=640x360:rate={fps}']
        sound = ['-re', '-f', 'lavfi', '-i', 'sine=frequency=880:sample_rate=48000']
    elif sys.platform == 'darwin':
        # Keep both tracks on one capture clock. Use FFmpeg 9.1+ for the AVFoundation buffer fix.
        if source != 'screen':
            # AVFoundation accepts screen indices as cameras and ':' starts the audio selector.
            if ':' in source or re.match(r'\s*([+-]?\d|Capture screen |none|default)', source):
                raise SystemExit('Use --video camera or an AVFoundation camera name from --list')
            name = 'default' if source == 'camera' else source
            return ['-f', 'avfoundation', '-framerate', '30', '-pixel_format', 'nv12', '-i', f'{name}:{audio}']
        return ['-f', 'avfoundation', '-framerate', fps, '-capture_cursor', '1',
                '-pixel_format', 'uyvy422', '-i', f'Capture screen 0:{audio}']
    elif sys.platform == 'win32':
        if audio == 'default':
            raise SystemExit('Use --list, then --audio "DirectShow device name" or --audio none')
        if source != 'screen':
            if source == 'camera':
                devices, _ = device_list(ffmpeg())
                first = re.search(r'"([^"\n]+)" \(video\)', devices)
                if not first: raise SystemExit('No DirectShow camera found; check --list')
                source = first[1]
            if ':' in source: raise SystemExit('Use a DirectShow camera name without colons')
            video = ['-f', 'dshow', '-i', f'video={source}']
        else:
            video = ['-f', 'gdigrab', '-framerate', fps, '-i', 'desktop']
        sound = ['-f', 'dshow', '-i', f'audio={audio}']
    elif sys.platform.startswith('linux'):
        if source != 'screen':
            device = '/dev/video0' if source == 'camera' else source
            if not re.fullmatch(r'/dev/video[0-9]+', device): raise SystemExit('Expected a /dev/videoN device')
            video = ['-f', 'v4l2', '-i', device]
        else:
            display = os.getenv('DISPLAY')
            if not display or os.getenv('XDG_SESSION_TYPE') == 'wayland' or os.getenv('WAYLAND_DISPLAY'):
                raise SystemExit('Requires an X11 desktop; native Wayland capture is not supported')
            video = ['-f', 'x11grab', '-framerate', fps, '-i', display]
        sound = ['-f', 'pulse', '-i', audio]
    else:
        raise SystemExit(f'Unsupported platform: {sys.platform}')
    return video if audio == 'none' else video + sound


AUDIO_HZ = 24000
MAX_EDGE = 1024  # Limit Live frames without reducing ordinary screenshot resolution.


def mic_command(path, audio):
    from .mac import PANEL
    exe = PANEL.with_name('ffmpeg')
    return [str(exe) if exe.is_file() else ffmpeg(), '-hide_banner', '-n',
           '-f', 'avfoundation', '-i', f'none:{audio}', '-ac', '1', '-ar', str(AUDIO_HZ),
           '-c:a', 'aac', '-b:a', '64k', '-muxdelay', '0', '-flush_packets', '1', '-f', 'mpegts', str(path)]


def command(args):
    fps = str(args.fps)
    sources = inputs(fps, args.audio, args.demo, args.video)
    if sys.platform == 'darwin' and is_stream(args.video) and args.audio != 'none': sources = ['-use_wallclock_as_timestamps', '1', *sources, '-f', 'avfoundation', '-i', f'none:{args.audio}', '-map', '1:a', '-c:a', 'aac', '-af', 'aresample=24000:async=1000']
    # HTTP MJPEG has no sender clock. Keep real arrival times even with a separate mic.
    if args.video.lower().startswith(('http://', 'https://')) and args.audio == 'none':
        sources = ['-use_wallclock_as_timestamps', '1', '-threads', '1', *sources]
    cmd = [ffmpeg(), '-hide_banner', '-n', *sources, '-map', '0:v:0']
    if args.audio != 'none' and not is_stream(args.video):
        track = '0:a:0' if sys.platform == 'darwin' and not args.demo else '1:a:0'
        cmd += ['-map', track, '-c:a', 'aac', '-ac', '1', '-ar', str(AUDIO_HZ), '-b:a', '40k']
    duration = ['-t', str(args.seconds)] if args.seconds else []
    # Short GOP and immediate TS writes for readers seeking near the live edge.
    scale = (f"scale='min(iw,{MAX_EDGE})':'min(ih,{MAX_EDGE})':"
             'force_original_aspect_ratio=decrease:force_divisible_by=2:flags=fast_bilinear')
    # Cameras often reject low capture rates. Drop frames before scaling instead.
    filters = scale if args.video == 'screen' else f'fps={fps},{scale}'
    cmd += [*duration, '-vf', filters, '-pix_fmt', 'yuv420p',
            '-c:v', 'libx264', '-preset', 'veryfast', '-tune', 'zerolatency', '-crf', '23', '-g', fps,
            '-muxdelay', '0', '-flush_packets', '1', '-f', 'mpegts', str(args.output.absolute())]
    if args.preview and args.video != 'screen':
        # A bounded FIFO drops excess previews; the null sink keeps tee alive on JPEG write errors.
        jpg = re.sub(r"([\\'|])", r"\\\1", str(args.output.absolute().with_suffix('.jpg')))
        cmd += ['-map', '0:v:0', *duration, '-fpsmax', '30', '-threads', '1', '-c:v', 'mjpeg',
                '-vf', 'scale=320:360:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=fast_bilinear',
                '-f', 'tee', '-fifo_options', 'queue_size=2:drop_pkts_on_overflow=1',
                f'[f=image2:use_fifo=1:onfail=ignore:update=1:atomic_writing=1]{jpg}|[f=null]-']
    return cmd


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('output', nargs='?', type=Path, help='new local .ts file')
    parser.add_argument('--list', action='store_true', help='list input devices and exit')
    parser.add_argument('--video', default='screen', help='screen, camera, camera name (/dev/videoN on Linux), or HTTP(S)/RTSP(S) URL (video only)')
    parser.add_argument('--audio', default='default', help='audio input name, default, or none')
    parser.add_argument('--fps', type=int, default=5)
    parser.add_argument('--preview', action='store_true', help='refresh a sibling .jpg for camera/stream preview')
    parser.add_argument('--seconds', type=int, help='stop after this many seconds')
    parser.add_argument('--demo', action='store_true', help='synthetic video and tone instead of devices')
    args = parser.parse_args()
    if args.list:
        if sys.platform.startswith('linux'):
            print(*sorted(Path('/dev').glob('video[0-9]*')), sep='\n')
        text, status = device_list(ffmpeg())
        print(text, end='')
        return status
    if not args.output or args.output.suffix.lower() != '.ts':
        parser.error('specify a new .ts file')
    if args.preview and any(args.output.with_suffix(ext).exists() for ext in ('.jpg', '.jpg.tmp')):
        parser.error('preview already exists')
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error('output already exists or directory is missing')
    if not 1 <= args.fps <= 60 or (args.seconds is not None and args.seconds <= 0):
        parser.error('fps must be 1..60 and seconds must be positive')
    cmd = command(args)
    if os.name == 'posix':
        os.execv(cmd[0], cmd)  # one PID for stop signals
    return subprocess.call(cmd)


if __name__ == '__main__':
    sys.exit(main())
