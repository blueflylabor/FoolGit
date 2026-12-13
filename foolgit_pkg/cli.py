"""
FoolGit 终端交互 UI (CLI)
纯净多语言支持：英文模式 100% 英文，中文模式 100% 中文，杜绝中英文混杂。
"""

import re
import sys
import threading
import time
import unicodedata
import webbrowser
from pathlib import Path
from typing import List, Dict, Any, Optional

from .core import GitEngine, clone_repo, is_git_repo, scan_multi_repos, run_git, parse_custom_git_args
from .config import ConfigManager
from .presets import get_preset_info, ALL_PRESET_IDS
from .profiles import ContextResolver, UserContext
from .i18n import t, get_language

_ANSI_RE = re.compile(r"\033\[[0-9;]*m")


def display_width(text: str) -> int:
    """计算终端真实显示列宽（自动忽略 ANSI 转义序列，宽字符/CJK/Emoji 计 2 列）"""
    plain = _ANSI_RE.sub("", text)
    width = 0
    for ch in plain:
        if unicodedata.combining(ch):
            continue
        eaw = unicodedata.east_asian_width(ch)
        if eaw in ("W", "F") or ord(ch) >= 0x1F300 or (0x2600 <= ord(ch) <= 0x27BF):
            width += 2
        else:
            width += 1
    return width


def pad_to_width(text: str, target_width: int) -> str:
    """按终端视觉列宽右侧补齐空格（完美兼容中文与 ANSI 彩色代码）"""
    cur = display_width(text)
    if cur >= target_width:
        return text
    return text + (" " * (target_width - cur))


def draw_box(lines: List[str], color: str = "\033[36m", min_inner: int = 62) -> None:
    """绘制左右边框严格对齐的圆角/双线终端卡片"""
    inner = max(min_inner, *(display_width(ln) + 2 for ln in lines))
    print(c("┏" + "━" * inner + "┓", color))
    for ln in lines:
        print(c("┃", color) + pad_to_width(ln, inner) + c("┃", color))
    print(c("┗" + "━" * inner + "┛", color))


def run_with_spinner(label: str, fn):
    """在交互式终端中显示平滑动画加载器执行耗时任务（非 TTY 自动退化为单行提示）"""
    if not sys.stdout.isatty():
        print(label)
        return fn()
    done = threading.Event()
    frames = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

    def _spin():
        i = 0
        while not done.is_set():
            ch = frames[i % len(frames)]
            sys.stdout.write(f"\r{CYAN}{ch}{RESET} {label}")
            sys.stdout.flush()
            i += 1
            done.wait(0.08)
        sys.stdout.write("\r" + " " * (display_width(label) + 6) + "\r")
        sys.stdout.flush()

    th = threading.Thread(target=_spin, daemon=True)
    th.start()
    try:
        return fn()
    finally:
        done.set()
        th.join(timeout=0.5)

# 终端 ANSI 颜色常量
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"

RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
MAGENTA = "\033[35m"
CYAN = "\033[36m"
GRAY = "\033[90m"


def c(text: str, color: str) -> str:
    """包装带颜色的文本"""
    return f"{color}{text}{RESET}"


def prompt_press_enter():
    """等待用户敲回车继续"""
    try:
        input(f"\n{c(t('press_enter_to_continue'), DIM)}")
    except (KeyboardInterrupt, EOFError):
        pass


