"""tool/release_manifest.py: the update manifest's fields with aapt2 and apksigner stood in for,
and the script against a built APK (skipped without one or without ANDROID_HOME).

Run from apps/android: python3 -m unittest test/tool/release_manifest_test.py
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tool" / "release_manifest.py"
APK = Path(os.environ.get("LONORA_TEST_APK", ROOT / "build/app/outputs/flutter-apk/app-debug.apk"))


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(APK), *args], capture_output=True, text=True
    )


def load_script():
    spec = importlib.util.spec_from_file_location("release_manifest", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SIGNER = "ab" * 32
BADGING = "package: name='ai.lonora.android' versionCode='12' versionName='1.2.0'\n"
CERTS = f"Signer #1 certificate SHA-256 digest: {SIGNER}\nVerified using v2 scheme: true\n"


class UpdateManifestFieldsTest(unittest.TestCase):
    """--update-manifest without the Android SDK: aapt2's and apksigner's output stood in for."""

    def setUp(self) -> None:
        self.script = load_script()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.apk = Path(folder.name) / "lonora-android-1.2.0.apk"
        self.apk.write_bytes(b"not really an APK, but bytes to hash" * 1000)
        package = re.search(
            r"package: name='([^']+)' versionCode='(\d+)' versionName='([^']*)'", BADGING
        )
        badging = mock.patch.object(self.script, "_badging", return_value=(BADGING, package))
        badging.start()
        self.addCleanup(badging.stop)

    def manifest(self, certs: str = CERTS) -> dict[str, object]:
        with mock.patch.object(self.script, "_signing", return_value=certs):
            return self.script.update_manifest(
                self.apk, "https://lonora.io/download/lonora-android-1.2.0.apk", {}
            )

    def test_names_the_file_and_signer_sha256(self) -> None:
        self.assertEqual(
            self.manifest(),
            {
                "package": "ai.lonora.android",
                "version_name": "1.2.0",
                "version_code": 12,
                "url": "https://lonora.io/download/lonora-android-1.2.0.apk",
                "sha256": hashlib.sha256(self.apk.read_bytes()).hexdigest(),
                "signer_sha256": SIGNER,
            },
        )

    def test_the_digests_are_lower_case_hex(self) -> None:
        manifest = self.manifest()
        for key in ("sha256", "signer_sha256"):
            self.assertRegex(str(manifest[key]), r"^[0-9a-f]{64}$", key)

    def test_refuses_an_unsigned_apk(self) -> None:
        with self.assertRaises(SystemExit):
            self.manifest(certs="DOES NOT VERIFY\n")


@unittest.skipUnless(
    APK.exists() and os.environ.get("ANDROID_HOME"), "needs a built APK and ANDROID_HOME"
)
class ReleaseManifestTest(unittest.TestCase):
    def test_metadata_is_unchanged(self) -> None:
        out = run()
        self.assertEqual(out.returncode, 0, out.stderr)
        info = json.loads(out.stdout)
        for key in (
            "file",
            "sha256",
            "size",
            "applicationId",
            "versionCode",
            "versionName",
            "minSdk",
            "targetSdk",
            "signerSha256",
            "signatureSchemes",
        ):
            self.assertIn(key, info)

    def test_update_manifest(self) -> None:
        out = run(
            "--update-manifest",
            "https://releases.example.com/lonora-android.apk",
            "--notes-ar",
            "إصلاحات.",
            "--notes-en",
            "Fixes.",
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        manifest = json.loads(out.stdout)
        meta = json.loads(run().stdout)
        self.assertEqual(
            manifest,
            {
                "package": meta["applicationId"],
                "version_name": meta["versionName"],
                "version_code": meta["versionCode"],
                "url": "https://releases.example.com/lonora-android.apk",
                "sha256": meta["sha256"],
                "signer_sha256": meta["signerSha256"],
                "notes": {"ar": "إصلاحات.", "en": "Fixes."},
            },
        )

    def test_notes_are_optional(self) -> None:
        out = run("--update-manifest", "https://releases.example.com/l.apk")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("notes", json.loads(out.stdout))

    def test_refuses_links_the_app_would_ignore(self) -> None:
        for url in (
            "http://releases.example.com/l.apk",
            "https://user:pw@example.com/l.apk",
            "https://lonora.example.com/download/lonora.apk",
        ):
            out = run("--update-manifest", url)
            self.assertNotEqual(out.returncode, 0, url)
            self.assertEqual(out.stdout, "", url)


if __name__ == "__main__":
    unittest.main()
