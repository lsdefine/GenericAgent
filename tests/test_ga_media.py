"""Offline: python -m unittest discover -s tests -p test_ga_media.py"""
import base64
import hashlib
import io
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import ga_media as media
import llmcore


class MediaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cache = patch.object(media, 'CACHE', Path(tmp.name))
        cache.start()
        self.addCleanup(cache.stop)

    def test_touch_without_nofollow_support(self):
        real = media.os.utime
        def utime(path, *a, follow_symlinks=True, **k):
            if not follow_symlinks: raise NotImplementedError('utime: follow_symlinks unavailable')
            return real(path, *a, follow_symlinks=follow_symlinks, **k)
        with patch.object(media.os, 'supports_follow_symlinks', set()), \
                patch.object(media.os, 'utime', utime), \
                patch.object(media, '_image', lambda d: (d, {'type': 'image_ref'})):
            ref = media.snapshot(b'data')
            self.assertEqual(media.snapshot(b'data'), ref)
            path = media.CACHE / ref['sha256']
            real(path, (0, 0))
            self.assertEqual(media.expand(ref)['type'], 'image')
            self.assertGreater(path.stat().st_mtime, 0)

    def test_optional_encoder(self):
        with patch.object(media, '_ffmpeg', side_effect=ImportError):
            error = media.snapshot(b'data', 'audio')
            self.assertEqual(error['type'], 'text')
            self.assertIn('pip install imageio-ffmpeg', error['text'])

    def test_opus_history(self):
        try:
            media._ffmpeg()
        except (ImportError, RuntimeError, OSError):
            self.skipTest('needs FFmpeg with libopus')
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as f:
            f.setparams((1, 2, 16000, 0, 'NONE', ''))
            f.writeframes(b'\x13\x01' * 16000)
        ref = media.snapshot(buf.getvalue(), 'audio')
        self.assertEqual(ref['type'], 'audio_ref', ref)
        self.assertAlmostEqual(ref['duration'], 1, places=2)
        self.assertEqual(ref, media.snapshot(buf.getvalue(), 'audio'))
        history = [{'role': 'user', 'content': [ref]}]
        with patch.object(media, '_ffmpeg', side_effect=AssertionError):
            self.assertEqual(llmcore._fix_messages(history)[0]['content'][0]['type'], 'text')
            wire = llmcore._msgs_claude2oai(llmcore._fix_messages(history, allow_audio=True))
        audio = wire[0]['content'][0]['input_audio']
        self.assertEqual(audio['format'], 'opus')
        self.assertIn(b'OpusHead', base64.b64decode(audio['data'])[:64])
        part = llmcore._to_responses_input(wire)[0]['content'][0]
        self.assertEqual(part['audio_url'], 'data:audio/ogg;base64,' + audio['data'])
        self.assertEqual(history[0]['content'][0]['type'], 'audio_ref')

    def test_image_formats(self):
        try:
            from PIL import Image, features
        except ImportError:
            self.skipTest('needs Pillow')
        for size, mime in [(16, 'image/png'), (640, 'image/webp' if features.check('webp') else 'image/jpeg')]:
            buf = io.BytesIO()
            Image.effect_noise((size, size), 60).save(buf, 'PNG')
            ref = media.snapshot(buf.getvalue())
            self.assertEqual(media.expand(ref)['source']['media_type'], mime)

    def test_budget_protects_prefix_and_recent(self):
        data = b'x' * 800000
        digest = hashlib.sha256(data).hexdigest()
        (media.CACHE / digest).write_bytes(data)
        ref = {'type': 'audio_ref', 'sha256': digest, 'duration': 30}
        history = [{'content': [ref]} for _ in range(4)] + [{'content': []} for _ in range(3)]
        media.trim_media(history, kp=1)
        self.assertEqual([m['content'][0]['type'] for m in history[:4]],
                         ['audio_ref', 'text', 'text', 'audio_ref'])
