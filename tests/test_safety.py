"""Regression tests for safe synchronization and temporary stashes."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from foolgit_pkg.core import GitEngine, GitResult, run_git
from foolgit_pkg.i18n import set_language


class SafetyTests(unittest.TestCase):
    def setUp(self):
        set_language("en")
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init")
        self.git("config", "user.name", "Tester")
        self.git("config", "user.email", "tester@example.com")
        (self.repo / "base.txt").write_text("base", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-m", "initial")
        self.engine = GitEngine(str(self.repo))

    def tearDown(self):
        self.temp.cleanup()

    def git(self, *args):
        result = run_git(list(args), cwd=str(self.repo))
        self.assertTrue(result.success, result.output)
        return result.stdout

    def test_existing_stash_is_not_popped_when_nothing_saved(self):
        (self.repo / "base.txt").write_text("old work", encoding="utf-8")
        self.git("stash", "push")
        original = self.git("rev-parse", "refs/stash")
        ok, _ = self.engine._run_with_auto_locker("test", "noop", lambda: (True, "ok"))
        self.assertTrue(ok)
        self.assertEqual(self.git("rev-parse", "refs/stash"), original)
        self.assertEqual((self.repo / "base.txt").read_text(), "base")

    def test_failed_switch_restores_staged_and_untracked_work(self):
        (self.repo / "base.txt").write_text("staged", encoding="utf-8")
        self.git("add", "base.txt")
        (self.repo / "new.txt").write_text("new", encoding="utf-8")
        ok, _ = self.engine.auto_locker_switch("missing-branch")
        self.assertFalse(ok)
        self.assertEqual(self.git("show", ":base.txt"), "staged")
        self.assertEqual((self.repo / "new.txt").read_text(), "new")
        self.assertFalse(run_git(["rev-parse", "--verify", "refs/stash"], cwd=str(self.repo)).success)

    def test_special_filenames_are_exact_and_excludable(self):
        name = "中文 文件.env"
        (self.repo / name).write_text("secret", encoding="utf-8")
        (self.repo / "keep.txt").write_text("keep", encoding="utf-8")
        self.assertIn(name, self.engine.get_info()["untracked"])
        ok, _ = self.engine.one_click_sync("safe", exclude_paths=[name])
        self.assertTrue(ok)
        self.assertNotIn(name, self.git("ls-tree", "--name-only", "HEAD"))
        self.assertIn(name, self.engine.get_info()["untracked"])

    def test_commit_failure_never_pushes(self):
        remote = self.root / "remote.git"
        self.assertTrue(run_git(["init", "--bare", str(remote)], cwd=str(self.root)).success)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-u", "origin", "HEAD")
        (self.repo / "base.txt").write_text("changed", encoding="utf-8")
        original = self.engine._git
        calls = []

        def intercept(args, **kwargs):
            calls.append(args[0])
            if args[0] == "commit":
                return GitResult(1, "", "hook rejected commit")
            return original(args, **kwargs)

        with patch.object(self.engine, "_git", side_effect=intercept):
            ok, _ = self.engine.one_click_sync("test")
        self.assertFalse(ok)
        self.assertNotIn("push", calls)

    def test_status_failure_blocks_sync(self):
        info = self.engine.get_info()
        info.update(status_ok=False, status_error="unavailable")
        with patch.object(self.engine, "get_info", return_value=info):
            ok, _ = self.engine.one_click_sync()
        self.assertFalse(ok)

    def test_excluding_all_changes_does_not_create_empty_commit(self):
        original = self.git("rev-parse", "HEAD")
        (self.repo / "base.txt").write_text("local work", encoding="utf-8")
        ok, _ = self.engine.one_click_sync("skip", exclude_paths=["base.txt"])
        self.assertTrue(ok)
        self.assertEqual(self.git("rev-parse", "HEAD"), original)
        self.assertEqual((self.repo / "base.txt").read_text(), "local work")

    def test_unreviewed_files_stop_sync(self):
        (self.repo / "new.txt").write_text("new", encoding="utf-8")
        original = self.git("rev-parse", "HEAD")
        ok, _ = self.engine.one_click_sync("skip", reviewed_paths=[])
        self.assertFalse(ok)
        self.assertEqual(self.git("rev-parse", "HEAD"), original)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")

    def test_changes_appearing_during_pull_stop_sync(self):
        self.git("remote", "add", "origin", str(self.root / "remote.git"))

        def pull():
            (self.repo / "unexpected.txt").write_text("new", encoding="utf-8")
            return True, "pulled"

        with patch.object(self.engine, "safe_pull", side_effect=pull):
            ok, _ = self.engine.one_click_sync("skip", reviewed_paths=[])
        self.assertFalse(ok)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")

    def test_nested_untracked_files_are_visible_to_risk_check(self):
        folder = self.repo / "new"
        folder.mkdir()
        (folder / ".env").write_text("secret", encoding="utf-8")
        self.assertIn("new/.env", self.engine.get_info()["untracked"])
        self.assertIn("new/.env", self.engine.check_sync_risks()["sensitive_files"])
