"""Local immutable snapshots for native user image blocks. No Pillow import on text turns."""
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

CACHE = Path(__file__).resolve().parent / 'temp' / '.ga_images'
FORMATS = ('PNG', 'JPEG', 'GIF', 'WEBP')
MAX_BYTES = 16 * 1024 * 1024


def unavailable(reason):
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


def snapshot(source):
    """Accept an explicit attachment path or a Claude base64 source. Never fetch URLs."""
    try:
        from PIL import Image, ImageOps
        if isinstance(source, dict):
            if source.get('type') != 'base64' or len(source.get('data', '')) > MAX_BYTES * 4 // 3 + 4:
                return unavailable('invalid or oversized source')
            data = base64.b64decode(source['data'], validate=True)
        else:
            path = Path(source)
            if not path.is_file() or path.stat().st_size > MAX_BYTES:
                return unavailable('missing or oversized file')
            data = path.read_bytes()
        with Image.open(io.BytesIO(data), formats=FORMATS) as img:
            if img.width * img.height > 32000000:
                return unavailable('over 32 MP')
            img.thumbnail((1536, 1536))
            frame = ImageOps.exif_transpose(img).convert('RGBA' if 'A' in img.getbands() or 'transparency' in img.info else 'RGB')
            frame.info.clear()
            out = io.BytesIO()
            frame.save(out, 'PNG')
            data = out.getvalue()
            # Keep transparency lossless; fully opaque RGBA screenshots can use JPEG.
            if len(data) > 200_000 and (frame.mode == 'RGB' or frame.getextrema()[3][0] == 255):
                jpeg = io.BytesIO()
                frame.convert('RGB').save(jpeg, 'JPEG', quality=90)
                if jpeg.tell() < len(data): data = jpeg.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        dest = CACHE / digest
        if dest.is_file():
            os.utime(dest, follow_symlinks=False)
        else:
            CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
                tmp.write(data)
            try:
                os.replace(tmp.name, dest)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        if secrets.randbelow(100) == 0: _prune()
        return {'type': 'image_ref', 'sha256': digest, 'width': frame.width, 'height': frame.height}
    except ImportError as exc:
        return {'type': 'text', 'text': f'[Image unavailable: {exc}. Install Pillow (python -m pip install Pillow) and retry.]'}
    except Exception as exc:  # unreadable attachments must not abort the task
        return unavailable(type(exc).__name__)


def expand(ref):
    digest = ref.get('sha256')
    if isinstance(digest, str) and re.fullmatch('[0-9a-f]{64}', digest):
        try:
            path = CACHE / digest
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() == digest:
                # Keep active references alive without writing metadata every turn.
                try:
                    if path.lstat().st_mtime < time.time() - 86400:
                        os.utime(path, follow_symlinks=False)
                except OSError:
                    pass
                mime = 'image/png' if data.startswith(b'\x89PNG') else 'image/jpeg'
                return {'type': 'image', 'source': {'type': 'base64', 'media_type': mime,
                        'data': base64.b64encode(data).decode('ascii')}}
        except OSError:
            pass
    return unavailable('missing or corrupt snapshot')


def trim_images(history, kp=0, keep_recent=4):
    """Above 4 MiB of inline Base64, omit oldest unprotected images down to 2 MiB."""
    total, candidates = 0, []
    for i, msg in enumerate(history):
        blocks = msg.get('content')
        if not isinstance(blocks, list): continue
        for j, block in enumerate(blocks):
            if not isinstance(block, dict) or block.get('type') != 'image_ref': continue
            digest = block.get('sha256')
            if not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest): continue
            try: size = 4 * (((CACHE / digest).stat().st_size + 2) // 3)
            except OSError: continue
            total += size
            if kp <= i < len(history) - keep_recent: candidates.append((blocks, j, size))
    if total <= 4 << 20: return
    for blocks, j, size in candidates:
        blocks[j] = {'type': 'text', 'text': '[Older image omitted for upload budget]'}
        total -= size
        if total <= 2 << 20: break


def cost(msg):
    """Extra character budget: conservative tile estimate, not a server token count."""
    blocks = msg.get('content')
    if not isinstance(blocks, list): return 0
    return sum(3 * (100 + 256 * ((b['width'] + 511) // 512) * ((b['height'] + 511) // 512))
               for b in blocks if isinstance(b, dict) and b.get('type') == 'image_ref')
