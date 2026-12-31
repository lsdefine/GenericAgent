"""Local immutable snapshots for native images and audio. Codecs load only on ingestion."""
import base64
import hashlib
import io
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
import time

# Keep the on-disk namespace: old histories hold only the digest.
CACHE = Path(__file__).resolve().parent / 'temp' / '.ga_images'
REF_TYPES = ('image_ref', 'audio_ref')
FORMATS = ('PNG', 'JPEG', 'GIF', 'WEBP')
MAX_BYTES = 16 * 1024 * 1024


def unavailable(reason, kind='image'):
    if kind == 'audio': return {'type': 'text', 'text': f'[Audio unavailable: {reason}]'}
    return {'type': 'text', 'text': f'[Image unavailable: {reason}. Use vision SOP.]'}


def _prune():
    """Best effort, only our own regular snapshots; no timer or background thread."""
    cutoff = time.time() - 90 * 86400
    try:
        if CACHE.is_symlink(): return
        for path in CACHE.iterdir():
            if not re.fullmatch('[0-9a-f]{64}', path.name): continue
            try:
                info = path.lstat()
                if stat.S_ISREG(info.st_mode) and info.st_mtime < cutoff:
                    path.unlink()
            except OSError:
                pass
    except OSError:
        pass


def _image(data):
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(data), formats=FORMATS) as img:
        if img.width * img.height > 32000000:
            return None, unavailable('over 32 MP')
        img.thumbnail((1536, 1536))
        frame = ImageOps.exif_transpose(img).convert('RGBA' if 'A' in img.getbands() or 'transparency' in img.info else 'RGB')
        frame.info.clear()
        out = io.BytesIO()
        frame.save(out, 'PNG')
        data = out.getvalue()
        if len(data) > 200_000:
            from PIL import features
            out = io.BytesIO()
            if features.check('webp'):
                frame.save(out, 'WEBP', quality=85, method=3)
            elif frame.mode == 'RGB' or frame.getextrema()[3][0] == 255:
                frame.convert('RGB').save(out, 'JPEG', quality=90)
            if 0 < out.tell() < len(data): data = out.getvalue()
    return data, {'type': 'image_ref', 'width': frame.width, 'height': frame.height}


def _ffmpeg():
    import shutil
    if exe := shutil.which('ffmpeg'): return exe
    from imageio_ffmpeg import get_ffmpeg_exe
    return get_ffmpeg_exe()


def _audio(data):
    import subprocess
    try:
        exe = _ffmpeg()
    except (ImportError, RuntimeError, OSError):
        return None, unavailable('FFmpeg not found. Run python -m pip install imageio-ffmpeg and retry.', 'audio')
    # Seekable input also handles M4A with a trailing index. No playlists or URLs.
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'input'
        path.write_bytes(data)
        cmd = [exe, '-nostdin', '-v', 'error', '-xerror', '-protocol_whitelist', 'file',
               '-format_whitelist', 'wav,mp3,flac,ogg,mov,aac,matroska', '-i', str(path),
               '-map', '0:a:0', '-map_metadata', '-1', '-map_chapters', '-1']

        def run(*args):
            return subprocess.run([*cmd, *args, 'pipe:1'], capture_output=True, check=True, timeout=60)

        try:
            # Probe without ffprobe (not bundled by imageio-ffmpeg). Keep stereo for music.
            info = run('-frames:a', '0', '-c:a', 'copy', '-f', 'framecrc').stdout
            rate = '24k' if b': mono' in info else '96k'
            result = run('-c:a', 'libopus', '-b:a', rate, '-af', 'asetpts=N/SR/TB',
                         '-fflags', '+bitexact', '-progress', 'pipe:2', '-fs', str(MAX_BYTES), '-f', 'ogg')
        except subprocess.CalledProcessError as exc:
            if b'Unknown encoder' in exc.stderr:
                return None, unavailable('Install FFmpeg with libopus support and retry.', 'audio')
            return None, unavailable('invalid or unsupported audio', 'audio')
        except subprocess.TimeoutExpired:
            return None, unavailable('FFmpeg timed out; try a shorter clip', 'audio')
    if len(result.stdout) >= MAX_BYTES: return None, unavailable('encoded audio too large', 'audio')
    times = re.findall(rb'^out_time_us=(\d+)', result.stderr, re.M)
    if not times or not int(times[-1]): return None, unavailable('empty audio', 'audio')
    return result.stdout, {'type': 'audio_ref', 'duration': int(times[-1]) / 1e6}


