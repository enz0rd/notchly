import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from notchly import updater

PAYLOAD = b"\x7fELF" + b"nova versao" * 100


def asset(data=PAYLOAD, name=updater.APPIMAGE_ASSET, digest=None, url=None):
    return {"name": name, "size": len(data),
            "digest": digest if digest is not None else "sha256:" + hashlib.sha256(data).hexdigest(),
            "browser_download_url": url or f"{updater.DOWNLOADS}v9.9.9/{name}"}


def fake_urlopen(data):
    def opener(request, timeout=None):
        response = io.BytesIO(data)
        response.__enter__ = lambda *a: response
        response.__exit__ = lambda *a: False
        return response
    return opener


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.app = self.dir / "Notchly.AppImage"
        self.app.write_bytes(b"\x7fELF velha")
        self.patches = [patch.object(updater, "STATE", self.dir / "update.json"),
                        patch.object(updater, "current_version", return_value="0.2.1"),
                        patch.object(updater, "install_kind", return_value=("appimage", self.app))]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def release(self, tag="v0.3.0", data=PAYLOAD, **kw):
        return {"tag_name": tag, "assets": [asset(data, **kw)]}


class VersionTests(unittest.TestCase):
    def test_compares_versions_numerically(self):
        self.assertGreater(updater.parse("v0.2.10"), updater.parse("0.2.9"))
        self.assertEqual(updater.parse("v1.0"), (1, 0))

    def test_source_checkout_has_no_version_and_never_updates(self):
        with patch.object(updater.Path, "read_text", side_effect=OSError):
            self.assertIsNone(updater.current_version())

    def test_picks_the_right_file_for_each_install(self):
        release = {"assets": [{"name": "Notchly-x86_64.AppImage"}, {"name": "notchly_0.3.0_amd64.deb"},
                              {"name": "notchly-0.3.0-1.x86_64.rpm"}]}
        self.assertEqual(updater.pick_asset(release, "appimage")["name"], "Notchly-x86_64.AppImage")
        self.assertEqual(updater.pick_asset(release, "deb")["name"], "notchly_0.3.0_amd64.deb")
        self.assertEqual(updater.pick_asset(release, "rpm")["name"], "notchly-0.3.0-1.x86_64.rpm")


class AppImageUpdateTests(Base):
    def test_newer_release_replaces_the_appimage(self):
        with patch.object(updater, "latest_release", return_value=self.release()), \
                patch.object(updater, "urlopen", fake_urlopen(PAYLOAD)):
            self.assertEqual(updater.check_and_install(log=Mock()), "0.3.0")
        self.assertEqual(self.app.read_bytes(), PAYLOAD)
        self.assertTrue(os.access(self.app, os.X_OK))
        self.assertEqual(list(self.dir.glob("*.update*")) + list(self.dir.glob("*.part")), [])

    def test_same_or_older_release_does_nothing(self):
        for tag in ("v0.2.1", "v0.1.9"):
            with patch.object(updater, "latest_release", return_value=self.release(tag)), \
                    patch.object(updater, "urlopen") as urlopen:
                self.assertIsNone(updater.check_and_install(log=Mock()))
            urlopen.assert_not_called()

    def test_prereleases_are_ignored(self):
        release = dict(self.release(), prerelease=True)
        with patch.object(updater, "latest_release", return_value=release):
            self.assertIsNone(updater.check_and_install(log=Mock()))

    def test_tampered_download_is_rejected_and_old_app_kept(self):
        with patch.object(updater, "latest_release", return_value=self.release()), \
                patch.object(updater, "urlopen", fake_urlopen(b"\x7fELF malicioso")):
            with self.assertRaisesRegex(updater.UpdateError, "checksum|larger"):
                updater.check_and_install(log=Mock())
        self.assertEqual(self.app.read_bytes(), b"\x7fELF velha")
        self.assertEqual(list(self.dir.glob("*.update*")) + list(self.dir.glob("*.part")), [])

    def test_requires_checksum_and_the_projects_own_download_address(self):
        for bad in (asset(digest=""), asset(url="https://example.com/Notchly-x86_64.AppImage")):
            with patch.object(updater, "latest_release", return_value={"tag_name": "v0.3.0", "assets": [bad]}), \
                    patch.object(updater, "urlopen", fake_urlopen(PAYLOAD)):
                with self.assertRaises(updater.UpdateError):
                    updater.check_and_install(log=Mock())
        self.assertEqual(self.app.read_bytes(), b"\x7fELF velha")

    def test_non_executable_download_is_rejected(self):
        data = b"<html>not an AppImage</html>"
        with patch.object(updater, "latest_release", return_value=self.release(data=data)), \
                patch.object(updater, "urlopen", fake_urlopen(data)):
            with self.assertRaisesRegex(updater.UpdateError, "not an executable"):
                updater.check_and_install(log=Mock())
        self.assertEqual(self.app.read_bytes(), b"\x7fELF velha")

    def test_user_is_told_once_after_restarting(self):
        updater.save_state(installed="0.2.1")
        self.assertEqual(updater.just_updated(), "0.2.1")
        self.assertIsNone(updater.just_updated())


class PackageUpdateTests(Base):
    def setUp(self):
        super().setUp()
        self.patches.append(patch.object(updater, "install_kind", return_value=("rpm", None)))
        self.patches.append(patch.object(updater.config, "STATE_DIR", self.dir))
        for item in self.patches[-2:]:
            item.start()

    def test_declined_password_is_not_asked_again_for_that_version(self):
        name = "notchly-0.3.0-1.x86_64.rpm"
        with patch.object(updater, "latest_release", return_value=self.release(name=name)), \
                patch.object(updater, "urlopen", fake_urlopen(PAYLOAD)), \
                patch.object(updater.shutil, "which", return_value="/usr/bin/x"), \
                patch.object(updater.subprocess, "run", return_value=Mock(returncode=126)) as run:
            self.assertIsNone(updater.check_and_install(log=Mock()))
            self.assertIsNone(updater.check_and_install(log=Mock()))
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][:2], ["pkexec", "dnf"])
        self.assertEqual(list((self.dir / "updates").iterdir()), [])


class EngineRestartTests(unittest.TestCase):
    def test_engine_exits_with_update_code_when_a_new_version_is_ready(self):
        from notchly import engine

        def run(self):
            self.update_ready = "0.3.0"

        with patch.object(engine.config, "STATE_DIR", Path(tempfile.mkdtemp())), \
                patch.object(engine.config, "is_configured", return_value=True), \
                patch.object(engine.config, "load", return_value={}), \
                patch.object(engine.Assistant, "__init__", return_value=None), \
                patch.object(engine.Assistant, "run", run), \
                patch.object(engine.signal, "signal"):
            self.assertEqual(engine.main(), engine.UPDATE_EXIT)


if __name__ == "__main__":
    unittest.main()
