"""
FoolGit CLI 可执行入口模块 (用于 setup.py / pyproject.toml entry_points 与 CLI 分发)
"""

import sys
import os

from . import __version__
from .cli import FoolGitCLI


def _extract_profile_flag(raw_args):
    """提取 --profile <id> 或 --profile=<id> 参数，返回 (explicit_profile, remaining_args)"""
    explicit = None
    cleaned = []
    i = 0
    while i < len(raw_args):
        arg = raw_args[i]
        if arg == "--profile" and i + 1 < len(raw_args):
            explicit = raw_args[i + 1]
            i += 2
            continue
        elif arg.startswith("--profile="):
            explicit = arg.split("=", 1)[1]
            i += 1
            continue
        cleaned.append(arg)
        i += 1
    return explicit, cleaned


def main():
    explicit_profile, args = _extract_profile_flag(sys.argv[1:])

    if "-v" in args or "--version" in args:
        print(f"FoolGit version {__version__}")
        sys.exit(0)

    if "-h" in args or "--help" in args:
        print("FoolGit - Simple & Foolproof Git Assistant")
        print("Usage: foolgit [path | command] [options]")
        print("Commands:")
        print("  sync [msg]     One-click pull, add, commit & push (-f/--force to bypass risk guard)")
        print("  pull           Safely pull latest remote updates")
        print("  status | s     Show concise repo status & sync preview")
        print("  doctor         Run 1-second repo health & auth check")
        print("  clone <url>    Safely clone a remote repo with auth diagnostics")
        print("  profile        Manage & switch multi-account profiles (list/use/bind)")
        print("  log | history  Show recent snapshot timeline")
        print("  web            Open remote repository in browser")
        print("  pr             Open Create Pull Request / Compare page")
        print("  gui            Launch PyQt6 lightweight desktop GUI")
        print("Options:")
        print("  --profile <id> Use a specific account profile for this command")
        print("  -g, --gui      Launch PyQt6 lightweight desktop GUI")
        print("  -v, --version  Show version number")
        print("  -h, --help     Show this help message")
        print("\nRun 'foolgit' directly inside any Git repository for interactive menu.")
        sys.exit(0)

    if "-g" in args or "--gui" in args or (args and args[0] == "gui"):
        target_dir = args[1] if (args and args[0] == "gui" and len(args) > 1) else (
            args[0] if (args and not args[0].startswith("-") and args[0] != "gui") else "."
        )
        from .gui_launcher import ensure_pyqt6_or_reexec
        if not ensure_pyqt6_or_reexec(sys.argv):
            sys.exit(1)
        import importlib
        gui_mod = importlib.import_module("foolgit_pkg.gui")
        gui_mod.launch_gui(target_dir=target_dir)
        sys.exit(0)

    if args and args[0] == "profile":
        from .config import ConfigManager
        from .profiles import ContextResolver
        from .i18n import t
        cfg = ConfigManager()
        resolver = ContextResolver(cfg)
        sub = args[1] if len(args) > 1 else "list"
        if sub == "list":
            curr = resolver.resolve(".", explicit_profile)
            for p in resolver.store.list_profiles():
                mark = "✓" if p.profile_id == curr.profile_id else " "
                print(f" [{mark}] {p.profile_id}  ({p.git_name} <{p.git_email}>)")
            sys.exit(0)
        elif sub == "use" and len(args) > 2:
            pid = args[2]
            if resolver.store.get_profile(pid) is None:
                print(t("account_not_found", pid=pid))
                sys.exit(1)
            cfg.set_active_profile_id(pid)
            print(t("account_switched", pid=pid))
            sys.exit(0)
        elif sub == "bind" and len(args) > 2:
            pid = args[2]
            if resolver.bind_repo_profile(".", pid):
                print(t("account_bound_repo", pid=pid))
                sys.exit(0)
            print(t("account_not_found", pid=pid))
            sys.exit(1)
        print("Usage: foolgit profile [list | use <id> | bind <id>]")
        sys.exit(0)

    if args and args[0] == "clone":
        from .config import ConfigManager
        from .core import clone_repo
        from .profiles import ContextResolver
        from .i18n import t
        cfg = ConfigManager()
        ctx = ContextResolver(cfg).resolve(".", explicit_profile)
        if len(args) < 2:
            print(t("clone_missing_url"))
            sys.exit(1)
        url = args[1]
        dest = args[2] if len(args) > 2 else None
        ok, msg = clone_repo(url, dest, user_context=ctx)
        print(msg)
        sys.exit(0 if ok else 1)

    # One-shot fast CLI subcommands
    if args and args[0] in ("sync", "pull", "status", "s", "doctor", "log", "history", "web", "pr"):
        from .config import ConfigManager
        from .core import GitEngine, is_git_repo
        from .profiles import ContextResolver
        from .i18n import t
        cfg = ConfigManager()
        if not is_git_repo("."):
            print(t("not_git_error"))
            sys.exit(1)
        ctx = ContextResolver(cfg).resolve(".", explicit_profile)
        eng = GitEngine(".", user_context=ctx)
        subcmd = args[0]
        if subcmd == "sync":
            has_id, _, _ = eng.check_git_identity()
            if not has_id:
                print(f"🪪 {t('identity_missing_desc')}")
                sys.exit(1)
            force_sync = "-f" in args[1:] or "--force" in args[1:]
            msg_parts = [a for a in args[1:] if a not in ("-f", "--force")]
            risks = eng.check_sync_risks()
            if risks["has_risk"] and not force_sync:
                print(f"⚠️  {t('risk_warning_title')}")
                for line in GitEngine.format_risk_lines(risks):
                    print(f"  {line}")
                print(f"💡 {t('sync_cli_risk_abort')}")
                sys.exit(1)
            msg = " ".join(msg_parts).strip() or None
            ok, logs = eng.one_click_sync(msg)
            for l in logs:
                print(l)
            if ok:
                pr_url = eng.get_pr_compare_url()
                if pr_url:
                    print(t("pr_available_hint", url=pr_url))
            sys.exit(0 if ok else 1)
        elif subcmd == "doctor":
            no_remote = "--offline" in args[1:]
            checks = eng.run_doctor(check_remote=not no_remote)
            icons = {"ok": "✅", "warn": "⚠️", "fail": "❌"}
            has_fail = False
            for chk in checks:
                if chk["status"] == "fail":
                    has_fail = True
                print(f"{icons.get(chk['status'], '•')} {chk['label']}")
            sys.exit(1 if has_fail else 0)
        elif subcmd == "pull":
            ok, msg = eng.safe_pull()
            print(msg)
            sys.exit(0 if ok else 1)
        elif subcmd in ("log", "history"):
            for item in eng.get_recent_history(10):
                parts = item.split("|")
                if len(parts) >= 4:
                    h, author, when, msg = parts[0], parts[1], parts[2], parts[3]
                    deco = f" {parts[4].strip()}" if len(parts) >= 5 and parts[4].strip() else ""
                    print(f"● {h}{deco}  ─  {msg} ({when} · {author})")
                else:
                    print(item)
            sys.exit(0)
        elif subcmd == "web":
            import webbrowser
            web_url = eng.get_remote_web_url()
            if not web_url:
                print(t("gui_no_web_remote"))
                sys.exit(1)
            webbrowser.open(web_url)
            print(t("opened_in_browser", url=web_url))
            sys.exit(0)
        elif subcmd == "pr":
            import webbrowser
            pr_url = eng.get_pr_compare_url()
            if not pr_url:
                print(t("pr_not_feature_branch"))
                sys.exit(1)
            webbrowser.open(pr_url)
            print(t("opened_in_browser", url=pr_url))
            sys.exit(0)
        else:
            info = eng.get_info()
            oid = f" ({info['commit_oid']})" if info.get("commit_oid") else ""
            print(f"📁 {info['name']}  🌿 {info['branch']}{oid}")
            print(f"⚡ {eng.get_sync_preview()}")
            if info.get("conflicts"):
                print(f"🚑 {t('conflict_banner_cli', count=len(info['conflicts']))}")
            sys.exit(0)

    target_dir = args[0] if args and not args[0].startswith("-") else "."
    cli = FoolGitCLI(target_dir=target_dir, explicit_profile=explicit_profile)
    cli.run()


if __name__ == "__main__":
    main()