def snapshot(source, kind='image'):
    """Explicit local path, bytes or base64 source. Never fetch URLs."""
    try:
        if isinstance(source, dict):
            if source.get('type') != 'base64' or len(source.get('data', '')) > MAX_BYTES * 4 // 3 + 4:
                return unavailable('invalid or oversized source', kind)
            data = base64.b64decode(source['data'], validate=True)
        elif isinstance(source, bytes): data = source
        else:
            path = Path(source)
            if not path.is_file() or path.stat().st_size > MAX_BYTES:
                return unavailable('missing or oversized file', kind)
            data = path.read_bytes()
        if len(data) > MAX_BYTES: return unavailable('oversized source', kind)
        data, ref = _audio(data) if kind == 'audio' else _image(data)
        if data is None: return ref
        digest = hashlib.sha256(data).hexdigest()
        dest = CACHE / digest
        if dest.is_file():
            os.utime(dest, follow_symlinks=os.utime not in os.supports_follow_symlinks)
        else:
            CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
                tmp.write(data)
            try:
                os.replace(tmp.name, dest)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        if secrets.randbelow(100) == 0: _prune()
        return dict(ref, sha256=digest)
    except ImportError as exc:
        return {'type': 'text', 'text': f'[Image unavailable: {exc}. Install Pillow (python -m pip install Pillow) and retry.]'}
    except Exception as exc:  # unreadable attachments must not abort the task
        return unavailable(type(exc).__name__, kind)


def expand(ref):
    audio = ref.get('type') == 'audio_ref'
    digest = ref.get('sha256')
    if isinstance(digest, str) and re.fullmatch('[0-9a-f]{64}', digest):
        try:
            path = CACHE / digest
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() == digest:
                # Keep active references alive without writing metadata every turn.
                try:
                    if path.lstat().st_mtime < time.time() - 86400:
                        os.utime(path, follow_symlinks=os.utime not in os.supports_follow_symlinks)
                except OSError:
                    pass
                encoded = base64.b64encode(data).decode('ascii')
                if audio:
                    fmt = 'opus' if data.startswith(b'OggS') else 'wav'
                    return {'type': 'input_audio', 'input_audio': {'format': fmt, 'data': encoded}}
                if data.startswith(b'RIFF') and data[8:12] == b'WEBP': mime = 'image/webp'
                elif data.startswith(b'\x89PNG'): mime = 'image/png'
                else: mime = 'image/jpeg'
                return {'type': 'image', 'source': {'type': 'base64', 'media_type': mime,
                        'data': encoded}}
        except OSError:
            pass
    return unavailable('missing or corrupt snapshot', 'audio' if audio else 'image')


def trim_media(history, kp=0, keep_recent=4, force_audio=False):
    """Trim >8 images to 4 and >4 MiB to 2 MiB, protecting prefix and current input."""
    total, images, candidates = 0, 0, []
    for i, msg in enumerate(history):
        blocks = msg.get('content')
        if not isinstance(blocks, list): continue
        for j, block in enumerate(blocks):
            if not isinstance(block, dict) or block.get('type') not in REF_TYPES: continue
            digest = block.get('sha256')
            if not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest): continue
            try: size = 4 * (((CACHE / digest).stat().st_size + 2) // 3)
            except OSError: continue
            total += size
            images += block['type'] == 'image_ref'
            if kp <= i < len(history) - 1: candidates.append((blocks, j, size, i))
    if force_audio:
        old = [(b, j) for b, j, _, i in candidates if i < len(history) - keep_recent and b[j]['type'] == 'audio_ref']
        for blocks, j in old: blocks[j] = {'type': 'text', 'text': '[Older audio omitted]'}
        return bool(old)
    target = 2 << 20 if total > 4 << 20 else total
    drop = images - 4 if images > 8 else 0
    for blocks, j, size, i in candidates:
        kind = blocks[j]['type'].removesuffix('_ref')
        if not (drop > 0 and kind == 'image' or total > target and i < len(history) - keep_recent): continue
        blocks[j] = {'type': 'text', 'text': f'[Older {kind} omitted for upload budget]'}
        total -= size
        drop -= kind == 'image'


def cost(msg):
    """Estimated extra chars (3/token); 25 tokens/s of audio, not server usage."""
    blocks = msg.get('content')
    if not isinstance(blocks, list): return 0
    tokens = 0
    for b in blocks:
        if not isinstance(b, dict): continue
        if b.get('type') == 'image_ref':
            tokens += 100 + 256 * ((b['width'] + 511) // 512) * ((b['height'] + 511) // 512)
        elif b.get('type') == 'audio_ref':
            tokens += max(1, round(b['duration'] * 25))
    return 3 * tokens
