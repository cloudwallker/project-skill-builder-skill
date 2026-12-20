import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "project-skill-builder" / "scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    from project_snapshot import compare_snapshots, snapshot_project
except ImportError:
    compare_snapshots = snapshot_project = None


class ProjectSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(snapshot_project, "snapshot_project 尚未实现")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "project"
        self.root.mkdir()

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value.encode("utf-8"))
        return path

    def test_duplicate_content_uses_snapshot_only_and_validates_hashes(self):
        from project_snapshot import copy_groups

        for name in ("other", "a", "sub/b", "c"):
            self.write(name, "unique" if name == "other" else "repeat")
        snapshot = snapshot_project(self.root, ["other", "sub/b", "a", "c"])
        (self.root / "c").unlink()
        self.assertEqual(copy_groups(snapshot), [["a", "c", "sub/b"]])
        source = self.write("snapshot.json", json.dumps(snapshot))
        cmd = [sys.executable, str(SCRIPTS / "project_snapshot.py"), "duplicates", "--input", str(source)]
        report = json.loads(subprocess.check_output(cmd))
        self.assertEqual(report, {"groups": [["a", "c", "sub/b"]], "extra_copies": 2})
        snapshot["files"]["a"] = "bad"
        with self.assertRaises(ValueError):
            copy_groups(snapshot)

    def test_duplicate_selection_reads_once_or_fails_before_writing(self):
        from unittest.mock import patch
        from project_snapshot import _sha256, main
        target = self.write("sub/a", "one")
        paths = ["sub/a", "sub\\a"]
        with patch("project_snapshot._sha256", wraps=_sha256) as digest:
            self.assertEqual(list(snapshot_project(self.root, paths)["files"]), ["sub/a"])
            digest.assert_called_once()
        out = self.write("result.json", "keep")
        self.assertEqual(main(["snapshot", "--root", str(self.root), "--files", *paths,
                               "--output", str(out), "--reject-duplicates"]), 1)
        self.assertEqual(out.read_text(), "keep")
        self.assertEqual(target.read_text(), "one")

    def test_drift_exit_status(self):
        from project_snapshot import main
        old = self.write("before.json", json.dumps({"schema_version": 1, "files": {}}))
        new = self.write("after.json", json.dumps({"schema_version": 1, "files": {"a": "0" * 64}}))
        args = ["compare", "--before", str(old), "--after"]
        self.assertEqual(main(args + [str(new)]), 0)
        self.assertEqual(main(args + [str(new), "--fail-on-change"]), 2)
        self.assertEqual(main(args + [str(old), "--fail-on-change"]), 0)

    def test_hashes_only_explicit_files_and_emits_relative_paths(self):
        self.write("README.md", "hello\n")
        self.write("src/main.py", "print('ok')\n")
        self.write("unrequested.txt", "leave alone")
        result = snapshot_project(self.root, ["README.md", "src/main.py"])
        self.assertEqual(set(result["files"]), {"README.md", "src/main.py"})
        self.assertEqual(result["files"]["README.md"], hashlib.sha256(b"hello\n").hexdigest())
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_compare_detects_added_changed_and_removed_files(self):
        self.write("README.md", "old")
        self.write("removed.py", "old")
        before = snapshot_project(self.root, ["README.md", "removed.py"])
        self.write("README.md", "new")
        self.write("added.py", "new")
        after = snapshot_project(self.root, ["README.md", "added.py"])
        self.assertEqual(compare_snapshots(before, after), {
            "added": ["added.py"], "changed": ["README.md"], "removed": ["removed.py"]
        })

    def test_snapshot_protects_inputs_and_manifest_from_overwrite(self):
        source = self.write("file.txt", "original")
        selection = self.write("selection.json", '["file.txt"]')
        for output in (source, selection):
            result = subprocess.run([sys.executable, str(SCRIPTS / "project_snapshot.py"),
                                     "snapshot", "--root", str(self.root), "--files-from", str(selection),
                                     "--output", str(output)], capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("must not replace", json.loads(result.stdout)["error"])
            self.assertEqual(source.read_bytes(), b"original")
            self.assertEqual(selection.read_bytes(), b'["file.txt"]')

    def test_detects_only_unambiguous_content_moves_on_request(self):
        old = {"schema_version": 1, "files": {"旧.txt": "a" * 64, "copy": "b" * 64,
                                             "same": "b" * 64, "edit": "c" * 64}}
        new = {"schema_version": 1, "files": {"新.txt": "a" * 64, "other": "b" * 64,
                                             "same": "b" * 64, "edit": "d" * 64}}
        self.assertNotIn("renamed", compare_snapshots(old, new))
        before = self.write("old.json", json.dumps(old))
        after = self.write("new.json", json.dumps(new))
        result = subprocess.run([sys.executable, str(SCRIPTS / "project_snapshot.py"), "compare",
                                 "--before", str(before), "--after", str(after), "--detect-renames"],
                                capture_output=True, check=True, text=True)
        self.assertEqual(json.loads(result.stdout), {"renamed": [{"from": "旧.txt", "to": "新.txt"}],
                                                     "added": ["other"], "removed": ["copy"], "changed": ["edit"]})

    def test_compare_accepts_bom_from_windows_writers(self):
        path = self.write("before.json", '\ufeff{"schema_version":1,"files":{}}')
        result = subprocess.run([sys.executable, str(SCRIPTS / "project_snapshot.py"), "compare",
                                 "--before", str(path), "--after", str(path)], capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout), {"added": [], "changed": [], "removed": []})

    def test_refuses_sensitive_paths_without_reading_them(self):
        for name in [".env", ".env.local", ".ssh/id_rsa", "credentials.json", "private.key", "secrets/token.txt",
                     ".codex/auth.json", ".npmrc", ".pypirc", ".git-credentials", ".docker/config.json"]:
            with self.subTest(name=name):
                self.write(name, "synthetic forbidden content")
                with self.assertRaises(ValueError):
                    snapshot_project(self.root, [name])

    def test_refuses_project_roots_nested_inside_personal_credential_directories(self):
        nested = self.root.parent / ".ssh" / "nested-project"
        nested.mkdir(parents=True)
        (nested / "README.md").write_bytes(b"synthetic")
        with self.assertRaises(ValueError):
            snapshot_project(nested, ["README.md"])

    def test_refuses_absolute_parent_and_directory_paths(self):
        outside = self.root.parent / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        for name in [str(outside), "../outside.txt", "src/../../outside.txt", "."]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                snapshot_project(self.root, [name])

    def test_refuses_file_and_ancestor_symlinks(self):
        outside = self.root.parent / "outside"
        outside.mkdir()
        (outside / "data.txt").write_text("outside", encoding="utf-8")
        try:
            (self.root / "linked").symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError) as error:
            self.skipTest("该环境不能创建符号链接: " + str(error))
        with self.assertRaises(ValueError):
            snapshot_project(self.root, ["linked/data.txt"])

    def test_manifest_cli_matches_explicit_selection_and_rejects_bad_shape(self):
        self.write("图 表.txt", "sample")
        manifest = self.root.parent / "files.json"
        output = self.root.parent / "hashes.json"
        args = [sys.executable, str(SCRIPTS / "project_snapshot.py"), "snapshot", "--root",
                str(self.root), "--files-from", str(manifest), "--output", str(output)]
        manifest.write_text(json.dumps(["图 表.txt"]), encoding="utf-8-sig")
        subprocess.run(args, capture_output=True, check=True)
        expected = snapshot_project(self.root, ["图 表.txt"])
        self.assertEqual(json.loads(output.read_text(encoding="utf-8")), expected)
        for invalid in [{}, [], ["../missing"], [42]]:
            manifest.write_text(json.dumps(invalid), encoding="utf-8")
            self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), expected)

    def test_missing_file_does_not_produce_a_fake_hash(self):
        with self.assertRaises(FileNotFoundError):
            snapshot_project(self.root, ["missing.txt"])

    def test_cli_writes_snapshot_and_compares_real_json_files(self):
        self.write("README.md", "old")
        script = SCRIPTS / "project_snapshot.py"
        before = self.root.parent / "before.json"
        after = self.root.parent / "after.json"
        for output, content in [(before, "old"), (after, "new")]:
            self.write("README.md", content)
            result = subprocess.run([sys.executable, str(script), "snapshot", "--root", str(self.root),
                                     "--files", "README.md", "--output", str(output)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(set(json.loads(output.read_text(encoding="utf-8"))["files"]), {"README.md"})
        result = subprocess.run([sys.executable, str(script), "compare", "--before", str(before),
                                 "--after", str(after)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"added": [], "changed": ["README.md"], "removed": []})
        help_result = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True)
        self.assertEqual(help_result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
