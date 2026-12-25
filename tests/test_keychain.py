"""Offline: python -m unittest discover -s tests -p test_keychain.py"""
import getpass
import hashlib
import importlib.util
import json
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch

_MOD_PATH = pathlib.Path(__file__).resolve().parent.parent / "memory" / "keychain.py"


def _load_keychain(home: pathlib.Path, *, user: str, login=None):
    spec = importlib.util.spec_from_file_location("_test_keychain_mod", _MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    login_patch = (
        patch.object(os, "getlogin", side_effect=login)
        if isinstance(login, BaseException) or (isinstance(login, type) and issubclass(login, BaseException))
        else patch.object(os, "getlogin", return_value=login)
    )
    with patch.object(pathlib.Path, "home", return_value=home), \
            patch.object(getpass, "getuser", return_value=user), \
            login_patch:
        spec.loader.exec_module(mod)
    return mod


class KeychainTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = pathlib.Path(tmp.name)

    def test_mismatched_tty_login_uses_active_user(self):
        su_mod = _load_keychain(self.home, user="alice", login="root")
        su_mod.keys.set("api_key", "secret-123456")

        headless_mod = _load_keychain(self.home, user="alice", login=OSError("no tty"))
        self.assertEqual(headless_mod.keys.api_key.use(), "secret-123456")
        self.assertFalse((self.home / "ga_keychain.enc.bak").exists())

        ssh_mod = _load_keychain(self.home, user="alice", login="alice")
        self.assertEqual(ssh_mod.keys.api_key.use(), "secret-123456")

    def test_migrates_legacy_login_encrypted_keychain(self):
        legacy_mask = hashlib.sha256(b"root@ga_keychain").digest()
        payload = json.dumps({"token": "legacy-secret"}).encode()
        encrypted = bytes(b ^ legacy_mask[i % len(legacy_mask)] for i, b in enumerate(payload))
        (self.home / "ga_keychain.enc").write_bytes(encrypted)

        su_mod = _load_keychain(self.home, user="alice", login="root")
        self.assertEqual(su_mod.keys.token.use(), "legacy-secret")
        self.assertFalse((self.home / "ga_keychain.enc.bak").exists())

        headless_mod = _load_keychain(self.home, user="alice", login=OSError("no tty"))
        self.assertEqual(headless_mod.keys.token.use(), "legacy-secret")

    def test_corrupt_keychain_moves_to_bak(self):
        (self.home / "ga_keychain.enc").write_bytes(b"\xff\xfe\xfdnot-json")

        mod = _load_keychain(self.home, user="alice", login="root")
        self.assertEqual(mod.keys.ls(), [])
        self.assertTrue((self.home / "ga_keychain.enc.bak").exists())

    def test_falls_back_to_getlogin_when_getuser_fails(self):
        spec = importlib.util.spec_from_file_location("_test_keychain_fallback", _MOD_PATH)
        mod = importlib.util.module_from_spec(spec)
        with patch.object(pathlib.Path, "home", return_value=self.home), \
                patch.object(getpass, "getuser", side_effect=OSError("no passwd entry")), \
                patch.object(os, "getlogin", return_value="ttyuser"):
            spec.loader.exec_module(mod)
        self.assertEqual(mod._user, "ttyuser")
