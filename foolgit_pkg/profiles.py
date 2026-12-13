"""
FoolGit 多用户/多账号上下文隔离系统 (Mode A: Context-Isolated Profiles)
包含四大核心模块：
1. UserContext: 不可变运行时身份上下文（显式注入 Git 作者与 SSH 密钥隔离参数）
2. CredentialVault: 敏感凭据隔离层（macOS Keychain 命名空间 foolgit:token:{profile_id}，绝不落盘明文）
3. ProfileStore: 主索引 + 独立子配置文件存储（~/.foolgit/profiles/<id>.json），支持旧版平滑迁移
4. ContextResolver: 责任链上下文解析引擎（显式参数 > 仓库局部绑定 > 路径规则匹配 > 全局默认）
"""

import fnmatch
import json
import os
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class UserContext:
    """不可变运行时账号上下文，贯穿单次仓库操作生命周期"""
    profile_id: str
    display_name: str
    git_name: str
    git_email: str
    ssh_key_path: str = ""
    https_username: str = ""
    source: str = "default"

    def build_git_env(self) -> Dict[str, str]:
        """构造严格隔离的 Git 环境变量（显式身份 + IdentitiesOnly=yes 阻断 ssh-agent 串号）"""
        env: Dict[str, str] = {}
        if self.git_name:
            env["GIT_AUTHOR_NAME"] = self.git_name
            env["GIT_COMMITTER_NAME"] = self.git_name
        if self.git_email:
            env["GIT_AUTHOR_EMAIL"] = self.git_email
            env["GIT_COMMITTER_EMAIL"] = self.git_email
        if self.ssh_key_path:
            expanded = os.path.expanduser(self.ssh_key_path.strip())
            if expanded:
                env["GIT_SSH_COMMAND"] = f"ssh -i {shlex.quote(expanded)} -o IdentitiesOnly=yes"
        return env


