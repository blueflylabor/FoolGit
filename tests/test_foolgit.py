"""
FoolGit 自动化回归测试套件 (标准库 unittest，零第三方依赖)
覆盖 i18n 纯净性、ConfigManager、GitEngine 核心与安全护栏、CLI 入口。
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from foolgit_pkg.config import ConfigManager
from foolgit_pkg.core import GitEngine, parse_custom_git_args, run_git, scan_multi_repos, _SCAN_SKIP_DIRS
from foolgit_pkg.i18n import TRANSLATIONS, set_language, t
from foolgit_pkg.presets import ALL_PRESET_IDS, DEFAULT_ACTIVE_IDS, get_preset_info


class TestI18nAndPresets(unittest.TestCase):
    """测试双语词条完整性与预设清单"""

    def test_en_zh_key_parity(self):
        en_keys = set(TRANSLATIONS["en"].keys())
        zh_keys = set(TRANSLATIONS["zh"].keys())
        self.assertEqual(en_keys, zh_keys)
        self.assertGreaterEqual(len(en_keys), 350)

    def test_no_empty_translations(self):
        for lang in ("en", "zh"):
            for k, val in TRANSLATIONS[lang].items():
                self.assertTrue(isinstance(val, str) and val.strip(), f"Empty key {lang}.{k}")

    def test_preset_metadata_localized(self):
        self.assertEqual(len(DEFAULT_ACTIVE_IDS), 6)
        for pid in ALL_PRESET_IDS:
            for lang in ("en", "zh"):
                set_language(lang)
                meta = get_preset_info(pid)
                self.assertFalse(meta["name"].startswith("preset_"), f"Missing name for {pid}")


class TestConfigManager(unittest.TestCase):
    """测试持久化配置、预设开关、自定义命令与最近仓库"""

    def test_config_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            mgr = ConfigManager(cfg_path)
            self.assertEqual(mgr.get_language(), "en")
            self.assertEqual(mgr.get_active_preset_ids(), DEFAULT_ACTIVE_IDS)

            mgr.set_language("zh")
            self.assertEqual(mgr.get_language(), "zh")

            self.assertTrue(mgr.enable_preset("history"))
            self.assertIn("history", mgr.get_active_preset_ids())
            self.assertTrue(mgr.disable_preset("history"))
            self.assertNotIn("history", mgr.get_active_preset_ids())

            cid = mgr.add_custom_command("Status", 'git status -s', "Short status")
            self.assertEqual(len(mgr.get_custom_commands()), 1)
            self.assertTrue(mgr.remove_custom_command(cid))
            self.assertEqual(len(mgr.get_custom_commands()), 0)

            repo_dir = Path(tmp) / "myrepo"
            repo_dir.mkdir()
            mgr.add_recent_repo(str(repo_dir))
            self.assertEqual(mgr.get_recent_repos(), [str(repo_dir.resolve())])

            mgr.reset_to_defaults()
            self.assertEqual(mgr.get_language(), "en")
            self.assertEqual(mgr.get_active_preset_ids(), DEFAULT_ACTIVE_IDS)


class TestGitEngine(unittest.TestCase):
    """测试 GitEngine 核心操作、护栏、储物柜与时光机"""

    def setUp(self):
        set_language("en")
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name)
        self.repo = self.root / "work"
        self.repo.mkdir()
        run_git(["init"], cwd=str(self.repo))
        run_git(["config", "user.email", "tester@example.com"], cwd=str(self.repo))
        run_git(["config", "user.name", "Tester"], cwd=str(self.repo))
        (self.repo / "main.py").write_text("print('v1')\n", encoding="utf-8")
        run_git(["add", "-A"], cwd=str(self.repo))
        run_git(["commit", "-m", "initial"], cwd=str(self.repo))
        self.engine = GitEngine(str(self.repo))

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_parse_custom_git_args_quoted(self):
        args = parse_custom_git_args('git commit -m "hello world" --amend')
        self.assertEqual(args, ["commit", "-m", "hello world", "--amend"])

    def test_identity_check_and_set(self):
        ok, name, email = self.engine.check_git_identity()
        self.assertTrue(ok)
        self.assertEqual(name, "Tester")
        self.assertEqual(email, "tester@example.com")

        ok_set, _ = self.engine.set_git_identity("Alice", "alice@example.com")
        self.assertTrue(ok_set)
        ok2, name2, email2 = self.engine.check_git_identity()
        self.assertTrue(ok2)
        self.assertEqual((name2, email2), ("Alice", "alice@example.com"))

    def test_smart_msg_risks_and_gitignore(self):
        (self.repo / ".env").write_text("TOKEN=123\n", encoding="utf-8")
        (self.repo / "main.py").write_text("print('v2')\n", encoding="utf-8")
        msg = self.engine.generate_smart_commit_msg()
        self.assertIn("2 file(s)", msg)

        risks = self.engine.check_sync_risks()
        self.assertTrue(risks["has_risk"])
        self.assertIn(".env", risks["sensitive_files"])

        ok_ign, _ = self.engine.append_to_gitignore(".env")
        self.assertTrue(ok_ign)
        self.assertIn(".env", self.engine.get_gitignore_content())

    def test_locker_save_peek_apply_drop(self):
        (self.repo / "main.py").write_text("print('wip')\n", encoding="utf-8")
        ok, _ = self.engine.stash_save("wip feature")
        self.assertTrue(ok)
        stashes = self.engine.list_stashes()
        self.assertEqual(len(stashes), 1)
        diff_txt = self.engine.get_stash_diff(0, color=False)
        self.assertIn("wip", diff_txt)
        ok_app, _ = self.engine.stash_apply(0)
        self.assertTrue(ok_app)
        ok_drop, _ = self.engine.stash_drop(0)
        self.assertTrue(ok_drop)
        self.assertEqual(len(self.engine.list_stashes()), 0)

    def test_time_machine_compare_branch_and_revert(self):
        c1 = self.engine.get_recent_history(1)[0].split("|")[0]
        (self.repo / "main.py").write_text("print('v2')\n", encoding="utf-8")
        run_git(["commit", "-am", "second"], cwd=str(self.repo))
        c2 = self.engine.get_recent_history(1)[0].split("|")[0]

        (self.repo / "main.py").write_text("print('v3')\n", encoding="utf-8")
        cmp_diff = self.engine.diff_against_commit(c2, color=False)
        self.assertIn("+print('v3')", cmp_diff)
        run_git(["checkout", "--", "main.py"], cwd=str(self.repo))

        ok_rev, _ = self.engine.revert_commit(c2)
        self.assertTrue(ok_rev)
        self.assertEqual((self.repo / "main.py").read_text(encoding="utf-8"), "print('v1')\n")

        ok_br, _ = self.engine.create_branch_at_commit(c1, "tm-sandbox")
        self.assertTrue(ok_br)
        self.assertEqual(self.engine.get_info()["branch"], "tm-sandbox")

    def test_porcelain_rename_and_unmerged(self):
        # Test rename parsing (porcelain v2 '2 ' entry with tab)
        (self.repo / "renamed.py").write_text("print('v1')\n", encoding="utf-8")
        (self.repo / "main.py").unlink()
        run_git(["add", "-A"], cwd=str(self.repo))
        info = self.engine.get_info()
        self.assertEqual(info["branch"], self.engine.get_info()["branch"])
        self.assertGreaterEqual(info["total_changes"], 1)
        self.assertTrue(any("renamed.py" in f for f in info["staged"]), info)

        # Reset and verify conflict parsing (porcelain v2 'u ' entry)
        run_git(["reset", "--hard", "HEAD"], cwd=str(self.repo))
        curr = self.engine.get_info()["branch"]
        run_git(["checkout", "-b", "side"], cwd=str(self.repo))
        (self.repo / "main.py").write_text("side\n", encoding="utf-8")
        run_git(["commit", "-am", "side"], cwd=str(self.repo))
        run_git(["checkout", curr], cwd=str(self.repo))
        (self.repo / "main.py").write_text("ours\n", encoding="utf-8")
        run_git(["commit", "-am", "ours"], cwd=str(self.repo))
        run_git(["merge", "side"], cwd=str(self.repo))

        conflict_info = self.engine.get_info()
        self.assertIn("main.py", conflict_info["conflicts"])
        self.assertGreaterEqual(conflict_info["total_changes"], 1)
        ok_res, _ = self.engine.resolve_conflict("main.py", "ours")
        self.assertTrue(ok_res)

    def test_remote_web_and_pr_url_and_auto_locker_pull(self):
        bare = self.root / "remote.git"
        run_git(["init", "--bare", str(bare)], cwd=str(self.root))
        main_branch = self.engine.get_info()["branch"]
        run_git(["remote", "add", "origin", str(bare)], cwd=str(self.repo))
        run_git(["push", "-u", "origin", main_branch], cwd=str(self.repo))

        # Clone second copy and push upstream update to test auto_locker_pull
        other = self.root / "other"
        run_git(["clone", str(bare), str(other)], cwd=str(self.root))
        run_git(["config", "user.email", "o@e.com"], cwd=str(other))
        run_git(["config", "user.name", "Other"], cwd=str(other))
        (other / "main.py").write_text("print('remote')\n", encoding="utf-8")
        run_git(["commit", "-am", "remote change"], cwd=str(other))
        run_git(["push", "origin", main_branch], cwd=str(other))

        # Dirty untracked or modified non-conflicting change triggers auto_locker_pull cleanly
        (self.repo / "notes.txt").write_text("local note\n", encoding="utf-8")
        ok_al, _logs = self.engine.auto_locker_pull()
        self.assertTrue(ok_al)
        self.assertTrue((self.repo / "notes.txt").exists())

        # URL conversions
        self.engine.set_remote_origin("git@github.com:org/Repo.git")
        self.assertEqual(self.engine.get_remote_web_url(), "https://github.com/org/Repo")
        self.engine.create_and_switch_branch("feat-ui")
        self.assertEqual(
            self.engine.get_pr_compare_url(),
            "https://github.com/org/Repo/compare/feat-ui?expand=1",
        )


class TestCliEntry(unittest.TestCase):
    """测试 CLI 一键子命令与帮助"""

    def test_cli_help_and_version(self):
        repo_root = Path(__file__).resolve().parent.parent
        res = subprocess.run(
            [sys.executable, "-m", "foolgit_pkg.cli_entry", "-v"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0)
        self.assertIn("FoolGit version", res.stdout)

        res_s = subprocess.run(
            [sys.executable, "-m", "foolgit_pkg.cli_entry", "s"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_s.returncode, 0)


class TestSprintC(unittest.TestCase):
    """Sprint C 新功能回归测试"""

    def setUp(self):
        set_language("en")
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name)
        self.repo = self.root / "work"
        self.repo.mkdir()
        run_git(["init"], cwd=str(self.repo))
        run_git(["config", "user.email", "t@e.com"], cwd=str(self.repo))
        run_git(["config", "user.name", "T"], cwd=str(self.repo))
        (self.repo / "main.py").write_text("v1\n", encoding="utf-8")
        run_git(["add", "-A"], cwd=str(self.repo))
        run_git(["commit", "-m", "init"], cwd=str(self.repo))
        self.engine = GitEngine(str(self.repo))

    def tearDown(self):
        self.tmp_dir.cleanup()

    # ── Task 1: scan_multi_repos 剪枝 ───────────────────────────────
    def test_scan_skip_dirs_defined(self):
        """_SCAN_SKIP_DIRS 必须包含 node_modules 和 .venv"""
        from foolgit_pkg.core import _SCAN_SKIP_DIRS
        self.assertIn("node_modules", _SCAN_SKIP_DIRS)
        self.assertIn(".venv", _SCAN_SKIP_DIRS)
        self.assertIn("__pycache__", _SCAN_SKIP_DIRS)

    def test_scan_skips_noise_directories(self):
        """scan_multi_repos 不应进入 node_modules 子仓库"""
        # 创建噪音目录内的 git 仓库（真实扫描应跳过）
        noise = self.root / "node_modules" / "some-pkg"
        noise.mkdir(parents=True)
        run_git(["init"], cwd=str(noise))
        repos = scan_multi_repos(str(self.root), max_depth=4)
        paths = [r["path"] for r in repos]
        self.assertFalse(any("node_modules" in p for p in paths),
                         f"node_modules repo found in results: {paths}")

    def test_scan_finds_real_repo(self):
        """scan_multi_repos 能正常找到真实仓库"""
        repos = scan_multi_repos(str(self.root), max_depth=3)
        paths = [r["path"] for r in repos]
        self.assertTrue(any(str(self.repo) in p or p == str(self.repo) for p in paths),
                        f"Real repo not found in {paths}")

    # ── Task 2: exclude_paths ──────────────────────────────────────
    def test_one_click_sync_exclude_paths(self):
        """sync 时 exclude_paths 对应文件不被提交，仍留在工作区"""
        (self.repo / "keep.py").write_text("temp\n", encoding="utf-8")
        (self.repo / "commit.py").write_text("real\n", encoding="utf-8")
        ok, logs = self.engine.one_click_sync("test exclude", exclude_paths=["keep.py"])
        self.assertTrue(ok, logs)
        # keep.py 仍在工作区（未暂存状态）
        self.assertTrue((self.repo / "keep.py").exists())
        status = run_git(["status", "--porcelain"], cwd=str(self.repo))
        self.assertIn("keep.py", status.stdout)

    # ── Task 3: diagnose_remote_error ──────────────────────────────
    def test_diagnose_ssh_error(self):
        msg = self.engine.diagnose_remote_error("Permission denied (publickey)")
        self.assertIsNotNone(msg)
        self.assertIn("SSH", msg)

    def test_diagnose_https_error(self):
        msg = self.engine.diagnose_remote_error("Authentication failed for 'https://github.com'")
        self.assertIsNotNone(msg)
        self.assertIn("Token", msg.replace("token", "Token"))

    def test_diagnose_network_error(self):
        msg = self.engine.diagnose_remote_error("Could not resolve host: github.com")
        self.assertIsNotNone(msg)
        self.assertTrue(
            any(w in msg.lower() for w in ("network", "internet", "connection", "host")),
            f"Expected network-related hint, got: {msg}"
        )

    def test_diagnose_no_error(self):
        msg = self.engine.diagnose_remote_error("")
        self.assertIsNone(msg)

    # ── Task 4: list_recovery_points / recover_from_reflog ─────────
    def test_list_recovery_points(self):
        """首次提交后 reflog 应至少有一条记录"""
        (self.repo / "main.py").write_text("v2\n", encoding="utf-8")
        run_git(["commit", "-am", "second"], cwd=str(self.repo))
        points = self.engine.list_recovery_points(5)
        self.assertGreaterEqual(len(points), 1)
        self.assertIn("hash", points[0])
        self.assertIn("action", points[0])

    def test_recover_from_reflog(self):
        """recover_from_reflog 能基于 reflog hash 创建新分支"""
        points = self.engine.list_recovery_points(3)
        self.assertTrue(points)
        ok, msg = self.engine.recover_from_reflog(points[0]["hash"], "recovered-branch")
        self.assertTrue(ok, msg)
        branches = [b["name"] for b in self.engine.list_branches()]
        self.assertIn("recovered-branch", branches)

    # ── i18n 新词条对等性 ───────────────────────────────────────────
    def test_sprint_c_i18n_parity(self):
        """Sprint C 新增的所有 i18n key 在 EN/ZH 两节均存在"""
        new_keys = [
            "diag_ssh_key", "diag_https_token", "diag_network",
            "sync_excluded_files", "sync_exclude_prompt",
            "reflog_title", "reflog_opt_recover", "reflog_prompt",
            "reflog_branch_prompt", "reflog_recover_ok",
            "recover_bad_args", "reflog_empty",
            "gui_dark_confirm_yes", "gui_dark_confirm_no",
            "gui_dark_info_ok", "gui_reflog_btn",
            "gui_reflog_hint", "gui_reflog_recover_btn",
        ]
        for key in new_keys:
            self.assertIn(key, TRANSLATIONS["en"], f"Missing EN key: {key}")
            self.assertIn(key, TRANSLATIONS["zh"], f"Missing ZH key: {key}")

    def test_one_click_sync_exclude_paths_unborn_head(self):
        """首次提交（无 HEAD）时 exclude_paths 也能正常排除文件"""
        fresh_dir = self.root / "fresh_unborn"
        fresh_dir.mkdir(parents=True, exist_ok=True)
        run_git(["init"], cwd=str(fresh_dir))
        run_git(["config", "user.name", "FoolGit Test"], cwd=str(fresh_dir))
        run_git(["config", "user.email", "test@foolgit.local"], cwd=str(fresh_dir))
        (fresh_dir / "main.py").write_text("print('hi')\n", encoding="utf-8")
        (fresh_dir / "scratch.txt").write_text("temp\n", encoding="utf-8")
        fresh_engine = GitEngine(str(fresh_dir))
        ok, logs = fresh_engine.one_click_sync(custom_msg="init", exclude_paths=["scratch.txt"])
        self.assertTrue(ok, "\n".join(logs))
        info = fresh_engine.get_info()
        self.assertIn("scratch.txt", info["untracked"])

    def test_diagnose_terminal_prompts_disabled(self):
        """diagnose_remote_error 能识别 GIT_TERMINAL_PROMPT=0 的禁用提示"""
        diag = self.engine.diagnose_remote_error("fatal: terminal prompts disabled")
        self.assertIsNotNone(diag)
        self.assertEqual(diag, t("diag_https_token"))

    def test_apply_gitignore_template_idempotent(self):
        """apply_gitignore_template 能幂等追加模板规则且不重复写入"""
        ok1, msg1 = self.engine.apply_gitignore_template("python")
        self.assertTrue(ok1, msg1)
        content1 = self.engine.get_gitignore_content()
        self.assertIn("__pycache__/", content1)
        self.assertIn(".venv/", content1)

        # 第二次调用应提示已存在且不重复追加
        ok2, msg2 = self.engine.apply_gitignore_template("python")
        self.assertTrue(ok2)
        self.assertEqual(msg2, t("gitignore_tpl_already", name="python"))
        self.assertEqual(self.engine.get_gitignore_content(), content1)

        # 未知模板应返回 False
        ok_bad, _ = self.engine.apply_gitignore_template("nonexistent")
        self.assertFalse(ok_bad)

    def test_format_risk_lines_and_sprint_d_i18n(self):
        """format_risk_lines 统一格式化风险提示，Sprint D i18n key 对等"""
        lines = GitEngine.format_risk_lines({
            "detached_head": True,
            "sensitive_files": [".env"],
            "large_files": [("model.bin", 25.4)],
            "has_risk": True,
        })
        self.assertEqual(len(lines), 3)
        self.assertIn(".env", lines[1])
        self.assertIn("model.bin (25.4MB)", lines[2])

        for key in (
            "gitignore_tpl_title", "gitignore_tpl_added",
            "gitignore_tpl_already", "gitignore_tpl_unknown",
            "gitignore_cli_tpl_prompt",
            "doctor_id_ok", "doctor_id_missing", "doctor_branch_ok",
            "doctor_gitignore_ok", "doctor_gitignore_missing",
            "doctor_risks_ok", "sync_cli_risk_abort",
            "doctor_btn", "clone_missing_url", "clone_ok", "clone_fail",
            "dash_files_label", "dash_commits_label", "dash_more_files",
            "branch_opt_borrow", "gui_branch_borrow_btn", "borrow_pick_branch",
            "borrow_no_commits", "borrow_pick_commit", "borrow_commit_ok",
            "borrow_commit_conflict", "borrow_commit_fail",
            "history_prompt_search", "history_search_empty",
            "history_search_placeholder", "diff_binary_file",
        ):
            self.assertIn(key, TRANSLATIONS["en"])
            self.assertIn(key, TRANSLATIONS["zh"])

    def test_run_doctor_and_cli_doctor_offline(self):
        """run_doctor 与 foolgit doctor --offline 能准确报告仓库健康状态"""
        checks = self.engine.run_doctor(check_remote=False)
        statuses = [c["status"] for c in checks]
        self.assertNotIn("fail", statuses)
        # 无 .gitignore 时应有 warn
        self.assertIn("warn", statuses)

        # 添加 .gitignore 后 warn 消失
        self.engine.apply_gitignore_template("macos")
        checks_after = self.engine.run_doctor(check_remote=False)
        self.assertTrue(all(c["status"] == "ok" for c in checks_after))

        # CLI one-shot doctor --offline
        import os
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent)}
        res = subprocess.run(
            [sys.executable, "-m", "foolgit_pkg.cli_entry", "doctor", "--offline"],
            cwd=str(self.repo),
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_cli_sync_risk_guard_blocks_sensitive_file(self):
        """foolgit sync 遇到 .env 等敏感文件时默认拦截，传 --force 可放行"""
        import os
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent)}
        (self.repo / ".env").write_text("SECRET=123\n", encoding="utf-8")
        res_blocked = subprocess.run(
            [sys.executable, "-m", "foolgit_pkg.cli_entry", "sync", "test"],
            cwd=str(self.repo),
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(res_blocked.returncode, 0)
        self.assertIn(".env", res_blocked.stdout)

        res_forced = subprocess.run(
            [sys.executable, "-m", "foolgit_pkg.cli_entry", "sync", "--force", "force", "msg"],
            cwd=str(self.repo),
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_forced.returncode, 0, res_forced.stdout + res_forced.stderr)

    def test_clone_repo_local_and_missing_url(self):
        """clone_repo 能本地安全克隆仓库，空 URL 返回清晰提示"""
        from foolgit_pkg.core import clone_repo
        ok_empty, msg_empty = clone_repo("  ")
        self.assertFalse(ok_empty)
        self.assertEqual(msg_empty, t("clone_missing_url"))

        bare_dst = self.root / "cloned_work"
        ok_clone, msg_clone = clone_repo(str(self.repo), str(bare_dst), cwd=str(self.root))
        self.assertTrue(ok_clone, msg_clone)
        self.assertTrue((bare_dst / ".git").exists())

    def test_list_other_branch_commits_and_cherry_pick(self):
        """能列出其他分支独有提交并安全借用（cherry-pick）到当前分支"""
        orig_branch = self.engine.get_info()["branch"]
        ok_b, _ = self.engine.create_and_switch_branch("feat-cherry")
        self.assertTrue(ok_b)
        (self.repo / "cherry.txt").write_text("picked\n", encoding="utf-8")
        ok_s, _ = self.engine.one_click_sync("add cherry file")
        self.assertTrue(ok_s)

        self.engine.switch_branch(orig_branch)
        commits = self.engine.list_other_branch_commits("feat-cherry", 5)
        self.assertEqual(len(commits), 1)
        self.assertEqual(commits[0]["msg"], "add cherry file")

        ok_cp, msg_cp = self.engine.cherry_pick_commit(commits[0]["hash"])
        self.assertTrue(ok_cp, msg_cp)
        self.assertTrue((self.repo / "cherry.txt").exists())

    def test_search_history_and_untracked_diff_preview(self):
        """search_history 支持按关键词/哈希筛选，get_diff 支持未跟踪文本与二进制文件保护"""
        (self.repo / "alpha.py").write_text("x = 1\n", encoding="utf-8")
        self.engine.one_click_sync("feat: add alpha module")
        (self.repo / "beta.py").write_text("y = 2\n", encoding="utf-8")
        self.engine.one_click_sync("fix: resolve beta bug")

        hits = self.engine.search_history("ALPHA", 10)
        self.assertEqual(len(hits), 1)
        self.assertIn("alpha module", hits[0])

        none_hits = self.engine.search_history("no_such_keyword_xyz", 10)
        self.assertEqual(none_hits, [])

        # 未跟踪文本文件 diff 预览
        (self.repo / "new_note.txt").write_text("hello\nworld\n", encoding="utf-8")
        diff_txt = self.engine.get_diff(file_path="new_note.txt", color=False)
        self.assertIn("+++ b/new_note.txt", diff_txt)
        self.assertIn("+hello", diff_txt)

        # 未跟踪二进制文件保护
        (self.repo / "blob.bin").write_bytes(b"\x00\x01\x02\x03")
        diff_bin = self.engine.get_diff(file_path="blob.bin", color=False)
        self.assertEqual(diff_bin, t("diff_binary_file"))

    def test_merge_preview_and_merge_branch_and_conflict(self):
        """get_merge_preview 与 merge_branch 支持正常合并、同分支拦截与冲突提示"""
        orig_branch = self.engine.get_info()["branch"]
        same_prev = self.engine.get_merge_preview(orig_branch)
        self.assertFalse(same_prev["ok"])

        self.engine.create_and_switch_branch("feat-merge")
        (self.repo / "feat.txt").write_text("feature work\n", encoding="utf-8")
        self.engine.one_click_sync("feat: add feat.txt")

        self.engine.switch_branch(orig_branch)
        prev = self.engine.get_merge_preview("feat-merge")
        self.assertTrue(prev["ok"])
        self.assertEqual(prev["count"], 1)

        ok_m, msg_m = self.engine.merge_branch("feat-merge")
        self.assertTrue(ok_m, msg_m)
        self.assertTrue((self.repo / "feat.txt").exists())

        # 制造合并冲突并验证提示
        self.engine.create_and_switch_branch("feat-conflict")
        (self.repo / "main.py").write_text("from feat-conflict\n", encoding="utf-8")
        self.engine.one_click_sync("change main.py on branch")
        self.engine.switch_branch(orig_branch)
        (self.repo / "main.py").write_text("from main\n", encoding="utf-8")
        self.engine.one_click_sync("change main.py on main")

        ok_c, msg_c = self.engine.merge_branch("feat-conflict")
        self.assertFalse(ok_c)
        self.assertTrue(self.engine.get_conflict_files())
        self.assertIn("feat-conflict", msg_c)
        self.engine.abort_merge()

    def test_parse_history_query_and_file_history_and_sprint_i_i18n(self):
        """parse_history_query 支持 @文件 语法，search_history 按文件精确过滤，Sprint I 词条对等"""
        self.assertEqual(GitEngine.parse_history_query("@core.py fix"), ("fix", "core.py"))
        self.assertEqual(GitEngine.parse_history_query("hello"), ("hello", None))

        (self.repo / "only_a.py").write_text("a1\n", encoding="utf-8")
        self.engine.one_click_sync("touch a")
        (self.repo / "only_b.py").write_text("b1\n", encoding="utf-8")
        self.engine.one_click_sync("touch b")

        hits_a = self.engine.search_history("", 20, file_path="only_a.py")
        self.assertEqual(len(hits_a), 1)
        self.assertIn("touch a", hits_a[0])

        for key in (
            "branch_opt_merge", "gui_branch_merge_btn", "merge_pick_branch",
            "merge_same_branch", "merge_nothing", "merge_preview_header",
            "merge_confirm", "merge_ok", "merge_conflict_hint", "merge_fail",
            "quick_file_title", "quick_file_pick_prompt",
            "quick_file_opt_diff", "quick_file_opt_discard", "quick_file_opt_ignore",
            "switch_auto_locker_step", "switch_blocked_local",
            "switch_auto_locker_prompt", "switch_auto_locker_cli_prompt",
            "gui_changes_strip_hint",
        ):
            self.assertIn(key, TRANSLATIONS["en"], f"Missing EN key: {key}")
            self.assertIn(key, TRANSLATIONS["zh"], f"Missing ZH key: {key}")

    def test_semantic_smart_commit_msg_and_auto_locker_switch(self):
        """v1.1 语义化智能摘要与 Auto-Locker 切分支救援"""
        # 1. 纯文档改动 -> docs:
        (self.repo / "README.md").write_text("# Doc\n", encoding="utf-8")
        self.assertTrue(self.engine.generate_smart_commit_msg().startswith("docs: "))
        self.engine.one_click_sync("docs")

        # 2. 纯测试改动 -> test:
        (self.repo / "tests").mkdir(exist_ok=True)
        (self.repo / "tests" / "test_demo.py").write_text("assert True\n", encoding="utf-8")
        self.assertTrue(self.engine.generate_smart_commit_msg().startswith("test: "))
        self.engine.one_click_sync("test")

        # 3. 纯新源码文件 -> feat:
        (self.repo / "helper.py").write_text("def hi(): pass\n", encoding="utf-8")
        self.assertTrue(self.engine.generate_smart_commit_msg().startswith("feat: "))
        self.engine.one_click_sync("feat")

        # 4. Auto-Locker 切分支（本地修改与目标分支冲突阻拦时自动锁存切回并恢复）
        orig = self.engine.get_info()["branch"]
        self.engine.create_and_switch_branch("other-branch")
        (self.repo / "main.py").write_text("from other\n", encoding="utf-8")
        self.engine.one_click_sync("other branch edit")
        self.engine.switch_branch(orig)

        # 修改一个不冲突的新内容在 main.py，尝试切换到 other-branch 应被 git 拦截
        (self.repo / "main.py").write_text("local wip\n", encoding="utf-8")
        ok_sw, err_sw = self.engine.switch_branch("other-branch")
        self.assertFalse(ok_sw)
        self.assertTrue(self.engine.is_checkout_blocked_by_local_changes(err_sw))

        # 使用另一条无冲突分支验证 auto_locker_switch 完整闭环
        self.engine.undo_action("discard_all")
        self.engine.create_and_switch_branch("clean-target")
        self.engine.switch_branch(orig)
        (self.repo / "main.py").write_text("wip kept across switch\n", encoding="utf-8")
        ok_auto, logs = self.engine.auto_locker_switch("clean-target")
        self.assertTrue(ok_auto, "\n".join(logs))
        self.assertEqual(self.engine.get_info()["branch"], "clean-target")
        self.assertIn("wip kept across switch", (self.repo / "main.py").read_text(encoding="utf-8"))

    def test_exclude_aware_smart_msg_and_risk_check_and_unborn_discard(self):
        """排除文件不污染智能摘要与风险检查；无 HEAD 仓库也能安全擦除改动"""
        (self.repo / ".env").write_text("SECRET=1\n", encoding="utf-8")
        (self.repo / "GUIDE.md").write_text("# Guide\n", encoding="utf-8")

        # 排除 .env 后，风险体检应为安全且智能摘要为 docs:
        risks_excl = self.engine.check_sync_risks(exclude_paths=[".env"])
        self.assertFalse(risks_excl["has_risk"])
        msg_excl = self.engine.generate_smart_commit_msg(exclude_paths=[".env"])
        self.assertTrue(msg_excl.startswith("docs: "), msg_excl)
        self.assertIn("1 file(s)", msg_excl)

        # 无 HEAD 全新仓库调用 undo_action("discard_all") 不报错且清空未提交文件
        unborn = self.root / "unborn_discard"
        unborn.mkdir()
        run_git(["init"], cwd=str(unborn))
        (unborn / "tmp.txt").write_text("hello\n", encoding="utf-8")
        run_git(["add", "-A"], cwd=str(unborn))
        u_eng = GitEngine(str(unborn))
        ok_d, msg_d = u_eng.undo_action("discard_all")
        self.assertTrue(ok_d, msg_d)
        self.assertTrue(u_eng.get_info()["is_clean"])

    def test_logo_assets_present(self):
        """包内 assets 与根目录 pics 中的 dark/light Logo 均存在且可被定位"""
        root = Path(__file__).resolve().parent.parent
        for variant in ("dark", "light"):
            self.assertTrue((root / "pics" / f"{variant}.png").is_file())
            self.assertTrue((root / "foolgit_pkg" / "assets" / f"{variant}.png").is_file())
        self.assertIn("gui_toggle_all_files", TRANSLATIONS["en"])
        self.assertIn("gui_toggle_all_files", TRANSLATIONS["zh"])
        self.assertIn("gui_welcome_title", TRANSLATIONS["en"])
        self.assertIn("gui_welcome_title", TRANSLATIONS["zh"])
        self.assertIn("gui_welcome_pick_msg", TRANSLATIONS["en"])
        self.assertIn("gui_welcome_pick_msg", TRANSLATIONS["zh"])
        for k in (
            "gui_clone_menu_action", "gui_clone_dest_prompt",
            "gui_log_title", "gui_log_clear", "gui_log_hide", "gui_log_show",
            "cli_quick_tips", "settings_opt_doctor",
        ):
            self.assertIn(k, TRANSLATIONS["en"])
            self.assertIn(k, TRANSLATIONS["zh"])

    def test_cli_display_width_cjk_and_ansi(self):
        """display_width 与 pad_to_width 正确处理 ANSI 转义序列与中文宽字符对齐"""
        from foolgit_pkg.cli import display_width, pad_to_width
        colored = "\033[32m中文AB\033[0m"
        self.assertEqual(display_width(colored), 6)
        padded = pad_to_width(colored, 10)
        self.assertEqual(display_width(padded), 10)

    def test_multi_account_context_isolation_and_remote_prompt_tracking(self):
        """多账号责任链解析、SSH IdentitiesOnly 隔离、防呆校验与未绑定远端首次提示标记"""
        from foolgit_pkg.profiles import ContextResolver, UserContext

        cfg_path = self.root / "ma_cfg" / "config.json"
        cfg = ConfigManager(config_path=cfg_path)
        resolver = ContextResolver(cfg)

        work_ctx = UserContext(
            profile_id="work",
            display_name="Work",
            git_name="Alice Work",
            git_email="alice@company.com",
            ssh_key_path="~/.ssh/id_ed25519_work",
        )
        resolver.store.save_profile(work_ctx)

        # 验证 IdentitiesOnly=yes 与显式身份环境变量构造
        env = work_ctx.build_git_env()
        self.assertEqual(env["GIT_AUTHOR_EMAIL"], "alice@company.com")
        self.assertIn("IdentitiesOnly=yes", env["GIT_SSH_COMMAND"])
        self.assertIn("id_ed25519_work", env["GIT_SSH_COMMAND"])

        # 验证责任链优先级：Glob 规则 < 局部绑定 < 显式参数
        cfg.add_profile_rule(str(self.root / "*"), "work")
        r_rule = resolver.resolve(str(self.repo))
        self.assertEqual(r_rule.profile_id, "work")
        self.assertEqual(r_rule.source, "rule")

        personal_ctx = UserContext(
            profile_id="personal", display_name="Personal",
            git_name="Alice Personal", git_email="alice@me.com",
        )
        resolver.store.save_profile(personal_ctx)
        self.assertTrue(resolver.bind_repo_profile(str(self.repo), "personal"))
        r_local = resolver.resolve(str(self.repo))
        self.assertEqual(r_local.profile_id, "personal")
        self.assertEqual(r_local.source, "local")

        r_explicit = resolver.resolve(str(self.repo), explicit_profile="work")
        self.assertEqual(r_explicit.profile_id, "work")
        self.assertEqual(r_explicit.source, "explicit")

        # 注入 UserContext 执行提交，验证提交作者即为 Alice Work
        eng = GitEngine(str(self.repo), user_context=work_ctx)
        (self.repo / "work.txt").write_text("work\n", encoding="utf-8")
        ok_sync, logs = eng.one_click_sync("work commit")
        self.assertTrue(ok_sync, "\n".join(logs))
        last_log = eng.get_recent_history(1)[0]
        self.assertIn("Alice Work", last_log)

        # 防呆校验：本地 .git/config 邮箱与激活 UserContext 不一致时触发 mismatch
        eng.set_git_identity("Alice Local", "local@other.com")
        mismatch = eng.check_profile_mismatch()
        self.assertIsNotNone(mismatch)
        self.assertEqual(mismatch["local_email"], "local@other.com")

        # 未绑定远端首次询问标记
        self.assertFalse(cfg.is_remote_prompted(str(self.repo)))
        cfg.mark_remote_prompted(str(self.repo))
        self.assertTrue(cfg.is_remote_prompted(str(self.repo)))

        # i18n 对等性检查
        for k in (
            "account_menu_opt", "account_title", "account_active_line",
            "account_opt_new", "account_opt_bind_repo", "account_opt_add_rule",
            "account_prompt", "account_switched", "account_created",
            "account_not_found", "account_bound_repo", "account_rule_prompt",
            "account_rule_added", "account_new_id_prompt", "account_ssh_prompt",
            "account_mismatch_warn", "gui_account_add", "gui_account_bind_repo",
            "gui_account_add_rule", "remote_first_time_title",
            "remote_first_time_prompt", "remote_first_time_skipped",
            "remote_first_time_gui_msg",
        ):
            self.assertIn(k, TRANSLATIONS["en"], f"Missing EN key: {k}")
            self.assertIn(k, TRANSLATIONS["zh"], f"Missing ZH key: {k}")

    def test_exception_protection_and_repo_privacy_sanitized(self):
        """run_git 对不存在目录提供异常保护；仓库内 .foolgit 不含私人路径或邮箱"""
        res_bad = run_git(["status"], cwd=str(self.root / "does_not_exist_xyz"))
        self.assertFalse(res_bad.success)
        self.assertEqual(res_bad.code, -1)

        repo_root = Path(__file__).resolve().parent.parent
        fg_cfg = repo_root / ".foolgit" / "config.json"
        if fg_cfg.is_file():
            txt = fg_cfg.read_text(encoding="utf-8")
            self.assertNotIn("yancey", txt.lower())
            self.assertNotIn("blueflylabor", txt.lower())
        self.assertFalse((repo_root / ".foolgit" / "profiles").exists())

    def test_resolve_startup_repo_fallback_from_root(self):
        """resolve_startup_repo 在访达以 / 启动时自动回退到最近有效仓库"""
        from foolgit_pkg.core import resolve_startup_repo
        resolved = resolve_startup_repo("/", ["/nonexistent/path", str(self.repo)])
        self.assertIsNotNone(resolved)
        self.assertEqual(Path(resolved).resolve(), self.repo.resolve())
        self.assertIsNone(resolve_startup_repo("/", ["/nonexistent/path"]))


try:
    import PyQt6  # noqa: F401
    HAS_PYQT6 = True
except ImportError:
    HAS_PYQT6 = False


@unittest.skipUnless(HAS_PYQT6, "PyQt6 not installed in current Python")
class TestGuiOffscreen(unittest.TestCase):
    """PyQt6 无头模式 (offscreen) 主窗体与交互逻辑自动化测试"""

    def test_main_window_lifecycle_language_and_changed_files_strip(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from foolgit_pkg.gui import FoolGitMainWindow
        from foolgit_pkg.gui.theme import create_app_icon

        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)
        self.assertFalse(create_app_icon().isNull())

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "gui_repo"
            repo.mkdir()
            run_git(["init"], cwd=str(repo))
            run_git(["config", "user.name", "GUI Test"], cwd=str(repo))
            run_git(["config", "user.email", "gui@test.local"], cwd=str(repo))
            (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
            run_git(["add", "-A"], cwd=str(repo))
            run_git(["commit", "-m", "init"], cwd=str(repo))

            cfg_main = ConfigManager(config_path=Path(tmp) / "main_cfg.json")
            win = FoolGitMainWindow(str(repo), config_mgr=cfg_main)
            # 干净工作区时改动勾选条隐藏
            self.assertEqual(win.changed_files_list.count(), 0)
            self.assertTrue(win.changed_files_list.isHidden())

            # 产生两个改动文件后刷新，勾选条可见且支持一键全选/取消
            (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
            (repo / "b.txt").write_text("new\n", encoding="utf-8")
            win.refresh_status()
            self.assertEqual(win.changed_files_list.count(), 2)
            self.assertFalse(win.changed_files_list.isHidden())
            self.assertEqual(win._get_unchecked_paths(), [])
            self.assertIn("x = 2", win.txt_inline_diff.toPlainText())
            win.changed_files_list.setCurrentRow(1)
            self.assertIn("new", win.txt_inline_diff.toPlainText())
            win.refresh_status()
            self.assertEqual(win.changed_files_list.currentRow(), 1)

            win._toggle_all_changed_files()
            self.assertEqual(len(win._get_unchecked_paths()), 2)
            self.assertIn("0", win.lbl_selection_summary.text())
            win._toggle_all_changed_files()
            self.assertEqual(win._get_unchecked_paths(), [])
            self.assertIn("2", win.lbl_selection_summary.text())

            win.apply_language("zh")
            self.assertIn("一键", win.btn_sync.text())
            self.assertTrue(win.progress_bar.isHidden())
            self.assertTrue(win.txt_console.isHidden())
            win._toggle_console_visibility()
            self.assertFalse(win.txt_console.isHidden())
            win._toggle_console_visibility()
            self.assertTrue(win.txt_console.isHidden())
            win.apply_language("en")
            win.close()

            # 模拟 macOS 访达以 cwd=/ 启动，自动打开最近仓库
            cfg_path = Path(tmp) / "cfg.json"
            cfg = ConfigManager(config_path=cfg_path)
            cfg.add_recent_repo(str(repo))
            win_finder = FoolGitMainWindow("/", config_mgr=cfg)
            self.assertEqual(Path(win_finder.engine.repo_path).resolve(), repo.resolve())
            win_finder.close()


if __name__ == "__main__":
    unittest.main()