class FoolGitCLI:
    """FoolGit 交互式控制台"""

    def __init__(self, target_dir: str = ".", explicit_profile: Optional[str] = None):
        self.target_dir = target_dir
        self.config_mgr = ConfigManager()
        self.resolver = ContextResolver(self.config_mgr)
        self.explicit_profile = explicit_profile

    def run(self):
        """主入口调度"""
        try:
            if not is_git_repo(self.target_dir):
                self._handle_non_git_dir()
            else:
                self._run_single_repo_menu()
        except (KeyboardInterrupt, EOFError):
            print(f"\n{c(t('goodbye'), YELLOW)}")
            sys.exit(0)

    # ─────────────────────────────────────────────────────────
    # 单仓库主界面
    # ─────────────────────────────────────────────────────────

    def _render_header(self, info: Dict[str, Any], engine: Optional[GitEngine] = None):
        """渲染顶部直观健康卡片（含变动文件与最近快照速览）"""
        print()
        repo_name = info["name"]
        branch = info["branch"]
        oid_suffix = f" · {info['commit_oid']}" if info.get("commit_oid") else ""
        clean_status = c(t("clean_status"), GREEN) if info["is_clean"] else c(t("dirty_status", count=info["total_changes"]), YELLOW)

        sync_status = ""
        if info["has_upstream"]:
            if info["ahead"] > 0 and info["behind"] > 0:
                sync_status = c(t("sync_diverged", ahead=info["ahead"], behind=info["behind"]), MAGENTA)
            elif info["ahead"] > 0:
                sync_status = c(t("sync_ahead", count=info["ahead"]), CYAN)
            elif info["behind"] > 0:
                sync_status = c(t("sync_behind", count=info["behind"]), BLUE)
            else:
                sync_status = c(t("sync_up_to_date"), GREEN)
        else:
            sync_status = c(t("no_upstream"), GRAY)

        title_text = t("app_title")
        ctx = getattr(engine, "user_context", None) if engine is not None else None
        acct_str = f"   👤 {c(ctx.profile_id, MAGENTA)}" if ctx else ""
        header_line = f"  📁 {t('repo_label')}: {c(repo_name, BOLD)}   🌿 {t('branch_label')}: {c(branch + oid_suffix, GREEN)}{acct_str}"
        status_line = f"  ⚡ {t('status_label')}: {clean_status}{sync_status}"
        draw_box([f"  {BOLD}{title_text}{RESET}", header_line, status_line], color=CYAN, min_inner=64)
        conflicts = info.get("conflicts") or []
        if conflicts:
            print(f" {c('🚑 ' + t('conflict_banner_cli', count=len(conflicts)), BOLD + RED)}")

        # Lazygit-grade at-a-glance changed files & latest 3 commits
        if not info["is_clean"]:
            preview_files = (
                [("!", f, RED) for f in info.get("conflicts", [])]
                + [("+", f, GREEN) for f in info.get("staged", [])]
                + [("M", f, YELLOW) for f in info.get("modified", [])]
                + [("?", f, CYAN) for f in info.get("untracked", [])]
            )
            if preview_files:
                print(f" {c(t('dash_files_label'), BOLD)}")
                for tag, fpath, col in preview_files[:5]:
                    print(f"   {c(f'[{tag}]', col)} {fpath}")
                if len(preview_files) > 5:
                    print(f"   {c(t('dash_more_files', count=len(preview_files) - 5), GRAY)}")

        if engine is not None:
            recent = engine.get_recent_history(3)
            if recent:
                print(f" {c(t('dash_commits_label'), BOLD)}")
                for item in recent:
                    parts = item.split("|")
                    if len(parts) >= 4:
                        print(f"   {c('●', CYAN)} {c(parts[0], YELLOW)} {parts[3]} {c('(' + parts[2] + ')', GRAY)}")
        print()

    def _run_single_repo_menu(self):
        """单仓库循环主菜单"""
        ctx = self.resolver.resolve(self.target_dir, self.explicit_profile)
        engine = GitEngine(self.target_dir, user_context=ctx)
        self.config_mgr.add_recent_repo(engine.repo_path)

        # 首次检测到仓库未绑定远端时友好询问一次
        init_info = engine.get_info()
        if not init_info["remote_url"] and not self.config_mgr.is_remote_prompted(engine.repo_path):
            print()
            print(c(f"🌐 {t('remote_first_time_title')}", BOLD + YELLOW))
            url_in = input(f"{BOLD}{t('remote_first_time_prompt')}{RESET}").strip()
            if url_in:
                ok_r, msg_r = engine.set_remote_origin(url_in)
                print(c(msg_r, GREEN if ok_r else RED))
            else:
                self.config_mgr.mark_remote_prompted(engine.repo_path)
                print(c(t("remote_first_time_skipped"), DIM))

        while True:
            ctx = self.resolver.resolve(engine.repo_path, self.explicit_profile)
            engine.set_user_context(ctx)
            info = engine.get_info()

            self._render_header(info, engine)
            print(f" {c('💡 ' + t('sync_preview_label') + ':', BOLD)} {c(engine.get_sync_preview(), CYAN)}\n")

            active_ids = self.config_mgr.get_active_preset_ids()
            custom_cmds = self.config_mgr.get_custom_commands()

            menu_items = []
            for pid in active_ids:
                if pid in ALL_PRESET_IDS:
                    meta = get_preset_info(pid)
                    menu_items.append({
                        "type": "preset",
                        "id": pid,
                        "name": meta["name"],
                        "tag": meta.get("tag", ""),
                        "desc": meta["short_desc"],
                    })

            for c_cmd in custom_cmds:
                menu_items.append({
                    "type": "custom",
                    "id": c_cmd["id"],
                    "name": c_cmd["name"],
                    "tag": t("custom_tag"),
                    "desc": c_cmd["desc"],
                    "raw_cmd": c_cmd["cmd"],
                })

            for idx, item in enumerate(menu_items, start=1):
                tag_str = f" {c('[' + item['tag'] + ']', MAGENTA)}" if item.get("tag") else ""
                highlight = c(f"[{idx}]", BOLD + GREEN if idx == 1 else BOLD + CYAN)
                print(f" {highlight} {BOLD}{item['name']}{RESET}{tag_str}")
                print(f"     {c(item['desc'], GRAY)}")

            print(f"\n {c('----------------------------------------------------', GRAY)}")
            if info.get("conflicts"):
                print(f" {c('[!]', BOLD + RED)} {BOLD}{t('conflict_banner_cli', count=len(info['conflicts']))}{RESET}")
            print(f" {c('[r]', BOLD + CYAN)} {BOLD}{t('recent_repos_opt').replace('[r] ', '')}{RESET}")
            print(f" {c('[a]', BOLD + MAGENTA)} {BOLD}{t('account_menu_opt')}{RESET}")
            print(f" {c('[+]', BOLD + YELLOW)} {BOLD}{t('settings_title')}{RESET}")
            print(f" {c('[q]', BOLD + RED)} {BOLD}{t('menu_quit')}{RESET}")
            print(f" {c(t('cli_quick_tips'), DIM)}")
            print()

            choice = input(f"{BOLD}{t('prompt_choice')}{RESET}").strip()

            if choice.lower() in ["q", "quit", "exit"]:
                print(c(t("goodbye"), GREEN))
                break

            if choice == "":
                choice = "1"

            if choice == "!":
                self._run_conflict_rescue(engine)
                prompt_press_enter()
                continue

            if choice.lower() == "r":
                switched = self._menu_recent_repos()
                if switched:
                    ctx = self.resolver.resolve(self.target_dir, self.explicit_profile)
                    engine = GitEngine(self.target_dir, user_context=ctx)
                    self.config_mgr.add_recent_repo(engine.repo_path)
                continue

            if choice.lower() == "a":
                self._action_accounts(engine)
                continue

            if choice == "+":
                self._menu_manage_features(engine)
                continue

            if choice.lower() == "f":
                self._action_quick_file(engine)
                continue

            quick_aliases = {"p": "pull", "d": "diff", "h": "history", "u": "undo", "b": "branch"}
            if choice.lower() in quick_aliases:
                self._dispatch_action(engine, {"type": "preset", "id": quick_aliases[choice.lower()]})
                continue

            if choice.isdigit():
                num = int(choice)
                if 1 <= num <= len(menu_items):
                    selected = menu_items[num - 1]
                    try:
                        self._dispatch_action(engine, selected)
                    except Exception as exc:
                        print(c(f"❌ {exc}", RED))
                        prompt_press_enter()
                else:
                    print(c(t("out_of_range", choice=choice), RED))
                    prompt_press_enter()
            else:
                print(c(t("invalid_choice"), RED))
                prompt_press_enter()

    def _dispatch_action(self, engine: GitEngine, item: Dict[str, Any]):
        """执行具体选项对应的操作"""
        itype = item["type"]
        item_id = item["id"]

        print()
        if itype == "custom":
            raw_cmd = item["raw_cmd"]
            print(c(t("custom_running", cmd=raw_cmd), BOLD + CYAN))
            args = parse_custom_git_args(raw_cmd)
            res = run_git(args, cwd=engine.repo_path)
            if res.stdout:
                print(res.stdout)
            if res.stderr:
                print(c(res.stderr, YELLOW if res.success else RED))
            if res.success:
                print(c(t("custom_ok"), GREEN))
            else:
                print(c(t("custom_failed"), RED))
            prompt_press_enter()
            return

        if item_id == "sync":
            self._action_sync(engine)
        elif item_id == "pull":
            self._action_pull(engine)
        elif item_id == "status":
            self._action_status(engine)
        elif item_id == "undo":
            self._action_undo(engine)
        elif item_id == "branch":
            self._action_branch(engine)
        elif item_id == "stash":
            self._action_stash(engine)
        elif item_id == "history":
            self._action_history(engine)
        elif item_id == "diff":
            self._action_diff(engine)
        elif item_id == "clean":
            self._action_clean(engine)
        elif item_id == "tag":
            self._action_tag(engine)
        elif item_id == "remote":
            self._action_remote(engine)
        elif item_id == "multi_sync":
            self._action_multi_sync()
        elif item_id == "gitignore":
            self._action_gitignore(engine)
        else:
            print(c(t("feature_not_found", id=item_id), RED))
            prompt_press_enter()

    # ─────────────────────────────────────────────────────────
    # 核心动作
    # ─────────────────────────────────────────────────────────

    def _ensure_git_identity(self, engine: GitEngine):
        """首次提交前引导配置 Git 作者身份，避免报 Author identity unknown"""
        has_id, _, _ = engine.check_git_identity()
        if has_id:
            return
        print()
        print(c(f"🪪 {t('identity_missing_title')}", BOLD + YELLOW))
        print(f"  {t('identity_missing_desc')}")
        name = input(f"{BOLD}{t('identity_name_prompt')}{RESET}").strip()
        email = input(f"{BOLD}{t('identity_email_prompt')}{RESET}").strip()
        if name and email:
            ok, msg = engine.set_git_identity(name, email)
            print(c(msg, GREEN if ok else RED))
        else:
            print(c(t("identity_skipped"), YELLOW))

    def _action_sync(self, engine: GitEngine):
        """一键保存并同步"""
        print(c("══════════════════════════════════════════", CYAN))
        print(c(f"  🚀 {t('sync_banner')}", BOLD + GREEN))
        print(c("══════════════════════════════════════════", CYAN))
        print(f"💡 {t('sync_tip')}")
        print(f"▸  {c(t('sync_preview_label') + ': ' + engine.get_sync_preview(), CYAN)}")

        self._ensure_git_identity(engine)

        mismatch = engine.check_profile_mismatch()
        if mismatch:
            print()
            print(c(f"⚠️  {t('account_mismatch_warn', local_email=mismatch['local_email'], profile_id=mismatch['profile_id'], profile_email=mismatch['profile_email'])}", YELLOW))
            ans_m = input(f"{BOLD}{t('risk_continue_prompt')}{RESET}").strip().lower()
            if ans_m != "y":
                print(c(t("cancelled"), YELLOW))
                prompt_press_enter()
                return

        risks = engine.check_sync_risks()
        if risks["has_risk"]:
            print()
            print(c(f"⚠️  {t('risk_warning_title')}", BOLD + YELLOW))
            for line in GitEngine.format_risk_lines(risks):
                color = RED if risks["detached_head"] and line.endswith(t("risk_detached_head")) else YELLOW
                print(f"  {c(line, color)}")

            if risks["sensitive_files"] and not risks["detached_head"]:
                ans = input(f"\n{BOLD}{t('risk_ignore_continue_prompt')}{RESET}").strip().lower()
                if ans == "i":
                    for sf in risks["sensitive_files"]:
                        _, ign_msg = engine.append_to_gitignore(sf)
                        print(f"  {c(ign_msg, GREEN)}")
                elif ans != "y":
                    print(c(t("cancelled"), YELLOW))
                    prompt_press_enter()
                    return
            else:
                ans = input(f"\n{BOLD}{t('risk_continue_prompt')}{RESET}").strip().lower()
                if ans != "y":
                    print(c(t("cancelled"), YELLOW))
                    prompt_press_enter()
                    return

        smart_default = engine.generate_smart_commit_msg()
        print(f"✨ {c(t('commit_smart_hint', msg=smart_default), DIM)}")
        print(f"🏷️  {c(t('commit_prefix_hint'), DIM)}")
        custom_msg = input(f"{BOLD}{t('commit_prompt')}{RESET}").strip()

        prefix_map = {"1": "feat:", "2": "fix:", "3": "docs:", "4": "chore:"}
        if custom_msg in prefix_map:
            chosen_prefix = prefix_map[custom_msg]
            rest = input(f"{BOLD}{t('commit_prefix_note_prompt', prefix=chosen_prefix)}{RESET}").strip()
            body = smart_default.split(": ", 1)[1] if ": " in smart_default else smart_default
            custom_msg = f"{chosen_prefix} {rest}" if rest else f"{chosen_prefix} {body}"

        # Sprint C Task 2: 可选排除文件（克制！直接回车默认全量同步）
        info_now = engine.get_info()
        exclude_paths: List[str] = []
        if len(info_now.get("modified", []) + info_now.get("staged", []) + info_now.get("untracked", [])) >= 2:
            excl_input = input(f"{BOLD}{t('sync_exclude_prompt')}{RESET}").strip()
            if excl_input:
                exclude_paths = [p.strip() for p in excl_input.split(",") if p.strip()]

        print()
        success, logs = run_with_spinner(
            t("syncing"),
            lambda: engine.one_click_sync(
                custom_msg if custom_msg else None,
                exclude_paths=exclude_paths if exclude_paths else None,
            ),
        )

        print()
        for log in logs:
            if log.startswith("❌"):
                print(c(log, RED))
            elif log.startswith("⚠️"):
                print(c(log, YELLOW))
            elif log.startswith("✅") or log.startswith("🎉") or log.startswith("✨"):
                print(c(log, GREEN))
            else:
                print(c(log, CYAN))

        if success:
            pr_url = engine.get_pr_compare_url()
            if pr_url:
                print(f"\n{c(t('pr_available_hint', url=pr_url), CYAN)}")
                if input(f"{BOLD}{t('pr_open_prompt')}{RESET}").strip().lower() == "y":
                    webbrowser.open(pr_url)

        prompt_press_enter()

    def _run_conflict_rescue(self, engine: GitEngine):
        """通用零术语冲突急救交互（保留本地 / 使用远程 / 中止合并）"""
        while True:
            conflicts = engine.get_conflict_files()
            if not conflicts:
                break
            print()
            print(c(f"🚑 {t('conflict_title')}", BOLD + RED))
            print(t("conflict_files_status"))
            for idx, cf in enumerate(conflicts, start=1):
                print(f"  [{idx}] {c('!', RED)} {cf}")
            print()
            print(f" {t('conflict_opt_ours')}")
            print(f" {t('conflict_opt_theirs')}")
            print(f" {t('conflict_opt_abort')}")
            print(f" {t('conflict_opt_back')}")
            ans = input(f"{BOLD}{t('conflict_prompt')}{RESET}").strip().lower()
            if ans in ("b", ""):
                break
            elif ans == "a":
                ab_ok, ab_msg = engine.abort_merge()
                print(c(ab_msg, GREEN if ab_ok else RED))
                break
            elif ans in ("m", "r"):
                sel = input(f"{BOLD}{t('conflict_select_file_prompt')}{RESET}").strip()
                if sel.isdigit() and 1 <= int(sel) <= len(conflicts):
                    target_cf = conflicts[int(sel) - 1]
                    strat = "ours" if ans == "m" else "theirs"
                    r_ok, r_msg = engine.resolve_conflict(target_cf, strat)
                    print(c(r_msg, GREEN if r_ok else RED))
                else:
                    print(c(t("invalid_choice"), RED))

    def _action_pull(self, engine: GitEngine):
        """拉取最新代码"""
        print(c(f"⬇️  {t('pulling')}", BOLD + CYAN))
        ok, msg = engine.safe_pull()
        print()
        if ok:
            print(c(msg, GREEN))
        else:
            print(c(msg, RED if "❌" in msg else YELLOW))
            if engine.is_pull_blocked_by_local_changes(msg):
                print()
                print(c(f"🔒 {t('pull_blocked_local')}", YELLOW))
                lock_ans = input(f"{BOLD}{t('pull_auto_locker_prompt')}{RESET}").strip().lower()
                if lock_ans == "l":
                    _, al_logs = engine.auto_locker_pull()
                    for al in al_logs:
                        print(f"  {al}")
            self._run_conflict_rescue(engine)
        prompt_press_enter()

    def _action_status(self, engine: GitEngine):
        """查看改动详情"""
        info = engine.get_info()
        print(c(f"🔍 {t('status_title')}", BOLD + CYAN))
        print(t("work_dir", path=c(info['path'], DIM)))
        print()

        if info["is_clean"]:
            print(c(f"✨ {t('clean_workspace')}", GREEN))
        else:
            if info.get("conflicts"):
                print(c(f"● {t('conflict_files_status')}", RED))
                for f in info["conflicts"]:
                    print(f"  {c('!', RED)} {f}")
            if info["staged"]:
                print(c(f"● {t('staged_files')}", GREEN))
                for f in info["staged"]:
                    print(f"  {c('+', GREEN)} {f}")
            if info["modified"]:
                print(c(f"● {t('modified_files')}", YELLOW))
                for f in info["modified"]:
                    print(f"  {c('M', YELLOW)} {f}")
            if info["untracked"]:
                print(c(f"● {t('untracked_files')}", CYAN))
                for f in info["untracked"]:
                    print(f"  {c('?', CYAN)} {f}")

        stat = engine.get_diff_stat()
        if stat:
            print(f"\n{c('● ' + t('diff_stat_title'), BOLD)}")
            print(stat)

        prompt_press_enter()

    def _action_quick_file(self, engine: GitEngine):
        """单文件极速操作（看差异 / 丢弃修改 / 加入 .gitignore）"""
        files = engine.get_discardable_files()
        if not files:
            print(c(f"✨ {t('clean_workspace')}", GREEN))
            prompt_press_enter()
            return
        print(c(f"📄 {t('quick_file_title')}", BOLD + CYAN))
        for idx, f in enumerate(files, start=1):
            col = YELLOW if f["status"] == "M" else (GREEN if f["status"] == "A" else CYAN)
            print(f"  [{idx}] {c('[' + f['status'] + ']', col)} {f['path']}")
        sel = input(f"\n{BOLD}{t('quick_file_pick_prompt')}{RESET}").strip()
        if not sel.isdigit() or not (1 <= int(sel) <= len(files)):
            return
        target = files[int(sel) - 1]["path"]
        print(f"\n  {c('[1]', CYAN)} {t('quick_file_opt_diff')}  {c('[2]', RED)} {t('quick_file_opt_discard')}  {c('[3]', YELLOW)} {t('quick_file_opt_ignore')}")
        act = input(f"{BOLD}{t('prompt_choice')}{RESET}").strip()
        if act == "1":
            diff = engine.get_diff(file_path=target, color=True) or engine.get_diff(staged=True, file_path=target, color=True)
            print(diff if diff else c(t("no_diff"), GREEN))
        elif act == "2":
            if input(c(t("discard_file_confirm", target=target), RED)).strip().lower() == "y":
                ok, msg = engine.undo_action("discard_file", target=target)
                print(c(msg, GREEN if ok else RED))
        elif act == "3":
            ok, msg = engine.append_to_gitignore(target)
            print(c(msg, GREEN if ok else RED))
        prompt_press_enter()

    def _action_undo(self, engine: GitEngine):
        """后悔药子菜单（含 Sprint C Reflog 紧急找回）"""
        print(c(f"💊 {t('undo_title')}", BOLD + MAGENTA))
        print(f" [1] {t('undo_opt_all')}")
        print(f" [2] {t('undo_opt_commit')}")
        print(f" [3] {t('undo_opt_file')}")
        print(f" [4] {t('undo_opt_amend')}")
        print(f" [5] 🆘 {t('reflog_title')}")
        print(f" {t('back_to_main')}")
        print()

        sub = input(f"{BOLD}{t('undo_prompt')}{RESET}").strip()
        if sub == "1":
            confirm = input(c(t("discard_all_confirm"), RED)).strip().lower()
            if confirm == "y":
                ok, msg = engine.undo_action("discard_all")
                print(c(msg, GREEN if ok else RED))
            else:
                print(c(t("cancelled"), YELLOW))
        elif sub == "2":
            ok, msg = engine.undo_action("uncommit")
            print(c(msg, GREEN if ok else RED))
        elif sub == "3":
            discardable = engine.get_discardable_files()
            if not discardable:
                print(c(t("discard_file_no_changes"), YELLOW))
            else:
                print(f"\n{c('● ' + t('undo_opt_file'), BOLD)}")
                for idx, f in enumerate(discardable, start=1):
                    color = YELLOW if f["status"] == "M" else (GREEN if f["status"] == "A" else CYAN)
                    print(f"  [{idx}] {c('[' + f['status'] + ']', color)} {f['path']}")
                sel = input(f"\n{BOLD}{t('discard_file_select_prompt')}{RESET}").strip()
                if sel.isdigit() and 1 <= int(sel) <= len(discardable):
                    target_f = discardable[int(sel) - 1]["path"]
                    confirm = input(c(t("discard_file_confirm", target=target_f), RED)).strip().lower()
                    if confirm == "y":
                        ok, msg = engine.undo_action("discard_file", target=target_f)
                        print(c(msg, GREEN if ok else RED))
                    else:
                        print(c(t("cancelled"), YELLOW))
        elif sub == "4":
            print(c(f"✏️  {t('amend_title')}", BOLD + CYAN))
            new_msg = input(t("amend_prompt")).strip()
            if new_msg:
                ok, msg = engine.amend_commit_message(new_msg)
                print(c(msg, GREEN if ok else RED))
            else:
                print(c(t("cancelled"), YELLOW))
        elif sub == "5":
            self._action_reflog_rescue(engine)
            return
        prompt_press_enter()

    def _action_reflog_rescue(self, engine: GitEngine):
        """Sprint C Task 4: Reflog 紧急找回保险箱"""
        points = engine.list_recovery_points(8)
        print()
        print(c(f"🆘 {t('reflog_title')}", BOLD + RED))
        if not points:
            print(c(t("reflog_empty"), YELLOW))
            prompt_press_enter()
            return
        for idx, p in enumerate(points, start=1):
            print(f"  [{idx}] {c(p['hash'], YELLOW)} {c(p['ref'], CYAN)} {BOLD}{p['action']}{RESET} {c(p['when'], DIM)}")
        print()
        print(f" {t('reflog_opt_recover')}")
        print(f" {t('back_to_main')}")
        sel = input(f"{BOLD}{t('reflog_prompt')}{RESET}").strip()
        if sel.lower() in ("b", ""):
            return
        if sel.isdigit() and 1 <= int(sel) <= len(points):
            chosen = points[int(sel) - 1]
            bname = input(f"{BOLD}{t('reflog_branch_prompt')}{RESET}").strip()
            if bname:
                ok, msg = engine.recover_from_reflog(chosen["hash"], bname)
                print(c(msg, GREEN if ok else RED))
            else:
                print(c(t("cancelled"), YELLOW))
        else:
            print(c(t("invalid_choice"), RED))
        prompt_press_enter()

    def _action_branch(self, engine: GitEngine):
        """分支管理"""
        branches = engine.list_branches()
        print(c(f"🌿 {t('branch_title')}", BOLD + CYAN))
        print(t("local_branches"))
        for idx, b in enumerate(branches, start=1):
            curr_mark = c(f" {t('current_branch_mark')}", GREEN) if b["is_current"] else ""
            print(f"  [{idx}] {b['name']}{curr_mark}")

        print("\n" + t("branch_opt_switch"))
        print(t("branch_opt_new"))
        print(t("branch_opt_merge"))
        print(t("branch_opt_borrow"))
        print(t("branch_opt_delete"))
        print(f"  {t('back_to_main')}")
        print()

        sub = input(f"{BOLD}{t('branch_prompt')}{RESET}").strip()
        if sub.lower() in ["b", ""]:
            return
        if sub.lower() == "n":
            new_b = input(t("new_branch_prompt")).strip()
            if new_b:
                ok, msg = engine.create_and_switch_branch(new_b)
                print(c(msg, GREEN if ok else RED))
        elif sub.lower() == "m":
            others = [b for b in branches if not b["is_current"]]
            if not others:
                print(c(t("branch_none_found"), YELLOW))
            else:
                print(c(t("merge_pick_branch"), BOLD))
                for idx, b in enumerate(others, start=1):
                    print(f"  [{idx}] {b['name']}")
                m_pick = input(f"{BOLD}{t('branch_prompt')}{RESET}").strip()
                if m_pick.isdigit() and 1 <= int(m_pick) <= len(others):
                    src_b = others[int(m_pick) - 1]["name"]
                    prev = engine.get_merge_preview(src_b)
                    if not prev["ok"]:
                        print(c(prev["error"], RED))
                    elif prev["count"] == 0:
                        print(c(t("merge_nothing", source=src_b), GREEN))
                    else:
                        print(c(t("merge_preview_header", source=src_b, target=prev["target"], count=prev["count"]), CYAN))
                        for line in prev["commits"][:5]:
                            print(f"  ● {line}")
                        conf = input(f"{BOLD}{t('merge_confirm', source=src_b)}{RESET}").strip().lower()
                        if conf == "y":
                            ok, msg = engine.merge_branch(src_b)
                            print(c(msg, GREEN if ok else RED))
        elif sub.lower() == "c":
            others = [b for b in branches if not b["is_current"]]
            if not others:
                print(c(t("branch_none_found"), YELLOW))
            else:
                print(c(t("borrow_pick_branch"), BOLD))
                for idx, b in enumerate(others, start=1):
                    print(f"  [{idx}] {b['name']}")
                b_pick = input(f"{BOLD}{t('branch_prompt')}{RESET}").strip()
                if b_pick.isdigit() and 1 <= int(b_pick) <= len(others):
                    src_b = others[int(b_pick) - 1]["name"]
                    commits = engine.list_other_branch_commits(src_b, 10)
                    if not commits:
                        print(c(t("borrow_no_commits", branch=src_b), YELLOW))
                    else:
                        for idx, cm in enumerate(commits, start=1):
                            print(f"  [{idx}] {c(cm['hash'], YELLOW)} {cm['msg']} {c('(' + cm['when'] + ' · ' + cm['author'] + ')', GRAY)}")
                        c_pick = input(f"{BOLD}{t('borrow_pick_commit')}{RESET}").strip()
                        if c_pick.isdigit() and 1 <= int(c_pick) <= len(commits):
                            ok, msg = engine.cherry_pick_commit(commits[int(c_pick) - 1]["hash"])
                            print(c(msg, GREEN if ok else RED))
        elif sub.lower() == "d":
            del_b = input(t("branch_delete_prompt")).strip()
            if del_b:
                force_yn = input(t("branch_delete_confirm", branch=del_b)).strip().lower()
                ok, msg = engine.delete_branch(del_b, force=(force_yn == "y"))
                print(c(msg, GREEN if ok else RED))
        elif sub.isdigit():
            idx = int(sub)
            if 1 <= idx <= len(branches):
                target_b = branches[idx - 1]["name"]
                ok, msg = engine.switch_branch(target_b)
                print(c(msg, GREEN if ok else RED))
                if not ok and engine.is_checkout_blocked_by_local_changes(msg):
                    print(c(t("switch_blocked_local"), YELLOW))
                    if input(f"{BOLD}{t('switch_auto_locker_cli_prompt')}{RESET}").strip().lower() == "y":
                        ok_sw, logs = engine.auto_locker_switch(target_b)
                        for ln in logs:
                            print(ln)
                        print(c(t("switch_success", branch=target_b) if ok_sw else t("custom_failed"), GREEN if ok_sw else RED))
            else:
                print(c(t("out_of_range", choice=sub), RED))
        prompt_press_enter()

    def _action_stash(self, engine: GitEngine):
        """暂存管理"""
        while True:
            print(c(f"📦 {t('stash_title')}", BOLD + CYAN))
            print(f" [1] {t('stash_opt_save')}")
            print(f" [2] {t('stash_opt_pop')}")
            print(f" [3] {t('stash_opt_list')}")
            print(f" {t('back_to_main')}")
            print()

            sub = input(f"{BOLD}{t('stash_prompt')}{RESET}").strip()
            if sub.lower() in ["b", ""]:
                break
            elif sub == "1":
                note = input(t("stash_note_prompt")).strip()
                ok, msg = engine.stash_save(note)
                print(c(msg, GREEN if ok else RED))
                prompt_press_enter()
            elif sub == "2":
                ok, msg = engine.stash_pop()
                print(c(msg, GREEN if ok else RED))
                prompt_press_enter()
            elif sub == "3":
                self._action_stash_list(engine)
            else:
                print(c(t("invalid_choice"), RED))

    def _action_stash_list(self, engine: GitEngine):
        """查看 stash 列表并可应用/删除"""
        while True:
            stashes = engine.list_stashes()
            print()
            print(c(f"📋 {t('stash_list_title')}", BOLD + CYAN))
            if not stashes:
                print(c(t("stash_list_empty"), YELLOW))
                prompt_press_enter()
                return
            for idx, s in enumerate(stashes, start=1):
                print(f"  [{idx}] {c(s['ref'], YELLOW)} {s['desc']}")
            print()
            sel = input(f"{BOLD}{t('stash_list_prompt')}{RESET}").strip()
            if sel.lower() in ["b", ""]:
                break
            if sel.isdigit() and 1 <= int(sel) <= len(stashes):
                chosen_idx = int(sel) - 1
                chosen = stashes[chosen_idx]
                print(f"\n  {c(chosen['ref'], YELLOW)}: {chosen['desc']}")
                print(f"  {t('stash_entry_opt_peek')}")
                print(f"  {t('stash_entry_opt_apply')}")
                print(f"  {t('stash_entry_opt_drop')}")
                print(f"  {t('stash_entry_opt_back')}")
                action = input(f"{BOLD}{t('stash_entry_prompt')}{RESET}").strip().lower()
                if action == "p":
                    diff_out = engine.get_stash_diff(chosen_idx, color=True)
                    print("\n" + (diff_out if diff_out else c(t("no_diff"), DIM)))
                    prompt_press_enter()
                elif action == "a":
                    ok, msg = engine.stash_apply(chosen_idx)
                    print(c(msg, GREEN if ok else RED))
                    prompt_press_enter()
                elif action == "d":
                    ok, msg = engine.stash_drop(chosen_idx)
                    print(c(msg, GREEN if ok else RED))
                    prompt_press_enter()
            else:
                print(c(t("invalid_choice"), RED))

    def _action_history(self, engine: GitEngine):
        """提交历史及详情查看（支持 /关键词 与 @文件名 搜索历史快照）"""
        query = ""
        while True:
            kw, fpath = GitEngine.parse_history_query(query)
            hist = engine.search_history(kw, 15, file_path=fpath)
            print(c(f"📜 {t('history_menu_title')}", BOLD + CYAN))
            if not hist:
                if query:
                    print(c(t("history_search_empty", query=query), YELLOW))
                    query = ""
                    prompt_press_enter()
                    continue
                print(t("no_history"))
                prompt_press_enter()
                return

            commit_hashes = []
            for idx, item in enumerate(hist, start=1):
                parts = item.split("|")
                if len(parts) >= 4:
                    h, author, when, msg = parts[0], parts[1], parts[2], parts[3]
                    deco = f" {c(parts[4].strip(), GREEN)}" if len(parts) >= 5 and parts[4].strip() else ""
                    commit_hashes.append(h)
                    print(f"  [{idx}] {c('●', CYAN)} {c(h, YELLOW)}{deco} {BOLD}{msg}{RESET} {c('(' + when + ' · ' + author + ')', DIM)}")
                else:
                    commit_hashes.append(item.split()[0] if item.split() else "")
                    print(f"  [{idx}] {item}")

            print()
            inspect_choice = input(t("history_prompt_search")).strip()
            if not inspect_choice or inspect_choice.lower() == "b":
                return
            if inspect_choice.startswith("/") or inspect_choice.startswith("@"):
                query = inspect_choice[1:].strip() if inspect_choice.startswith("/") else inspect_choice
                continue
            if inspect_choice.isdigit() and 1 <= int(inspect_choice) <= len(commit_hashes):
                target_hash = commit_hashes[int(inspect_choice) - 1]
                print()
                print(c(f"─── {t('history_commit_detail_title', commit=target_hash)} ───", BOLD + CYAN))
                detail = engine.get_commit_detail(target_hash)
                print(detail)
                print()
                act = input(f"{BOLD}{t('history_cli_action_prompt')}{RESET}").strip().lower()
                if act == "c":
                    print()
                    print(c(f"─── {t('history_cli_compare_title', commit=target_hash)} ───", BOLD + CYAN))
                    cmp_diff = engine.diff_against_commit(target_hash, color=True)
                    print(cmp_diff if cmp_diff else c(t("history_cli_compare_clean", commit=target_hash), GREEN))
                elif act == "r":
                    conf = input(c(t("time_machine_revert_confirm", commit=target_hash) + " (y/n): ", YELLOW)).strip().lower()
                    if conf == "y":
                        ok, msg = engine.revert_commit(target_hash)
                        print(c(msg, GREEN if ok else RED))
                elif act == "b":
                    bname = input(t("time_machine_branch_prompt", commit=target_hash)).strip()
                    if bname:
                        ok, msg = engine.create_branch_at_commit(target_hash, bname)
                        print(c(msg, GREEN if ok else RED))
                break
            else:
                print(c(t("invalid_choice"), RED))

        prompt_press_enter()

    def _action_diff(self, engine: GitEngine):
        """代码差异查看子菜单"""
        print(c(f"🔍 {t('diff_menu_title')}", BOLD + CYAN))
        print(f" {t('diff_opt_unstaged')}")
        print(f" {t('diff_opt_staged')}")
        print(f" {t('diff_opt_file')}")
        print(f" {t('back_to_main')}")
        print()

        sub = input(f"{BOLD}{t('diff_prompt')}{RESET}").strip()
        if sub == "1":
            diff = engine.get_diff(staged=False, color=True)
            if diff:
                print(diff)
            else:
                print(c(t("no_diff"), GREEN))
        elif sub == "2":
            diff = engine.get_diff(staged=True, color=True)
            if diff:
                print(diff)
            else:
                print(c(t("no_diff"), GREEN))
        elif sub == "3":
            info = engine.get_info()
            mod_files = list(dict.fromkeys(info["modified"] + info["staged"] + info["untracked"]))
            if not mod_files:
                print(c(t("diff_no_modified_files"), GREEN))
            else:
                for idx, f in enumerate(mod_files, start=1):
                    print(f"  [{idx}] {f}")
                f_sel = input(f"\n{BOLD}{t('diff_file_prompt')}{RESET}").strip()
                if f_sel.isdigit() and 1 <= int(f_sel) <= len(mod_files):
                    target_f = mod_files[int(f_sel) - 1]
                    diff = engine.get_diff(file_path=target_f, color=True)
                    if diff:
                        print(diff)
                    else:
                        print(c(t("no_diff"), GREEN))
        prompt_press_enter()

    def _action_clean(self, engine: GitEngine):
        """清理未跟踪文件"""
        print(c(f"🧹 {t('clean_title')}", BOLD + CYAN))
        preview = engine.clean_preview()
        if not preview:
            print(c(f"✨ {t('clean_nothing')}", GREEN))
            prompt_press_enter()
            return

        print(c(t("clean_preview_title"), YELLOW))
        for p in preview:
            print(f"  🗑️  {p}")
        print()
        confirm = input(c(t("clean_confirm"), RED)).strip().lower()
        if confirm == "y":
            ok, msg = engine.clean_execute()
            print(c(msg, GREEN if ok else RED))
        else:
            print(c(t("cancelled"), YELLOW))
        prompt_press_enter()

    def _action_tag(self, engine: GitEngine):
        """版本标签管理子菜单"""
        print(c(f"🏷️  {t('tag_title')}", BOLD + CYAN))
        print(f" {t('tag_opt_list')}")
        print(f" {t('tag_opt_create')}")
        print(f" {t('tag_opt_delete')}")
        print(f" {t('tag_opt_push_all')}")
        print(f" {t('back_to_main')}")
        print()

        sub = input(f"{BOLD}{t('tag_prompt')}{RESET}").strip()
        if sub == "1":
            tags = engine.list_tags()
            if not tags:
                print(c(t("tag_none_found"), YELLOW))
            else:
                for t_name in tags:
                    print(f"  🏷️  {c(t_name, GREEN)}")
        elif sub == "2":
            tag_name = input(t("tag_name_prompt")).strip()
            if tag_name:
                tag_msg = input(t("tag_msg_prompt")).strip() or tag_name
                push_yn = input(t("tag_push_prompt")).strip().lower()
                ok, msg = engine.create_tag(tag_name, tag_msg, push=(push_yn != "n"))
                print(c(msg, GREEN if ok else RED))
        elif sub == "3":
            tags = engine.list_tags()
            if not tags:
                print(c(t("tag_none_found"), YELLOW))
            else:
                for idx, t_name in enumerate(tags, start=1):
                    print(f"  [{idx}] {t_name}")
                t_sel = input(f"\n{BOLD}{t('tag_delete_prompt')}{RESET}").strip()
                target_tag = ""
                if t_sel.isdigit() and 1 <= int(t_sel) <= len(tags):
                    target_tag = tags[int(t_sel) - 1]
                elif t_sel in tags:
                    target_tag = t_sel
                if target_tag:
                    rem_yn = input(t("tag_delete_remote_confirm")).strip().lower()
                    ok, msg = engine.delete_tag(target_tag, remote=(rem_yn == "y"))
                    print(c(msg, GREEN if ok else RED))
        elif sub == "4":
            ok, msg = engine.push_all_tags()
            print(c(msg, GREEN if ok else RED))
        prompt_press_enter()

    def _action_remote(self, engine: GitEngine):
        """远程仓库设置子菜单"""
        current_url = engine.get_remote_url()
        print(c(f"🌐 {t('remote_title')}", BOLD + CYAN))
        if current_url:
            print(f"  {t('remote_origin_label', url=c(current_url, GREEN))}\n")
        else:
            print(f"  {c(t('remote_none'), YELLOW)}\n")

        print(f" {t('remote_opt_view')}")
        print(f" {t('remote_opt_set')}")
        print(f" {t('remote_opt_test')}")
        print(f" {t('remote_opt_open_web')}")
        print(f" {t('remote_opt_open_pr')}")
        print(f" {t('back_to_main')}")
        print()

        sub = input(f"{BOLD}{t('remote_prompt')}{RESET}").strip()
        if sub == "1":
            remotes = engine.list_remotes()
            if remotes:
                for r in remotes:
                    print(f"  {BOLD}{r['name']}{RESET} \t{r['url']} ({r['type']})")
            else:
                print(c(t("remote_none"), YELLOW))
        elif sub == "2":
            new_url = input(t("remote_set_prompt")).strip()
            if new_url:
                ok, msg = engine.set_remote_origin(new_url)
                print(c(msg, GREEN if ok else RED))
        elif sub == "3":
            ok, msg = run_with_spinner(t("remote_testing"), engine.test_remote_connection)
            print(c(msg, GREEN if ok else RED))
        elif sub == "4":
            web_url = engine.get_remote_web_url()
            if web_url:
                webbrowser.open(web_url)
                print(c(t("opened_in_browser", url=web_url), GREEN))
            else:
                print(c(t("gui_no_web_remote"), YELLOW))
        elif sub == "5":
            pr_url = engine.get_pr_compare_url()
            if pr_url:
                webbrowser.open(pr_url)
                print(c(t("opened_in_browser", url=pr_url), GREEN))
            else:
                print(c(t("pr_not_feature_branch"), YELLOW))
        prompt_press_enter()

    def _action_multi_sync(self):
        """多仓库巡检与同步"""
        self._handle_multi_repo_view()

    def _action_gitignore(self, engine: GitEngine):
        """.gitignore 快速编辑器"""
        while True:
            print(c(f"🚫 {t('gitignore_title')}", BOLD + CYAN))
            content = engine.get_gitignore_content()
            if content:
                print(c(t("gitignore_current_label"), BOLD))
                for line in content.splitlines()[:30]:
                    print(f"  {c(line, DIM)}")
                if len(content.splitlines()) > 30:
                    print(c(t("history_more_lines", total=len(content.splitlines())), DIM))
            else:
                print(c(t("gitignore_empty_file"), YELLOW))
            print()
            print(c(t("gitignore_tpl_title"), BOLD))
            print(f"  {c('[1]', CYAN)} Python   {c('[2]', CYAN)} Node.js   {c('[3]', CYAN)} macOS/IDE   {c('[4]', CYAN)} Secrets (.env)")
            pattern = input(f"{BOLD}{t('gitignore_cli_tpl_prompt')}{RESET}").strip()
            if not pattern or pattern.lower() == "b":
                break
            tpl_map = {"1": "python", "2": "node", "3": "macos", "4": "secrets"}
            if pattern in tpl_map:
                ok, msg = engine.apply_gitignore_template(tpl_map[pattern])
            else:
                ok, msg = engine.append_to_gitignore(pattern)
            print(c(msg, GREEN if ok else RED))
        prompt_press_enter()

    # ─────────────────────────────────────────────────────────
    # 多账号 / 设置菜单
    # ─────────────────────────────────────────────────────────

    def _action_accounts(self, engine: GitEngine):
        """多账号 / 多配置文件切换与绑定中心"""
        while True:
            curr = self.resolver.resolve(engine.repo_path, self.explicit_profile)
            profiles = self.resolver.store.list_profiles()
            print()
            print(c(f"👤 {t('account_title')}", BOLD + MAGENTA))
            print(f"  {t('account_active_line', pid=c(curr.profile_id, GREEN), email=curr.git_email or '-', source=curr.source)}\n")
            for idx, p in enumerate(profiles, start=1):
                mark = c("✓", GREEN) if p.profile_id == curr.profile_id else " "
                ssh_info = f" · SSH:{Path(p.ssh_key_path).name}" if p.ssh_key_path else ""
                print(f"  [{idx}] [{mark}] {BOLD}{p.profile_id}{RESET}  {p.git_name} <{p.git_email}>{c(ssh_info, DIM)}")

            print(f"\n  {t('account_opt_new')}")
            print(f"  {t('account_opt_bind_repo')}")
            print(f"  {t('account_opt_add_rule')}")
            print(f"  {t('back_to_main')}")
            print()
            sub = input(f"{BOLD}{t('account_prompt')}{RESET}").strip()
            if not sub or sub.lower() == "b":
                break
            elif sub.isdigit() and 1 <= int(sub) <= len(profiles):
                chosen = profiles[int(sub) - 1]
                self.explicit_profile = chosen.profile_id
                self.config_mgr.set_active_profile_id(chosen.profile_id)
                engine.set_user_context(chosen)
                print(c(t("account_switched", pid=chosen.profile_id), GREEN))
            elif sub.lower() == "n":
                pid = input(t("account_new_id_prompt")).strip()
                gname = input(t("identity_name_prompt")).strip()
                gemail = input(t("identity_email_prompt")).strip()
                ssh_key = input(t("account_ssh_prompt")).strip()
                if pid and gname and gemail:
                    new_ctx = UserContext(
                        profile_id=pid, display_name=pid,
                        git_name=gname, git_email=gemail,
                        ssh_key_path=ssh_key, source="active",
                    )
                    self.resolver.store.save_profile(new_ctx)
                    self.explicit_profile = pid
                    self.config_mgr.set_active_profile_id(pid)
                    engine.set_user_context(new_ctx)
                    print(c(t("account_created", pid=pid), GREEN))
            elif sub.lower() == "l":
                if self.resolver.bind_repo_profile(engine.repo_path, curr.profile_id):
                    print(c(t("account_bound_repo", pid=curr.profile_id), GREEN))
            elif sub.lower() == "g":
                pat = input(t("account_rule_prompt")).strip()
                if pat:
                    self.config_mgr.add_profile_rule(pat, curr.profile_id)
                    print(c(t("account_rule_added", pattern=pat, pid=curr.profile_id), GREEN))
            prompt_press_enter()

    def _menu_recent_repos(self) -> bool:
        """查看并切换到最近打开的 Git 仓库"""
        repos = self.config_mgr.get_recent_repos()
        print()
        print(c(f"📂 {t('recent_repos_title')}", BOLD + CYAN))
        if not repos:
            print(c(t("recent_repos_empty"), YELLOW))
            prompt_press_enter()
            return False
        for idx, rp in enumerate(repos, start=1):
            print(f"  [{idx}] {BOLD}{Path(rp).name}{RESET}  {c(rp, DIM)}")
        print()
        sel = input(f"{BOLD}{t('recent_repos_prompt')}{RESET}").strip()
        if sel.isdigit() and 1 <= int(sel) <= len(repos):
            self.target_dir = repos[int(sel) - 1]
            return True
        return False

    def _menu_manage_features(self, engine: Optional[GitEngine] = None):
        """设置主菜单"""
        while True:
            print()
            print(c("══════════════════════════════════════════", YELLOW))
            print(c(f"  🛠️  {t('settings_title')}", BOLD + YELLOW))
            print(c("══════════════════════════════════════════", YELLOW))
            print(f" {t('settings_opt_presets')}")
            print(f" {t('settings_opt_add_custom')}")
            print(f" {t('settings_opt_remove_custom')}")
            print(f" {t('settings_opt_lang')}")
            print(f" {t('settings_opt_reset')}")
            if engine is not None:
                print(f" {t('settings_opt_doctor')}")
            print(f" {t('back_to_main')}")
            print()

            sub = input(f"{BOLD}{t('select_setting')}{RESET}").strip()
            if sub.lower() in ["b", ""]:
                break
            elif sub == "1":
                self._menu_toggle_presets()
            elif sub == "2":
                self._menu_add_custom_cmd()
            elif sub == "3":
                self._menu_remove_custom_cmd()
            elif sub == "4":
                self._menu_switch_language()
            elif sub == "5":
                conf = input(c(t("reset_confirm"), RED)).strip().lower()
                if conf == "y":
                    self.config_mgr.reset_to_defaults()
                    print(c(t("reset_done"), GREEN))
                    prompt_press_enter()
            elif sub == "6" and engine is not None:
                checks = run_with_spinner(t("doctor_btn"), lambda: engine.run_doctor(check_remote=True))
                icons = {"ok": "✅", "warn": "⚠️", "fail": "❌"}
                print()
                for chk in checks:
                    col = GREEN if chk["status"] == "ok" else (YELLOW if chk["status"] == "warn" else RED)
                    print(f"  {icons.get(chk['status'], '•')} {c(chk['label'], col)}")
                prompt_press_enter()

    def _menu_switch_language(self):
        """语言切换"""
        print()
        print(c(t("lang_switch_title"), BOLD + CYAN))
        print(f"  {t('lang_opt_en')}")
        print(f"  {t('lang_opt_zh')}")
        print(f"  {t('back_to_main')}")
        print()

        prompt_str = "Choose language [1/2, b to cancel]: " if get_language() == "en" else "请选择语言 [1/2, b 返回]: "
        choice = input(f"{BOLD}{prompt_str}{RESET}").strip()
        if choice == "1":
            self.config_mgr.set_language("en")
            print(c(t("lang_changed"), GREEN))
        elif choice == "2":
            self.config_mgr.set_language("zh")
            print(c(t("lang_changed"), GREEN))
        prompt_press_enter()

    def _menu_toggle_presets(self):
        """开关备选功能"""
        while True:
            active_ids = self.config_mgr.get_active_preset_ids()

            print()
            print(c(t("feature_store_title"), BOLD + CYAN))
            for idx, pid in enumerate(ALL_PRESET_IDS, start=1):
                meta = get_preset_info(pid)
                is_on = pid in active_ids
                status_badge = c(t("feature_enabled"), GREEN) if is_on else c(t("feature_disabled"), GRAY)
                print(f"  [{idx}] {status_badge} {BOLD}{meta['name']}{RESET} ── {c(meta['short_desc'], DIM)}")

            print(f"\n{c(t('feature_toggle_hint'), DIM)}")
            choice = input(f"{BOLD}{t('feature_toggle_prompt')}{RESET}").strip()

            if choice.lower() in ["b", ""]:
                break

            if choice.lower() == "f":
                self._action_quick_file(engine)
                continue

            quick_aliases = {"p": "pull", "d": "diff", "h": "history", "u": "undo", "b": "branch"}
            if choice.lower() in quick_aliases:
                self._dispatch_action(engine, {"type": "preset", "id": quick_aliases[choice.lower()]})
                continue

            if choice.isdigit():
                num = int(choice)
                if 1 <= num <= len(ALL_PRESET_IDS):
                    target_id = ALL_PRESET_IDS[num - 1]
                    meta = get_preset_info(target_id)
                    if target_id in active_ids:
                        self.config_mgr.disable_preset(target_id)
                        print(c(t("feature_turned_off", name=meta['name']), YELLOW))
                    else:
                        self.config_mgr.enable_preset(target_id)
                        print(c(t("feature_turned_on", name=meta['name']), GREEN))
                else:
                    print(c(t("out_of_range", choice=choice), RED))

    def _menu_add_custom_cmd(self):
        """添加自定义命令"""
        print()
        print(c(t("add_custom_title"), BOLD + GREEN))
        name = input(t("custom_name_prompt")).strip()
        if not name:
            prompt_press_enter()
            return
        cmd = input(t("custom_cmd_prompt")).strip()
        if not cmd:
            prompt_press_enter()
            return
        desc = input(t("custom_desc_prompt")).strip()

        self.config_mgr.add_custom_command(name, cmd, desc)
        print(c(t("custom_added", name=name), GREEN))
        prompt_press_enter()

    def _menu_remove_custom_cmd(self):
        """删除自定义命令"""
        cmds = self.config_mgr.get_custom_commands()
        if not cmds:
            print(c(t("remove_custom_empty"), YELLOW))
            prompt_press_enter()
            return
        print()
        print(c(t("remove_custom_title"), BOLD + RED))
        for idx, item in enumerate(cmds, start=1):
            print(f"  [{idx}] {item['name']} ({item['cmd']})")
        choice = input(f"{BOLD}{t('select_number_back_prompt')}{RESET}").strip()
        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(cmds):
                item = cmds[idx - 1]
                self.config_mgr.remove_custom_command(item["id"])
                print(c(t("custom_removed", name=item['name']), GREEN))
            else:
                print(c(t("out_of_range", choice=choice), RED))
        prompt_press_enter()

    # ─────────────────────────────────────────────────────────
    # 多仓库支持
    # ─────────────────────────────────────────────────────────

    def _handle_non_git_dir(self):
        repos = scan_multi_repos(self.target_dir)
        if repos:
            print(c(t("non_git_sub_found", count=len(repos)), CYAN))
            self._handle_multi_repo_view(repos)
        else:
            draw_box([f"  {BOLD}{t('non_git_title')}{RESET}"], color=YELLOW, min_inner=58)
            print()
            print(f" {t('init_repo_opt')}")
            print(f" {t('clone_repo_opt')}")
            print(f" [q] {t('menu_quit')}")
            print()
            c_input = input(f"{BOLD}{t('non_git_select_prompt')}{RESET}").strip()
            if c_input == "1":
                res = run_git(["init"], cwd=self.target_dir)
                if res.success:
                    print(c(t("init_ok_msg"), GREEN))
                    prompt_press_enter()
                    self._run_single_repo_menu()
                else:
                    print(c(t("init_fail_msg", error=res.stderr), RED))
            elif c_input == "2":
                url = input(t("clone_url_prompt")).strip()
                if url:
                    ok_c, msg_c = run_with_spinner(
                        t("cloning_msg", url=url),
                        lambda: clone_repo(url, cwd=self.target_dir),
                    )
                    print(c(msg_c, GREEN if ok_c else RED))
                prompt_press_enter()

    def _sync_repo_batch(self, selected_repos: List[Dict[str, Any]]):
        """多线程并发批量同步多仓库列表（异常隔离，单仓失败不影响其余仓库）"""
        from concurrent.futures import ThreadPoolExecutor

        def _sync_one(r: Dict[str, Any]):
            try:
                eng = GitEngine(r["path"])
                ok, logs = eng.one_click_sync()
                return r, ok, logs
            except Exception as exc:
                return r, False, [f"❌ {exc}"]

        results = run_with_spinner(
            t("multi_syncing", count=len(selected_repos)),
            lambda: list(ThreadPoolExecutor(max_workers=min(4, max(1, len(selected_repos)))).map(_sync_one, selected_repos)),
        )
        succ, fail = 0, 0
        for r, ok, logs in results:
            print(f"\n▸ Repo: {BOLD}{r['name']}{RESET}")
            for ln in logs:
                print(f"  {ln}")
            if ok:
                succ += 1
            else:
                fail += 1
        print(c(f"\n{t('multi_sync_summary', succ=succ, fail=fail)}", GREEN if fail == 0 else YELLOW))
        prompt_press_enter()

    def _handle_multi_repo_view(self, repos: Optional[List[Dict[str, Any]]] = None):
        if repos is None:
            repos = run_with_spinner("Scanning repositories...", lambda: scan_multi_repos(self.target_dir))

        if not repos:
            print(c(t("no_repos_found"), YELLOW))
            prompt_press_enter()
            return

        print()
        print(c(f"════════ {t('multi_repo_title', count=len(repos))} ════════", BOLD + CYAN))
        for idx, r in enumerate(repos, start=1):
            st_text = c(t("sync_up_to_date"), GREEN) if r["is_clean"] and r["ahead"] == 0 else c(t("dirty_status", count=r["total_changes"]), YELLOW)
            ahead_str = f" ↑{r['ahead']}" if r["ahead"] > 0 else ""
            behind_str = f" ↓{r['behind']}" if r["behind"] > 0 else ""
            print(f" [{idx}] {pad_to_width(BOLD + r['name'] + RESET, 22)} {pad_to_width(c(r['branch'], CYAN), 14)} {st_text}{ahead_str}{behind_str}")

        print("\n" + t("multi_opt_enter"))
        print(t("multi_opt_all"))
        print(t("multi_opt_comma"))
        print(f"  {t('back_to_main')}")
        print()

        choice = input(f"{BOLD}{t('select_option_prompt')}{RESET}").strip()
        if choice.lower() in ["b", ""]:
            return
        elif choice.lower() == "a":
            print(c(f"\n🚀 {t('multi_syncing', count=len(repos))}", BOLD + CYAN))
            self._sync_repo_batch(repos)
        elif choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(repos):
                sub_cli = FoolGitCLI(target_dir=repos[idx - 1]["path"])
                sub_cli._run_single_repo_menu()
            else:
                print(c(t("out_of_range", choice=choice), RED))
                prompt_press_enter()
        elif "," in choice:
            indices = []
            for part in choice.split(","):
                part = part.strip()
                if part.isdigit():
                    n = int(part)
                    if 1 <= n <= len(repos):
                        indices.append(n - 1)
            if not indices:
                print(c(t("invalid_choice"), RED))
                prompt_press_enter()
                return
            selected = [repos[i] for i in indices]
            print(c(f"\n🚀 {t('multi_syncing_selected', count=len(selected))}", BOLD + CYAN))
            self._sync_repo_batch(selected)