class CredentialVault:
    """敏感凭据隔离层：优先接入 macOS Keychain（命名空间 foolgit:token:{profile_id}）"""

    @staticmethod
    def _service_name(profile_id: str) -> str:
        return f"foolgit:token:{profile_id}"

    @classmethod
    def set_token(cls, profile_id: str, account: str, token: str) -> bool:
        if sys.platform != "darwin" or not token:
            return False
        try:
            res = subprocess.run(
                [
                    "/usr/bin/security", "add-generic-password",
                    "-U", "-s", cls._service_name(profile_id),
                    "-a", account or profile_id,
                    "-w", token,
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return res.returncode == 0
        except Exception:
            return False

    @classmethod
    def get_token(cls, profile_id: str) -> str:
        if sys.platform != "darwin":
            return ""
        try:
            res = subprocess.run(
                [
                    "/usr/bin/security", "find-generic-password",
                    "-s", cls._service_name(profile_id), "-w",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return res.stdout.strip() if res.returncode == 0 else ""
        except Exception:
            return ""

    @classmethod
    def delete_token(cls, profile_id: str) -> bool:
        if sys.platform != "darwin":
            return False
        try:
            res = subprocess.run(
                [
                    "/usr/bin/security", "delete-generic-password",
                    "-s", cls._service_name(profile_id),
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return res.returncode == 0
        except Exception:
            return False


class ProfileStore:
    """独立子配置文件存储层（~/.foolgit/profiles/<profile_id>.json）"""

    def __init__(self, config_dir: Path):
        self.profiles_dir = config_dir / "profiles"

    def _profile_path(self, profile_id: str) -> Path:
        safe_id = "".join(ch for ch in profile_id if ch.isalnum() or ch in ("-", "_")).strip() or "default"
        return self.profiles_dir / f"{safe_id}.json"

    def ensure_default_profile(self) -> UserContext:
        """兼容迁移：若尚未建立任何账号档案，自动读取全局 git config 创建 default Profile"""
        default_path = self._profile_path("default")
        if default_path.exists():
            ctx = self.get_profile("default")
            if ctx is not None:
                return ctx

        git_name, git_email = self._read_global_git_identity()
        ctx = UserContext(
            profile_id="default",
            display_name="Default",
            git_name=git_name,
            git_email=git_email,
            source="default",
        )
        self.save_profile(ctx)
        return ctx

    @staticmethod
    def _read_global_git_identity():
        def _read(key: str) -> str:
            try:
                r = subprocess.run(["git", "config", "--global", key], capture_output=True, text=True, timeout=3)
                return r.stdout.strip() if r.returncode == 0 else ""
            except Exception:
                return ""
        return _read("user.name"), _read("user.email")

    def save_profile(self, ctx: UserContext) -> None:
        self.profiles_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "profile_id": ctx.profile_id,
            "display_name": ctx.display_name or ctx.profile_id,
            "git_name": ctx.git_name,
            "git_email": ctx.git_email,
            "ssh_key_path": ctx.ssh_key_path,
            "https_username": ctx.https_username,
        }
        self._profile_path(ctx.profile_id).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def get_profile(self, profile_id: str, source: str = "default") -> Optional[UserContext]:
        path = self._profile_path(profile_id)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return UserContext(
                profile_id=data.get("profile_id", profile_id),
                display_name=data.get("display_name", profile_id),
                git_name=data.get("git_name", ""),
                git_email=data.get("git_email", ""),
                ssh_key_path=data.get("ssh_key_path", ""),
                https_username=data.get("https_username", ""),
                source=source,
            )
        except Exception:
            return None

    def list_profiles(self) -> List[UserContext]:
        self.ensure_default_profile()
        profiles: List[UserContext] = []
        if not self.profiles_dir.exists():
            return profiles
        for p in sorted(self.profiles_dir.glob("*.json")):
            ctx = self.get_profile(p.stem)
            if ctx is not None:
                profiles.append(ctx)
        return profiles

    def delete_profile(self, profile_id: str) -> bool:
        if profile_id == "default":
            return False
        path = self._profile_path(profile_id)
        if path.is_file():
            path.unlink()
            CredentialVault.delete_token(profile_id)
            return True
        return False


class ContextResolver:
    """责任链上下文解析引擎：显式参数 > 仓库局部绑定 > 路径 Glob 规则 > 全局激活/默认"""

    LOCAL_BIND_FILENAME = ".foolgit-profile.json"

    def __init__(self, config_mgr: Any):
        self.config_mgr = config_mgr
        self.store = ProfileStore(config_mgr.config_path.parent)
        self.store.ensure_default_profile()

    def resolve(self, repo_path: str = ".", explicit_profile: Optional[str] = None) -> UserContext:
        # 1. 最高优先级：显式指定
        if explicit_profile and explicit_profile.strip():
            ctx = self.store.get_profile(explicit_profile.strip(), source="explicit")
            if ctx is not None:
                return ctx

        resolved_repo = ""
        try:
            resolved_repo = str(Path(repo_path).resolve())
        except OSError:
            resolved_repo = repo_path

        # 2. 第二优先级：当前仓库局部绑定 (.foolgit-profile.json)
        if resolved_repo:
            local_file = Path(resolved_repo) / self.LOCAL_BIND_FILENAME
            if local_file.is_file():
                try:
                    local_data = json.loads(local_file.read_text(encoding="utf-8"))
                    pid = str(local_data.get("profile", "")).strip()
                    if pid:
                        ctx = self.store.get_profile(pid, source="local")
                        if ctx is not None:
                            return ctx
                except Exception:
                    pass

        # 3. 第三优先级：全局路径规则匹配 (Glob)
        cfg = self.config_mgr.load()
        for rule in cfg.get("profile_rules", []):
            raw_pat = os.path.expanduser(str(rule.get("match_path", "")).strip())
            pat = os.path.realpath(raw_pat) if raw_pat else ""
            pid = str(rule.get("profile", "")).strip()
            if pat and pid and resolved_repo:
                if (
                    fnmatch.fnmatch(resolved_repo, pat)
                    or fnmatch.fnmatch(resolved_repo + "/", pat)
                    or fnmatch.fnmatch(resolved_repo, raw_pat)
                ):
                    ctx = self.store.get_profile(pid, source="rule")
                    if ctx is not None:
                        return ctx

        # 4. 最低优先级：全局激活 / 默认账号
        active_id = cfg.get("active_profile") or cfg.get("default_profile") or "default"
        ctx = self.store.get_profile(active_id, source="active")
        if ctx is not None:
            return ctx
        return self.store.ensure_default_profile()

    def bind_repo_profile(self, repo_path: str, profile_id: str) -> bool:
        """为指定仓库写入局部账号绑定文件 .foolgit-profile.json"""
        if self.store.get_profile(profile_id) is None:
            return False
        local_file = Path(repo_path) / self.LOCAL_BIND_FILENAME
        local_file.write_text(
            json.dumps({"profile": profile_id}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return True
