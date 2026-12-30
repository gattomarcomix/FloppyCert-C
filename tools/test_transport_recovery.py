"""Offline regression for existing public package, blob and patch readers."""
import base64
import difflib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import floppycert_package_v2 as package
from fc_blob_acquisition import acquire_verified_stream
from fc_blob_identity import git_blob_sha
from fc011_patch_contract import PATH, public_fixture


class TransportRecovery(unittest.TestCase):
    def test_patch_only_roundtrip(self):
        # Synthetic public fixture. Never alter the live test file.
        before = [
            '        reader, writer = guard.local_remote_adapters(repo, "token",\n',
            '                                                     checkout_verified=True)\n',
            '        with patch("fc_remote_cas.observe_remote_file") as observe, patch(\n',
            '                "fc_remote_cas.remote_file_transaction") as transact:\n',
            '            observe.assert_not_called()\n',
        ]
        after = before[2:4] + ['    ' + line for line in before[:2]] + before[4:]
        original = ''.join(before).encode()
        expected = ''.join(after).encode()
        patch = ''.join(difflib.unified_diff(before, after, 'a/'+PATH, 'b/'+PATH)).encode()
        manifest = dict(path=PATH, publication_authorized=False,
                        preimage=git_blob_sha(original), expected_postimage=git_blob_sha(expected),
                        patch_base64=base64.b64encode(patch).decode())
        public_fixture(manifest, original)
        with self.assertRaises(ValueError):
            public_fixture(manifest, expected)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / 'delta'
            src.mkdir()
            (src / 'change.patch').write_bytes(patch)
            key = os.urandom(32)
            pin = 'a' * 40
            meta = package.pack(src, root/'sealed', key, pin)
            self.assertEqual(meta['files'], 1)
            raw = (root/'sealed').read_bytes()
            encoded = base64.b64encode(raw).decode()
            parts = [encoded[i:i+37] for i in range(0, len(encoded), 37)]
            with acquire_verified_stream(parts, git_blob_sha(raw), len(raw)) as stream:
                (root/'received').write_bytes(stream.read())
            package.unpack(root/'received', root/'restored', key, pin, meta['ciphertext_sha256'])
            received = (root/'restored/change.patch').read_bytes()
            self.assertEqual(received, patch)
            candidate = root/'candidate'
            target = candidate/PATH
            target.parent.mkdir(parents=True)
            target.write_bytes(original)
            subprocess.run(['git','init','-q','--template='],cwd=candidate,check=True)
            for args in (['--check'], []):
                subprocess.run(['git','apply',*args,'-'],input=received,cwd=candidate,check=True)
            self.assertEqual(target.read_bytes(), expected)
        self.assertFalse(root.exists())

    def test_missing_reordered_or_duplicate_fragment(self):
        raw = bytes(range(250))
        text = base64.b64encode(raw).decode()
        a,b,c = text[:37],text[37:74],text[74:]
        for parts in ([a,c], [b,a,c], [a,b,b,c]):
            with self.assertRaises(ValueError):
                with acquire_verified_stream(parts,git_blob_sha(raw),len(raw)):
                    self.fail('accepted invalid stream')


if __name__ == '__main__':
    unittest.main(verbosity=2)
