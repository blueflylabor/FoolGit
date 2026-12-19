"""
FoolGit 核心执行引擎
封装 Git 底层命令、状态检测、多语言友好反馈以及多仓库扫描能力。
与 CLI/GUI 视图完全解耦。
"""

import os
import shlex
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

from .i18n import t

_NETWORK_GIT_SUBCMDS = {"pull", "push", "fetch", "clone", "ls-remote"}


def parse_custom_git_args(raw_cmd: str) -> List[str]:
    """安全解析自定义 Git 命令参数（支持引号参数）"""
    try:
        tokens = shlex.split(raw_cmd.strip())
    except ValueError:
        tokens = raw_cmd.strip().split()
    if tokens and tokens[0].lower() == "git":
        tokens = tokens[1:]
    return tokens


class GitResult:
    """Git 命令执行结果"""
    def __init__(self, code: int, stdout: str, stderr: str, cmd: str = ""):
        self.code = code
        self.stdout = stdout.strip()
        self.stderr = stderr.strip()
        self.cmd = cmd

    @property
    def success(self) -> bool:
        return self.code == 0

    @property
    def output(self) -> str:
        return self.stdout if self.stdout else self.stderr


def run_git(
    args: List[str],
    cwd: str = ".",
    timeout: Optional[int] = None,
    extra_env: Optional[Dict[str, str]] = None,
) -> GitResult:
    """在指定目录安全执行 git 命令（带超时、非交互终端保护与上下文隔离环境注入）"""
    full_cmd = ["git"] + args
    if timeout is None:
        subcmd = args[0].lower() if args else ""
        timeout = 60 if subcmd in _NETWORK_GIT_SUBCMDS else 30

    if not Path(cwd).exists():
        return GitResult(-1, "", f"Directory not found: {cwd}", " ".join(full_cmd))

    env = os.environ.copy()
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    if extra_env:
        env.update(extra_env)

    try:
        proc = subprocess.run(
            full_cmd,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return GitResult(proc.returncode, proc.stdout, proc.stderr, " ".join(full_cmd))
    except subprocess.TimeoutExpired:
        return GitResult(-2, "", t("git_timeout_error", seconds=timeout), " ".join(full_cmd))
    except Exception as e:
        return GitResult(-1, "", str(e), " ".join(full_cmd))


def get_repo_root(path: str = ".") -> Optional[Path]:
    """获取 Git 仓库根目录"""
    res = run_git(["rev-parse", "--show-toplevel"], cwd=path)
    if res.success and res.stdout:
        return Path(res.stdout.strip())
    return None


def is_git_repo(path: str = ".") -> bool:
    """检测指定路径是否处于 Git 仓库工作区内 (复用 show-toplevel 减少一次进程调用)"""
    return get_repo_root(path) is not None


def resolve_startup_repo(target_dir: str, recent_repos: List[str]) -> Optional[str]:
    """解析启动目标目录：若当前目录非仓库（如 macOS 访达以 / 启动），自动回退到最近的有效 Git 仓库"""
    if is_git_repo(target_dir):
        root = get_repo_root(target_dir)
        return str(root) if root else target_dir
    try:
        resolved = Path(target_dir).resolve()
    except OSError:
        resolved = None
    if target_dir == "." or resolved in (Path("/"), Path.home()):
        for rp in recent_repos:
            if rp and is_git_repo(rp):
                root = get_repo_root(rp)
                return str(root) if root else rp
    return None


def clone_repo(
    url: str,
    dest: Optional[str] = None,
    cwd: str = ".",
    user_context: Optional[Any] = None,
) -> Tuple[bool, str]:
    """带超时保护、账号上下文隔离与鉴权人话诊断的安全克隆"""
    url = url.strip()
    if not url:
        return False, t("clone_missing_url")
    args = ["clone", url]
    if dest and dest.strip():
        args.append(dest.strip())
    extra_env = user_context.build_git_env() if user_context is not None else None
    res = run_git(args, cwd=cwd, timeout=60, extra_env=extra_env)
    if res.success:
        return True, t("clone_ok", url=url)
    err_text = res.stderr or res.stdout
    diag = GitEngine(cwd).diagnose_remote_error(err_text)
    msg = t("clone_fail", error=err_text)
    if diag:
        msg += f"\n💡 {diag}"
    return False, msg


class GitEngine:
    """单一仓库操作管理器（支持 UserContext 运行时依赖注入）"""

    def __init__(self, repo_path: str = ".", user_context: Optional[Any] = None):
        self.repo_path = str(get_repo_root(repo_path) or Path(repo_path).resolve())
        self._cached_remote_url: Optional[str] = None
        self.user_context = user_context

    def set_user_context(self, user_context: Optional[Any]) -> None:
        """动态更新当前仓库实例的运行时账号上下文"""
        self.user_context = user_context

    def _git(self, args: List[str], timeout: Optional[int] = None) -> GitResult:
        """带当前 UserContext 隔离环境变量执行 git 命令"""
        extra_env = self.user_context.build_git_env() if self.user_context is not None else None
        return run_git(args, cwd=self.repo_path, timeout=timeout, extra_env=extra_env)

    def get_remote_url(self) -> str:
        """按需获取远程 origin 地址并缓存，避免每次渲染都调用"""
        if self._cached_remote_url is None:
            remote_res = run_git(["remote", "get-url", "origin"], cwd=self.repo_path)
            self._cached_remote_url = remote_res.stdout if remote_res.success else ""
        return self._cached_remote_url

    def get_remote_web_url(self) -> str:
        """将 SSH/HTTPS 的 origin 地址转换为可直接在浏览器打开的网页链接"""
        raw = self.get_remote_url().strip()
        if not raw:
            return ""
        url = raw
        if url.startswith("git@") and ":" in url:
            host_part, path_part = url[4:].split(":", 1)
            url = f"https://{host_part}/{path_part}"
        elif url.startswith("ssh://git@"):
            url = "https://" + url[len("ssh://git@"):]
        if url.endswith(".git"):
            url = url[:-4]
        return url if url.startswith("http://") or url.startswith("https://") else ""

    def get_pr_compare_url(self) -> str:
        """如果当前处于功能分支，生成一键创建 PR / 对比页面的网页链接"""
        web_url = self.get_remote_web_url()
        if not web_url:
            return ""
        info = self.get_info()
        branch = info["branch"]
        if branch in ("main", "master", "HEAD", "(detached)"):
            return ""
        if "gitlab" in web_url.lower():
            return f"{web_url}/-/merge_requests/new?merge_request[source_branch]={branch}"
        return f"{web_url}/compare/{branch}?expand=1"

    def get_info(self) -> Dict[str, Any]:
        """获取仓库当前详细健康状况与状态指标 (使用 porcelain=v2 单次高效解析)"""
        status_res = run_git(["status", "--porcelain=v2", "--branch", "--untracked-files=all", "-z"], cwd=self.repo_path)

        branch = "HEAD"
        commit_oid = ""
        ahead = 0
        behind = 0
        has_upstream = False
        modified_files = []
        untracked_files = []
        staged_files = []
        conflict_files = []

        if status_res.success and status_res.stdout:
            records = iter(status_res.stdout.split("\0"))
            for line in records:
                if line.startswith("# branch.oid "):
                    oid = line[13:].strip()
                    if oid and oid != "(initial)":
                        commit_oid = oid[:7]
                elif line.startswith("# branch.head "):
                    branch = line[14:].strip()
                elif line.startswith("# branch.upstream "):
                    has_upstream = True
                elif line.startswith("# branch.ab "):
                    parts = line[12:].split()
                    for p in parts:
                        if p.startswith("+"):
                            ahead = int(p[1:])
                        elif p.startswith("-"):
                            behind = int(p[1:])
                elif line.startswith("1 "):
                    parts = line.split(" ", 8)
                    if len(parts) >= 9:
                        xy = parts[1]
                        fname = parts[8]
                        if xy[0] != ".":
                            staged_files.append(fname)
                        if xy[1] != ".":
                            modified_files.append(fname)
                elif line.startswith("2 "):
                    # In -z mode the original path is a separate record.
                    next(records, None)
                    parts = line.split(" ", 9)
                    if len(parts) >= 10:
                        xy = parts[1]
                        fname = parts[9]
                        if xy[0] != ".":
                            staged_files.append(fname)
                        if xy[1] != ".":
                            modified_files.append(fname)
                elif line.startswith("u "):
                    # u <XY> ... <path> (unmerged conflict entry)
                    parts = line.split(" ", 10)
                    if len(parts) >= 11:
                        conflict_files.append(parts[10])
                elif line.startswith("? "):
                    untracked_files.append(line[2:])

        total_changes = len(set(modified_files + untracked_files + staged_files + conflict_files))
        repo_name = Path(self.repo_path).name

        return {
            "name": repo_name,
            "path": self.repo_path,
            "status_ok": status_res.success,
            "status_error": status_res.stderr,
            "branch": branch,
            "commit_oid": commit_oid,
            "has_upstream": has_upstream,
            "ahead": ahead,
            "behind": behind,
            "is_clean": status_res.success and total_changes == 0,
            "total_changes": total_changes,
            "modified": modified_files,
            "untracked": untracked_files,
            "staged": staged_files,
            "conflicts": conflict_files,
            "remote_url": "origin" if has_upstream else self.get_remote_url(),
        }

    def check_git_identity(self) -> Tuple[bool, str, str]:
        """检测是否已配置 Git 提交身份 (优先使用当前 UserContext)"""
        if self.user_context and self.user_context.git_name and self.user_context.git_email:
            return True, self.user_context.git_name, self.user_context.git_email
        n_res = run_git(["config", "user.name"], cwd=self.repo_path)
        e_res = run_git(["config", "user.email"], cwd=self.repo_path)
        name = n_res.stdout.strip() if n_res.success else ""
        email = e_res.stdout.strip() if e_res.success else ""
        return bool(name and email), name, email

    def check_profile_mismatch(self) -> Optional[Dict[str, str]]:
        """防呆校验：检测仓库局部 .git/config 邮箱与当前激活 UserContext 是否不一致"""
        if not self.user_context or not self.user_context.git_email:
            return None
        local_res = run_git(["config", "--local", "user.email"], cwd=self.repo_path)
        local_email = local_res.stdout.strip() if local_res.success else ""
        if local_email and local_email.lower() != self.user_context.git_email.lower():
            return {
                "local_email": local_email,
                "profile_email": self.user_context.git_email,
                "profile_id": self.user_context.profile_id,
            }
        return None

    def set_git_identity(self, name: str, email: str, global_scope: bool = False) -> Tuple[bool, str]:
        """写入本地或全局 Git 提交身份"""
        name, email = name.strip(), email.strip()
        if not name or not email:
            return False, t("identity_invalid")
        scope_args = ["--global"] if global_scope else []
        r1 = run_git(["config", *scope_args, "user.name", name], cwd=self.repo_path)
        r2 = run_git(["config", *scope_args, "user.email", email], cwd=self.repo_path)
        if r1.success and r2.success:
            return True, f"✅ {t('identity_saved', name=name, email=email)}"
        return False, f"❌ {r1.stderr or r2.stderr}"

    @staticmethod
    def is_pull_blocked_by_local_changes(err_text: str) -> bool:
        """判断拉取失败是否因本地未保存修改会覆盖冲突引起"""
        low = err_text.lower()
        return (
            "would be overwritten by merge" in low
            or "unstaged changes" in low
            or "commit your changes or stash them" in low
        )

    @staticmethod
    def is_checkout_blocked_by_local_changes(err_text: str) -> bool:
        """判断切换分支失败是否因本地未保存修改会被覆盖引起"""
        low = err_text.lower()
        return (
            "would be overwritten by checkout" in low
            or "commit your changes or stash them" in low
        )

    def _run_with_auto_locker(self, stash_note: str, action_label: str, action_fn) -> Tuple[bool, List[str]]:
        """共享 Auto-Locker 流水线：锁存本地改动 -> 执行操作 -> 恢复本地改动"""
        logs = [f"🔒 {t('pull_auto_locker_step_save')}"]
        before = run_git(["rev-parse", "--verify", "refs/stash"], cwd=self.repo_path).stdout
        ok_save, msg_save = self.stash_save(stash_note)
        logs.append(msg_save)
        if not ok_save:
            return False, logs
        saved = run_git(["rev-parse", "--verify", "refs/stash"], cwd=self.repo_path).stdout
        owned_stash = saved if saved and saved != before else None

        logs.append(f"⚡ {action_label}")
        ok_act, msg_act = action_fn()
        logs.append(msg_act)
        # Restore only the stash created by this operation, including on failure.
        if owned_stash:
            logs.append(f"🔓 {t('pull_auto_locker_step_pop')}")
            applied = run_git(["stash", "apply", "--index", owned_stash], cwd=self.repo_path)
            if not applied.success:
                logs.append(f"⚠️ {t('locker_restore_failed', ref=owned_stash, error=applied.output)}")
                return False, logs
            current = run_git(["rev-parse", "--verify", "refs/stash"], cwd=self.repo_path).stdout
            if current == owned_stash:
                dropped = run_git(["stash", "drop", "stash@{0}"], cwd=self.repo_path)
                if not dropped.success:
                    logs.append(t("locker_stash_retained", ref=owned_stash))
            else:
                logs.append(t("locker_stash_retained", ref=owned_stash))
        return ok_act, logs

    def auto_locker_pull(self) -> Tuple[bool, List[str]]:
        """自动储物柜拉取：锁存本地改动 -> 安全拉取 -> 恢复本地改动"""
        return self._run_with_auto_locker(
            "FoolGit Auto-Locker before pull",
            t("pull_auto_locker_step_pull"),
            self.safe_pull,
        )

    def auto_locker_switch(self, branch_name: str) -> Tuple[bool, List[str]]:
        """自动储物柜切分支：锁存本地改动 -> 切换分支 -> 恢复本地改动"""
        return self._run_with_auto_locker(
            f"FoolGit Auto-Locker before switch to {branch_name}",
            t("switch_auto_locker_step", branch=branch_name),
            lambda: self.switch_branch(branch_name),
        )

    def safe_pull(self) -> Tuple[bool, str]:
        """安全拉取最新代码并给出通俗多语言反馈"""
        info = self.get_info()
        branch = info["branch"]

        if not info["remote_url"]:
            return False, f"⚠️ {t('pull_no_remote')}"

        res = self._git(["pull", "origin", branch])
        if res.success:
            if "Already up to date" in res.stdout or "已经是最新" in res.stdout:
                return True, f"✅ {t('pull_up_to_date')}"
            return True, f"✅ {t('pull_success')}\n{res.stdout}"

        err_msg = res.stderr or res.stdout
        if "conflict" in err_msg.lower() or "冲突" in err_msg:
            return False, f"❌ {t('pull_conflict')}"
        if "couldn't find remote ref" in err_msg.lower():
            return False, f"⚠️ {t('pull_no_ref', branch=branch)}"
        diag = self.diagnose_remote_error(err_msg)
        base_msg = f"❌ {t('pull_error', error=err_msg)}"
        return False, base_msg + (f"\n💡 {diag}" if diag else "")

    def one_click_sync(self, custom_msg: Optional[str] = None, exclude_paths: Optional[List[str]] = None,
                       reviewed_paths: Optional[List[str]] = None) -> Tuple[bool, List[str]]:
        """
        一键同步核心流程 (Pull ➔ Add -A ➔ [可选排除] ➔ Commit ➔ Push)
        exclude_paths: 可选排除文件列表（git reset HEAD -- <path>，保留在工作区不提交）
        所有步骤日志纯净本地化
        """
        logs = []
        info = self.get_info()
        if not info["status_ok"]:
            return False, [t("sync_status_failed", error=info["status_error"])]
        if info["conflicts"] or info["branch"] in ("HEAD", "(detached)"):
            return False, [t("sync_blocked_state")]
        def has_unreviewed_changes(state):
            if reviewed_paths is None:
                return False
            paths = set(state["modified"] + state["untracked"] + state["staged"])
            return bool(paths - set(reviewed_paths))

        if has_unreviewed_changes(info):
            return False, [t("sync_review_changed")]
        branch = info["branch"]

        if not info["remote_url"]:
            logs.append(f"⚠️ {t('sync_step_no_remote')}")

        # 1. 安全 Pull（若被本地改动阻拦，自动启用 Auto-Locker 锁存拉取并恢复）
        if info["remote_url"]:
            logs.append(f"▸ {t('sync_step_pull')}")
            pull_ok, pull_msg = self.safe_pull()
            logs.append(pull_msg)
            if not pull_ok and "未建立" not in pull_msg and "does not exist" not in pull_msg:
                if self.is_pull_blocked_by_local_changes(pull_msg):
                    ok_auto, auto_logs = self.auto_locker_pull()
                    logs.extend(auto_logs)
                    if not ok_auto:
                        return False, logs
                else:
                    return False, logs

        info = self.get_info()
        if not info["status_ok"] or info["conflicts"] or info["branch"] in ("HEAD", "(detached)"):
            return False, logs + [t("sync_blocked_state")]
        if has_unreviewed_changes(info):
            return False, logs + [t("sync_review_changed")]

        # 2. 如果工作区是干净的，且没有超前提交，则无需操作
        if info["is_clean"] and info["ahead"] == 0:
            logs.append(f"✨ {t('sync_clean_nothing')}")
            return True, logs

        # 3. Add -A
        if not info["is_clean"]:
            logs.append(f"▸ {t('sync_step_add')}")
            add_res = run_git(["add", "-A"], cwd=self.repo_path)
            if not add_res.success:
                logs.append(f"❌ {t('sync_add_failed', error=add_res.stderr)}")
                return False, logs

            # Sprint C Task 2: 可选排除文件（reset HEAD -- <path>，若无 HEAD 则 rm --cached）
            cleaned_excludes = [ep for ep in (exclude_paths or []) if ep]
            if cleaned_excludes:
                has_head = run_git(["rev-parse", "--verify", "HEAD"], cwd=self.repo_path).success
                for ep in cleaned_excludes:
                    if has_head:
                        excluded = run_git(["--literal-pathspecs", "reset", "HEAD", "--", ep], cwd=self.repo_path)
                    else:
                        excluded = run_git(["--literal-pathspecs", "rm", "--cached", "-r", "--", ep], cwd=self.repo_path)
                    if not excluded.success:
                        return False, logs + [t("sync_exclude_failed", error=excluded.output)]
                logs.append(f"⚠️ {t('sync_excluded_files', files=', '.join(cleaned_excludes))}")

            # 4. Commit（智能摘要仅统计本次实际提交的文件，排除 exclude_paths）
            commit_text = (
                custom_msg.strip()
                if custom_msg and custom_msg.strip()
                else self.generate_smart_commit_msg(exclude_paths=cleaned_excludes or None)
            )
            staged_diff = run_git(["diff", "--cached", "--quiet"], cwd=self.repo_path)
            if staged_diff.code == 0:
                logs.append(t("sync_no_selected_changes"))
            elif staged_diff.code != 1:
                return False, logs + [t("sync_status_failed", error=staged_diff.output)]
            else:
                logs.append(f"▸ {t('sync_step_commit', msg=commit_text)}")
                commit_res = self._git(["commit", "-m", commit_text])
                if not commit_res.success:
                    logs.append(f"❌ {t('sync_commit_failed', error=commit_res.stderr or commit_res.stdout)}")
                    return False, logs
                logs.append(f"✅ {t('sync_commit_success')}")
        else:
            logs.append(f"▸ {t('sync_already_committed')}")

        # 5. Push
        if info["remote_url"]:
            logs.append(f"▸ {t('sync_step_push', branch=branch)}")
            push_res = self._git(["push", "-u", "origin", branch])
            if push_res.success:
                logs.append(f"🎉 {t('sync_push_success')}")
                return True, logs
            else:
                err_text = push_res.stderr or push_res.stdout
                if "rejected" in err_text:
                    logs.append(f"❌ {t('sync_push_rejected')}")
                else:
                    diag = self.diagnose_remote_error(err_text)
                    logs.append(f"❌ {t('sync_push_failed', error=err_text)}")
                    if diag:
                        logs.append(f"💡 {diag}")
                return False, logs
        else:
            logs.append(f"🎉 {t('sync_local_done')}")
            return True, logs

    def undo_action(self, mode: str, target: Optional[str] = None) -> Tuple[bool, str]:
        """通俗多语言后悔药体系"""
        if mode == "discard_all":
            has_head = run_git(["rev-parse", "--verify", "HEAD"], cwd=self.repo_path).success
            if has_head:
                res1 = run_git(["reset", "--hard", "HEAD"], cwd=self.repo_path)
                if not res1.success:
                    return False, f"❌ {res1.stderr or res1.stdout}"
            else:
                run_git(["rm", "-rf", "--cached", "--ignore-unmatch", "."], cwd=self.repo_path)
            res2 = run_git(["clean", "-fd"], cwd=self.repo_path)
            if res2.success:
                return True, f"✅ {t('discard_all_success')}"
            return False, f"❌ {res2.stderr or res2.stdout}"

        elif mode == "discard_file":
            if not target:
                return False, "Target file required."
            target_path = Path(self.repo_path) / target
            if target_path.exists():
                # 检测是否为未跟踪文件
                check = run_git(["ls-files", "--error-unmatch", target], cwd=self.repo_path)
                if not check.success:
                    try:
                        if target_path.is_file() or target_path.is_symlink():
                            target_path.unlink()
                        elif target_path.is_dir():
                            import shutil
                            shutil.rmtree(target_path)
                        return True, f"✅ {t('discard_file_success', target=target)}"
                    except Exception as e:
                        return False, f"❌ {str(e)}"

            # 已跟踪文件：先取消暂存再还原工作区
            run_git(["reset", "HEAD", "--", target], cwd=self.repo_path)
            res = run_git(["checkout", "HEAD", "--", target], cwd=self.repo_path)
            if res.success:
                return True, f"✅ {t('discard_file_success', target=target)}"
            return False, f"❌ {res.stderr or res.stdout}"

        elif mode == "uncommit":
            res = run_git(["reset", "--soft", "HEAD~1"], cwd=self.repo_path)
            if res.success:
                return True, f"✅ {t('uncommit_success')}"
            return False, f"❌ {t('uncommit_failed', error=res.stderr)}"

        return False, "Unknown undo action"

    def list_branches(self) -> List[Dict[str, Any]]:
        """获取所有本地分支及当前选中标记"""
        res = run_git(["branch", "--list"], cwd=self.repo_path)
        branches = []
        if res.success and res.stdout:
            for line in res.stdout.splitlines():
                line = line.strip()
                is_current = line.startswith("*")
                name = line.lstrip("* ").strip()
                branches.append({"name": name, "is_current": is_current})
        return branches

    def switch_branch(self, branch_name: str) -> Tuple[bool, str]:
        """切换到已有分支"""
        res = run_git(["checkout", branch_name], cwd=self.repo_path)
        if res.success:
            return True, f"✅ {t('switch_success', branch=branch_name)}"
        return False, f"❌ {res.stderr or res.stdout}"

    def create_and_switch_branch(self, new_branch_name: str) -> Tuple[bool, str]:
        """新建并切换到新分支"""
        new_branch_name = new_branch_name.strip()
        if not new_branch_name:
            return False, "Branch name cannot be empty."
        res = run_git(["checkout", "-b", new_branch_name], cwd=self.repo_path)
        if res.success:
            return True, f"🎉 {t('create_branch_success', branch=new_branch_name)}"
        return False, f"❌ {res.stderr or res.stdout}"

    def get_merge_preview(self, source_branch: str) -> Dict[str, Any]:
        """合并前预览：统计目标分支相对当前分支的待合入提交数与列表"""
        source_branch = source_branch.strip()
        target = self.get_info()["branch"]
        if not source_branch or source_branch == target:
            return {
                "ok": False, "source": source_branch, "target": target,
                "count": 0, "commits": [], "error": t("merge_same_branch"),
            }
        res = run_git(["log", f"HEAD..{source_branch}", "--oneline"], cwd=self.repo_path)
        if not res.success:
            return {
                "ok": False, "source": source_branch, "target": target,
                "count": 0, "commits": [], "error": res.stderr or res.stdout,
            }
        commits = res.stdout.splitlines() if res.stdout else []
        return {
            "ok": True, "source": source_branch, "target": target,
            "count": len(commits), "commits": commits[:10], "error": "",
        }

    def merge_branch(self, source_branch: str) -> Tuple[bool, str]:
        """安全合并指定分支到当前分支（冲突时引导进入冲突急救）"""
        source_branch = source_branch.strip()
        target = self.get_info()["branch"]
        if not source_branch or source_branch == target:
            return False, f"⚠️ {t('merge_same_branch')}"
        res = run_git(["merge", "--no-edit", source_branch], cwd=self.repo_path)
        if res.success:
            return True, f"🎉 {t('merge_ok', source=source_branch, target=target)}"
        err = res.stderr or res.stdout
        if "conflict" in err.lower() or "冲突" in err or self.get_conflict_files():
            return False, f"🚑 {t('merge_conflict_hint', source=source_branch)}"
        return False, f"❌ {t('merge_fail', error=err)}"

    def stash_save(self, note: str = "") -> Tuple[bool, str]:
        """把当前未完成的代码存入暂存箱"""
        now = datetime.now().strftime("%H:%M:%S")
        msg = f"FoolGit: {note.strip() if note else now}"
        res = run_git(["stash", "save", "-u", msg], cwd=self.repo_path)
        if res.success:
            if "No local changes to save" in res.stdout:
                return True, f"✨ {t('stash_clean_nothing')}"
            return True, f"📦 {t('stash_saved')}"
        return False, f"❌ {res.stderr}"

    def stash_pop(self) -> Tuple[bool, str]:
        """从暂存箱取回上一次保存的代码"""
        res = run_git(["stash", "pop"], cwd=self.repo_path)
        if res.success:
            return True, f"📂 {t('stash_popped')}"
        if "No stash entries found" in (res.stderr or res.stdout):
            return False, f"⚠️ {t('stash_empty')}"
        return False, f"❌ {res.stderr or res.stdout}"

    def list_stashes(self) -> List[Dict[str, str]]:
        """列出所有暂存条目（索引 + 描述）"""
        res = run_git(["stash", "list", "--pretty=format:%gd|%s"], cwd=self.repo_path)
        stashes = []
        if res.success and res.stdout:
            for line in res.stdout.splitlines():
                if "|" in line:
                    ref, desc = line.split("|", 1)
                    stashes.append({"ref": ref.strip(), "desc": desc.strip()})
                else:
                    stashes.append({"ref": line.strip(), "desc": line.strip()})
        return stashes

    def stash_apply(self, index: int = 0) -> Tuple[bool, str]:
        """应用指定索引的暂存条目（不删除）"""
        ref = f"stash@{{{index}}}"
        res = run_git(["stash", "apply", ref], cwd=self.repo_path)
        if res.success:
            return True, f"📂 {t('stash_applied', ref=ref)}"
        return False, f"❌ {res.stderr or res.stdout}"

    def stash_drop(self, index: int = 0) -> Tuple[bool, str]:
        """删除指定索引的暂存条目"""
        ref = f"stash@{{{index}}}"
        res = run_git(["stash", "drop", ref], cwd=self.repo_path)
        if res.success:
            return True, f"🗑️ {t('stash_dropped', ref=ref)}"
        return False, f"❌ {res.stderr or res.stdout}"

    def get_stash_diff(self, index: int = 0, color: bool = True) -> str:
        """偷看储物柜里某条暂存具体存了哪些改动"""
        ref = f"stash@{{{index}}}"
        cmd = ["stash", "show", "-p"]
        if color:
            cmd.append("--color=always")
        cmd.append(ref)
        res = run_git(cmd, cwd=self.repo_path)
        return res.stdout if res.success else (res.stderr or "")

    def amend_commit_message(self, new_msg: str) -> Tuple[bool, str]:
        """修改上一次提交的说明（amend）"""
        new_msg = new_msg.strip()
        if not new_msg:
            return False, t("amend_empty_msg")
        res = run_git(["commit", "--amend", "-m", new_msg], cwd=self.repo_path)
        if res.success:
            return True, f"✅ {t('amend_success', msg=new_msg)}"
        return False, f"❌ {res.stderr or res.stdout}"

    def get_conflict_files(self) -> List[str]:
        """获取当前 merge 冲突文件列表"""
        res = run_git(["diff", "--name-only", "--diff-filter=U"], cwd=self.repo_path)
        if res.success and res.stdout:
            return [f.strip() for f in res.stdout.splitlines() if f.strip()]
        return []

    def abort_merge(self) -> Tuple[bool, str]:
        """中止当前 merge，恢复到 merge 前状态"""
        res = run_git(["merge", "--abort"], cwd=self.repo_path)
        if res.success:
            return True, f"✅ {t('merge_abort_success')}"
        return False, f"❌ {res.stderr or res.stdout}"

    def resolve_conflict(self, file_path: str, strategy: str = "ours") -> Tuple[bool, str]:
        """用通俗策略解决单文件冲突: 'ours' (保留本地) 或 'theirs' (使用远端)"""
        if strategy not in ("ours", "theirs"):
            return False, "Invalid conflict resolution strategy."
        flag = "--ours" if strategy == "ours" else "--theirs"
        res = run_git(["checkout", flag, "--", file_path], cwd=self.repo_path)
        if not res.success:
            return False, f"❌ {res.stderr or res.stdout}"
        add_res = run_git(["add", "--", file_path], cwd=self.repo_path)
        if add_res.success:
            key = "conflict_resolved_ours" if strategy == "ours" else "conflict_resolved_theirs"
            return True, f"✅ {t(key, file=file_path)}"
        return False, f"❌ {add_res.stderr or add_res.stdout}"

    def generate_smart_commit_msg(self, exclude_paths: Optional[List[str]] = None) -> str:
        """根据当前改动文件类型、目录作用域与变更性质自动生成语义化提交说明"""
        info = self.get_info()
        excl = {ep for ep in (exclude_paths or []) if ep}
        changed = [
            p for p in dict.fromkeys(info["staged"] + info["modified"] + info["untracked"])
            if p not in excl
        ]
        if not changed:
            return f"update: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"

        def _is_doc(p: str) -> bool:
            low = p.lower()
            name = Path(p).name.lower()
            return (
                low.endswith((".md", ".rst", ".txt"))
                or low.startswith("docs/")
                or name.startswith(("readme", "license", "changelog"))
            )

        def _is_test(p: str) -> bool:
            low = p.lower()
            name = Path(p).name.lower()
            return (
                low.startswith(("tests/", "test/"))
                or "/tests/" in low
                or name.startswith("test_")
                or name.endswith(("_test.py", ".test.js", ".test.ts", ".spec.js", ".spec.ts"))
            )

        def _is_chore(p: str) -> bool:
            low = p.lower()
            name = Path(p).name.lower()
            return (
                name in {"makefile", "pyproject.toml", "setup.py", "package.json", "requirements.txt", ".gitignore", "foolgit.spec"}
                or low.startswith((".github/", "scripts/"))
                or low.endswith((".yml", ".yaml", ".toml", ".json", ".sh", ".bat"))
            )

        mod_kept = [p for p in info["modified"] if p not in excl]
        untracked_kept = [p for p in info["untracked"] if p not in excl]

        if all(_is_doc(p) for p in changed):
            kind = "docs"
        elif all(_is_test(p) for p in changed):
            kind = "test"
        elif all(_is_chore(p) for p in changed):
            kind = "chore"
        elif not mod_kept and untracked_kept and not any(Path(p).name.startswith(".") for p in changed):
            kind = "feat"
        else:
            parents = {Path(p).parts[0] for p in changed if len(Path(p).parts) > 1}
            if len(parents) == 1:
                scope = next(iter(parents))
                kind = f"update({scope})"
            else:
                kind = "update"

        names = [Path(p).name for p in changed[:2]]
        suffix = f", +{len(changed) - 2}" if len(changed) > 2 else ""
        return f"{kind}: {len(changed)} file(s) ({', '.join(names)}{suffix})"

    def check_sync_risks(self, large_mb: int = 10, exclude_paths: Optional[List[str]] = None) -> Dict[str, Any]:
        """同步前安全巡检：检测游离 HEAD、超大文件与敏感文件（自动忽略 exclude_paths）"""
        info = self.get_info()
        excl = {ep for ep in (exclude_paths or []) if ep}
        detached_head = info["branch"] in ("HEAD", "(detached)")
        changed = [
            p for p in dict.fromkeys(info["modified"] + info["untracked"] + info["staged"])
            if p not in excl
        ]
        large_files: List[Tuple[str, float]] = []
        sensitive_files: List[str] = []
        sensitive_names = {".env", ".ds_store", "id_rsa", "id_ed25519"}
        sensitive_exts = {".pem", ".key", ".p12", ".pfx"}
        threshold = large_mb * 1024 * 1024

        for rel in changed:
            full = Path(self.repo_path) / rel
            if not full.exists() or not full.is_file():
                continue
            fname_lower = full.name.lower()
            if fname_lower in sensitive_names or fname_lower.startswith(".env.") or full.suffix.lower() in sensitive_exts:
                sensitive_files.append(rel)
            try:
                size = full.stat().st_size
                if size >= threshold:
                    large_files.append((rel, round(size / (1024 * 1024), 1)))
            except OSError:
                pass

        return {
            "detached_head": detached_head,
            "large_files": large_files,
            "sensitive_files": sensitive_files,
            "has_risk": detached_head or bool(large_files) or bool(sensitive_files),
        }

    @staticmethod
    def format_risk_lines(risks: Dict[str, Any]) -> List[str]:
        """将风险体检结果格式化为统一的双语提示行（CLI 与 GUI 共用）"""
        lines: List[str] = []
        if risks.get("detached_head"):
            lines.append("• " + t("risk_detached_head"))
        if risks.get("sensitive_files"):
            lines.append("• " + t("risk_sensitive_files") + " " + ", ".join(risks["sensitive_files"]))
        if risks.get("large_files"):
            lf_str = ", ".join(f"{name} ({mb}MB)" for name, mb in risks["large_files"])
            lines.append("• " + t("risk_large_files") + " " + lf_str)
        return lines

    GITIGNORE_TEMPLATES: Dict[str, List[str]] = {
        "python": ["__pycache__/", "*.py[cod]", ".venv/", "venv/", ".pytest_cache/", "dist/", "build/", "*.egg-info/"],
        "node": ["node_modules/", "dist/", "build/", ".next/", "*.log", ".DS_Store"],
        "macos": [".DS_Store", ".AppleDouble", ".LSOverride", "._*", ".idea/", ".vscode/"],
        "secrets": [".env", ".env.*", "*.pem", "*.key", "*.p12", "secrets.json"],
    }

    def apply_gitignore_template(self, template_id: str) -> Tuple[bool, str]:
        """幂等追加常用 .gitignore 模板规则（自动去重，不重复写入）"""
        rules = self.GITIGNORE_TEMPLATES.get(template_id)
        if not rules:
            return False, t("gitignore_tpl_unknown", name=template_id)

        path = Path(self.repo_path) / ".gitignore"
        existing = set()
        content = ""
        if path.exists():
            content = path.read_text(encoding="utf-8", errors="replace")
            existing = {line.strip() for line in content.splitlines() if line.strip()}

        missing = [r for r in rules if r not in existing]
        if not missing:
            return True, t("gitignore_tpl_already", name=template_id)

        sep = "\n" if content and not content.endswith("\n") else ""
        block = f"# FoolGit ({template_id})\n" + "\n".join(missing) + "\n"
        path.write_text(content + sep + block, encoding="utf-8")
        return True, t("gitignore_tpl_added", name=template_id, count=len(missing))

    def get_gitignore_content(self) -> str:
        """读取仓库根目录的 .gitignore 文件内容"""
        path = Path(self.repo_path) / ".gitignore"
        if path.exists():
            try:
                return path.read_text(encoding="utf-8", errors="replace")
            except Exception as e:
                return str(e)
        return ""

    def append_to_gitignore(self, pattern: str) -> Tuple[bool, str]:
        """追加一行 pattern 到 .gitignore（若不存在则创建）"""
        pattern = pattern.strip()
        if not pattern:
            return False, t("gitignore_empty_pattern")
        path = Path(self.repo_path) / ".gitignore"
        try:
            existing = path.read_text(encoding="utf-8") if path.exists() else ""
            if pattern in existing.splitlines():
                return True, f"ℹ️ {t('gitignore_already_exists', pattern=pattern)}"
            with open(path, "a", encoding="utf-8") as f:
                if existing and not existing.endswith("\n"):
                    f.write("\n")
                f.write(pattern + "\n")
            return True, f"✅ {t('gitignore_added', pattern=pattern)}"
        except Exception as e:
            return False, f"❌ {str(e)}"

    @staticmethod
    def parse_history_query(raw_query: str) -> Tuple[str, Optional[str]]:
        """解析时光机查询串：支持 '@文件名 [关键词]' 或纯关键词"""
        s = raw_query.strip()
        if s.startswith("@") and len(s) > 1:
            parts = s[1:].split(None, 1)
            fpath = parts[0].strip()
            kw = parts[1].strip() if len(parts) > 1 else ""
            return kw, (fpath or None)
        return s, None

    def get_recent_history(self, count: int = 10, file_path: Optional[str] = None) -> List[str]:
        """获取最近简明提交流水线（含分支/标签装饰，可选按文件过滤）"""
        cmd = ["log", f"-n{count}", "--pretty=format:%h|%an|%ar|%s|%d"]
        if file_path and file_path.strip():
            cmd.extend(["--", file_path.strip()])
        res = run_git(cmd, cwd=self.repo_path)
        if res.success and res.stdout:
            return res.stdout.splitlines()
        return []

    def search_history(self, query: str = "", count: int = 25, file_path: Optional[str] = None) -> List[str]:
        """按提交说明/作者/哈希或指定文件路径搜索历史快照"""
        q = query.strip()
        fp = file_path.strip() if file_path and file_path.strip() else None
        if not q:
            return self.get_recent_history(count, file_path=fp)

        # 先按提交说明搜索（忽略大小写）
        fmt = "--pretty=format:%h|%an|%ar|%s|%d"
        cmd = ["log", f"-n{count}", "--grep", q, "-i", fmt]
        if fp:
            cmd.extend(["--", fp])
        res = run_git(cmd, cwd=self.repo_path)
        if res.success and res.stdout:
            return res.stdout.splitlines()

        # 回退：按作者或哈希前缀过滤最近 100 条提交
        low = q.lower()
        recent = self.get_recent_history(100, file_path=fp)
        return [
            line for line in recent
            if low in line.lower()
        ][:count]

    def get_diff_stat(self) -> str:
        """获取简明改动差异统计"""
        res = run_git(["diff", "--stat"], cwd=self.repo_path)
        return res.stdout if res.success else ""

    def delete_branch(self, branch_name: str, force: bool = False) -> Tuple[bool, str]:
        """删除指定本地分支"""
        info = self.get_info()
        if branch_name == info["branch"]:
            return False, f"⚠️ {t('branch_cannot_delete_current', branch=branch_name)}"
        flag = "-D" if force else "-d"
        res = run_git(["branch", flag, branch_name], cwd=self.repo_path)
        if res.success:
            return True, f"✅ {t('branch_delete_success', branch=branch_name)}"
        return False, f"❌ {t('branch_delete_failed', error=res.stderr or res.stdout)}"

    def clean_preview(self) -> List[str]:
        """预览将被清理的未跟踪文件或文件夹"""
        res = run_git(["clean", "-nd"], cwd=self.repo_path)
        items = []
        if res.success and res.stdout:
            for line in res.stdout.splitlines():
                line = line.strip()
                if not line:
                    continue
                if "Would remove " in line:
                    items.append(line.split("Would remove ", 1)[1].strip())
                elif "remove " in line:
                    items.append(line.split("remove ", 1)[1].strip())
                else:
                    items.append(line)
        return items

    def clean_execute(self) -> Tuple[bool, str]:
        """彻底清理所有未跟踪的文件与目录"""
        res = run_git(["clean", "-fd"], cwd=self.repo_path)
        if res.success:
            return True, f"✅ {t('clean_success')}"
        return False, f"❌ {res.stderr or res.stdout}"

    def list_tags(self) -> List[str]:
        """获取所有版本标签列表（按创建时间倒序）"""
        res = run_git(["tag", "-l", "--sort=-creatordate"], cwd=self.repo_path)
        if res.success and res.stdout:
            return [line.strip() for line in res.stdout.splitlines() if line.strip()]
        return []

    def create_tag(self, name: str, msg: str = "", push: bool = False) -> Tuple[bool, str]:
        """创建新版本标签（可选推送远端）"""
        name = name.strip()
        if not name:
            return False, "Tag name cannot be empty."
        msg_text = msg.strip() if msg and msg.strip() else name
        res = run_git(["tag", "-a", name, "-m", msg_text], cwd=self.repo_path)
        if not res.success:
            return False, f"❌ {res.stderr or res.stdout}"
        if push:
            pres = run_git(["push", "origin", name], cwd=self.repo_path)
            if not pres.success:
                return True, f"✅ {t('tag_created', tag=name)}\n⚠️ {t('tag_push_all_failed', error=pres.stderr or pres.stdout)}"
            return True, f"🎉 {t('tag_created', tag=name)} & {t('tag_pushed', tag=name)}"
        return True, f"✅ {t('tag_created', tag=name)}"

    def delete_tag(self, name: str, remote: bool = False) -> Tuple[bool, str]:
        """删除本地标签（可选同时从远端删除）"""
        name = name.strip()
        if not name:
            return False, "Tag name cannot be empty."
        res = run_git(["tag", "-d", name], cwd=self.repo_path)
        if not res.success:
            return False, f"❌ {res.stderr or res.stdout}"
        if remote:
            pres = run_git(["push", "origin", "--delete", name], cwd=self.repo_path)
            if not pres.success:
                return True, f"✅ {t('tag_deleted', tag=name)}\n⚠️ Remote delete failed: {pres.stderr or pres.stdout}"
        return True, f"✅ {t('tag_deleted', tag=name)}"

    def push_all_tags(self) -> Tuple[bool, str]:
        """一键推送所有本地标签到远端"""
        res = run_git(["push", "origin", "--tags"], cwd=self.repo_path)
        if res.success:
            return True, f"🎉 {t('tag_push_all_success')}"
        return False, f"❌ {t('tag_push_all_failed', error=res.stderr or res.stdout)}"

    def list_remotes(self) -> List[Dict[str, str]]:
        """获取所有已配置的远程仓库信息"""
        res = run_git(["remote", "-v"], cwd=self.repo_path)
        remotes = []
        if res.success and res.stdout:
            for line in res.stdout.splitlines():
                parts = line.strip().split()
                if len(parts) >= 3:
                    remotes.append({
                        "name": parts[0],
                        "url": parts[1],
                        "type": parts[2].strip("()")
                    })
        return remotes

    def set_remote_origin(self, url: str) -> Tuple[bool, str]:
        """设置或更新 origin 远程仓库地址"""
        url = url.strip()
        if not url:
            return False, "Remote URL cannot be empty."
        remotes_res = run_git(["remote"], cwd=self.repo_path)
        has_origin = "origin" in remotes_res.stdout.split()
        if has_origin:
            res = run_git(["remote", "set-url", "origin", url], cwd=self.repo_path)
        else:
            res = run_git(["remote", "add", "origin", url], cwd=self.repo_path)

        if res.success:
            self._cached_remote_url = url
            return True, f"✅ {t('remote_set_success', url=url)}"
        return False, f"❌ {res.stderr or res.stdout}"

    def test_remote_connection(self) -> Tuple[bool, str]:
        """轻量探测远端网络连通性与读写鉴权"""
        info = self.get_info()
        if not info["remote_url"]:
            return False, f"⚠️ {t('pull_no_remote')}"
        res = self._git(["ls-remote", "--exit-code", "-h", "origin"])
        if res.success:
            return True, f"✅ {t('remote_test_success')}"
        err_text = res.stderr or res.stdout
        diag = self.diagnose_remote_error(err_text)
        msg = f"❌ {t('remote_test_failed', error=err_text)}"
        if diag:
            msg += f"\n💡 {diag}"
        return False, msg

    def get_diff(self, staged: bool = False, file_path: Optional[str] = None, color: bool = False) -> str:
        """获取工作区或暂存区的代码修改差异 (diff)，支持新创建未跟踪文件预览"""
        cmd = ["--literal-pathspecs", "diff"] if file_path else ["diff"]
        if color:
            cmd.append("--color=always")
        if staged:
            cmd.append("--staged")
        if file_path:
            cmd.extend(["--", file_path])
        res = run_git(cmd, cwd=self.repo_path)
        if res.success and res.stdout:
            return res.stdout

        # 若指定了单文件且 git diff 为空，检查是否为新增未跟踪文件
        if file_path and not staged:
            info = self.get_info()
            if file_path in info.get("untracked", []):
                target = Path(self.repo_path) / file_path
                if target.is_file():
                    try:
                        raw_bytes = target.read_bytes()
                    except OSError:
                        return ""
                    if b"\x00" in raw_bytes[:4096]:
                        return t("diff_binary_file")
                    lines = raw_bytes.decode("utf-8", errors="replace").splitlines()[:200]
                    header = [f"--- /dev/null", f"+++ b/{file_path}", f"@@ -0,0 +1,{len(lines)} @@"]
                    if color:
                        body = [f"\033[32m+{ln}\033[0m" for ln in lines]
                    else:
                        body = [f"+{ln}" for ln in lines]
                    return "\n".join(header + body)
        return ""

    def get_commit_detail(self, commit_hash: str) -> str:
        """获取具体某次提交的详细改动与元数据"""
        res = run_git(["show", "--stat", "-p", commit_hash.strip()], cwd=self.repo_path)
        return res.stdout if res.success else res.stderr

    def diff_against_commit(self, commit_hash: str, color: bool = True) -> str:
        """对比历史某次快照与当前工作区文件夹的差异"""
        cmd = ["diff"]
        if color:
            cmd.append("--color=always")
        cmd.append(commit_hash.strip())
        res = run_git(cmd, cwd=self.repo_path)
        return res.stdout if res.success else (res.stderr or "")

    def get_sync_preview(self) -> str:
        """生成同步前的一句话动作预览，让用户心里有底"""
        info = self.get_info()
        branch = info["branch"]
        has_remote = bool(info["remote_url"])
        changes = info["total_changes"]
        ahead = info["ahead"]

        if info["is_clean"] and ahead == 0 and info["behind"] == 0:
            return t("sync_preview_clean")

        steps = []
        if has_remote:
            steps.append(t("sync_preview_pull", branch=branch))
        if changes > 0:
            steps.append(t("sync_preview_commit", count=changes))
        if has_remote and (changes > 0 or ahead > 0):
            steps.append(t("sync_preview_push", branch=branch))
        elif not has_remote and changes > 0:
            steps.append(t("sync_preview_local_only"))

        if not steps:
            return t("sync_preview_clean")
        return " → ".join(steps)

    def fetch_remote_status(self) -> Tuple[bool, int]:
        """后台轻量探测远端更新数量（不修改工作区）"""
        info = self.get_info()
        if not info["remote_url"]:
            return False, 0
        res = self._git(["fetch", "origin", "--quiet"])
        if not res.success:
            return False, 0
        updated = self.get_info()
        return True, updated["behind"]

    def revert_commit(self, commit_hash: str) -> Tuple[bool, str]:
        """安全回退指定提交（生成反向新提交，不抹除历史）"""
        commit_hash = commit_hash.strip()
        if not commit_hash:
            return False, "Commit hash required."
        res = run_git(["revert", "--no-edit", commit_hash], cwd=self.repo_path)
        if res.success:
            return True, f"✅ {t('time_machine_revert_ok', commit=commit_hash)}"
        # 若 revert 产生冲突，自动中止保持工作区干净
        run_git(["revert", "--abort"], cwd=self.repo_path)
        return False, f"❌ {t('time_machine_revert_fail', error=res.stderr or res.stdout)}"

    def create_branch_at_commit(self, commit_hash: str, branch_name: str) -> Tuple[bool, str]:
        """基于历史某次提交创建并切换到新分支（安全时光机副本）"""
        commit_hash = commit_hash.strip()
        branch_name = branch_name.strip()
        if not commit_hash or not branch_name:
            return False, "Commit hash and branch name are required."
        res = run_git(["checkout", "-b", branch_name, commit_hash], cwd=self.repo_path)
        if res.success:
            return True, f"🎉 {t('time_machine_branch_ok', branch=branch_name, commit=commit_hash)}"
        return False, f"❌ {res.stderr or res.stdout}"

    def get_discardable_files(self) -> List[Dict[str, str]]:
        """获取所有可丢弃改动的文件清单及状态 (用于序号选择丢弃)"""
        info = self.get_info()
        files = []
        seen = set()
        for f in info["modified"]:
            if f not in seen:
                files.append({"path": f, "status": "M"})
                seen.add(f)
        for f in info["staged"]:
            if f not in seen:
                files.append({"path": f, "status": "A"})
                seen.add(f)
        for f in info["untracked"]:
            if f not in seen:
                files.append({"path": f, "status": "?"})
                seen.add(f)
        return files

    # ─────────────────────────────────────────────────────────────
    # Sprint C Task 3: 鉴权失败人话诊断助手
    # ─────────────────────────────────────────────────────────────

    def diagnose_remote_error(self, err_text: str) -> Optional[str]:
        """根据 git 命令 stderr 识别鉴权/网络错误并返回人话建议（全双语 t()）"""
        if not err_text:
            return None
        low = err_text.lower()
        if "permission denied (publickey)" in low or "publickey" in low:
            return t("diag_ssh_key")
        if any(k in low for k in (
            "could not read username", "could not read password",
            "terminal prompts disabled", "authentication failed",
            "401", "403", "credential"
        )):
            return t("diag_https_token")
        if any(k in low for k in ("could not resolve host", "timed out", "connection refused", "unable to access")):
            return t("diag_network")
        return None

    # ─────────────────────────────────────────────────────────────
    # Sprint C Task 4: Reflog 紧急找回保险箱
    # ─────────────────────────────────────────────────────────────

    def list_recovery_points(self, limit: int = 8) -> List[Dict[str, str]]:
        """解析 git reflog，返回最近 N 个可恢复节点（哈希/引用/描述/时间）"""
        res = run_git(
            ["reflog", f"-n{limit}", "--date=relative",
             "--pretty=format:%h|%gd|%gs|%cr"],
            cwd=self.repo_path
        )
        points = []
        if res.success and res.stdout:
            for line in res.stdout.splitlines():
                parts = line.split("|", 3)
                if len(parts) == 4:
                    points.append({
                        "hash": parts[0],
                        "ref": parts[1],
                        "action": parts[2],
                        "when": parts[3],
                    })
        return points

    def recover_from_reflog(self, ref_hash: str, new_branch: str) -> Tuple[bool, str]:
        """基于 reflog 哈希拉出新分支（安全找回，不改变当前工作区）"""
        ref_hash = ref_hash.strip()
        new_branch = new_branch.strip()
        if not ref_hash or not new_branch:
            return False, t("recover_bad_args")
        return self.create_branch_at_commit(ref_hash, new_branch)

    def run_doctor(self, check_remote: bool = True) -> List[Dict[str, str]]:
        """仓库一键健康体检（署名 / 游离分支 / .gitignore / 同步风险 / 远端连通性）"""
        checks: List[Dict[str, str]] = []

        # 1. Git identity
        has_id, name, email = self.check_git_identity()
        if has_id:
            checks.append({"status": "ok", "label": t("doctor_id_ok", name=name, email=email)})
        else:
            checks.append({"status": "fail", "label": t("doctor_id_missing")})

        # 2. Branch / Detached HEAD / Conflicts
        info = self.get_info()
        risks = self.check_sync_risks()
        if risks["detached_head"]:
            checks.append({"status": "warn", "label": t("risk_detached_head")})
        elif info["conflicts"]:
            checks.append({"status": "fail", "label": t("conflict_banner_cli", count=len(info["conflicts"]))})
        else:
            checks.append({"status": "ok", "label": t("doctor_branch_ok", branch=info["branch"])})

        # 3. .gitignore presence
        if (Path(self.repo_path) / ".gitignore").exists():
            checks.append({"status": "ok", "label": t("doctor_gitignore_ok")})
        else:
            checks.append({"status": "warn", "label": t("doctor_gitignore_missing")})

        # 4. Sync risks (sensitive / large files)
        if risks["sensitive_files"] or risks["large_files"]:
            for line in self.format_risk_lines(risks):
                checks.append({"status": "warn", "label": line.lstrip("• ")})
        else:
            checks.append({"status": "ok", "label": t("doctor_risks_ok")})

        # 5. Remote connectivity (optional)
        if check_remote:
            if not info["remote_url"]:
                checks.append({"status": "warn", "label": t("sync_step_no_remote")})
            else:
                ok_conn, conn_msg = self.test_remote_connection()
                checks.append({"status": "ok" if ok_conn else "fail", "label": conn_msg})

        return checks

    # ─────────────────────────────────────────────────────────────
    # Sprint G: 跨分支借用提交 (Cherry-Pick 零黑话封装)
    # ─────────────────────────────────────────────────────────────

    def list_other_branch_commits(self, branch_name: str, limit: int = 10) -> List[Dict[str, str]]:
        """列出目标分支相对于当前 HEAD 多出的最近 N 条提交"""
        branch_name = branch_name.strip()
        if not branch_name:
            return []
        res = run_git(
            ["log", f"HEAD..{branch_name}", f"-n{limit}", "--pretty=format:%h|%an|%cr|%s"],
            cwd=self.repo_path
        )
        commits: List[Dict[str, str]] = []
        if res.success and res.stdout:
            for line in res.stdout.splitlines():
                parts = line.split("|", 3)
                if len(parts) == 4:
                    commits.append({
                        "hash": parts[0],
                        "author": parts[1],
                        "when": parts[2],
                        "msg": parts[3],
                    })
        return commits

    def cherry_pick_commit(self, commit_hash: str) -> Tuple[bool, str]:
        """将另一分支的某次提交安全复制到当前分支"""
        commit_hash = commit_hash.strip()
        if not commit_hash:
            return False, t("recover_bad_args")
        res = run_git(["cherry-pick", commit_hash], cwd=self.repo_path)
        if res.success:
            return True, t("borrow_commit_ok", hash=commit_hash)
        err = res.stderr or res.stdout
        if "conflict" in err.lower() or "冲突" in err:
            return False, t("borrow_commit_conflict", hash=commit_hash)
        return False, t("borrow_commit_fail", error=err)


# 多仓库扫描时跳过的高噪音目录（极速剪枝 Sprint C Task 1）
_SCAN_SKIP_DIRS = {
    "node_modules", ".venv", "venv", "env",
    "__pycache__", "build", "dist", ".dist",
    ".pytest_cache", ".mypy_cache", ".ruff_cache",
    "target",          # Rust / Maven
    ".idea", ".vscode",
    ".tox", "eggs", ".eggs",
    "coverage", "htmlcov",
    ".terraform",
}


def scan_multi_repos(base_dir: str = ".", max_depth: int = 3) -> List[Dict[str, Any]]:
    """递归扫描子目录下所有的 Git 仓库并获取其健康状态（已跳过 node_modules/.venv 等噪音目录）"""
    base_path = Path(base_dir).resolve()
    repo_dirs = []

    if (base_path / ".git").is_dir():
        repo_dirs.append(base_path)

    for root, dirs, _ in os.walk(base_path):
        rel_depth = len(Path(root).relative_to(base_path).parts)
        if rel_depth >= max_depth:
            dirs.clear()
            continue
        # 就地剪枝：跳过无意义的高噪音目录，避免递归深入
        dirs[:] = [d for d in dirs if d not in _SCAN_SKIP_DIRS and not d.startswith(".")]
        if ".git" in [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))]:
            # 重新检查（os.walk dirs 已过滤 ".git"，直接用 os.listdir 查）
            pass
        for d in list(dirs):
            full_child = Path(root) / d
            if (full_child / ".git").is_dir():
                repo_dirs.append(full_child)
                dirs.remove(d)  # 找到 git 仓库后不继续向更深层探测

    seen = set()
    unique_dirs: List[str] = []
    for rdir in repo_dirs:
        str_path = str(rdir)
        if str_path not in seen:
            seen.add(str_path)
            unique_dirs.append(str_path)

    if not unique_dirs:
        return []

    from concurrent.futures import ThreadPoolExecutor

    def _inspect_one(repo_str: str) -> Optional[Dict[str, Any]]:
        try:
            return GitEngine(repo_str).get_info()
        except Exception:
            return None

    workers = min(8, len(unique_dirs))
    results: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for info in pool.map(_inspect_one, unique_dirs):
            if info is not None:
                results.append(info)
    return results
