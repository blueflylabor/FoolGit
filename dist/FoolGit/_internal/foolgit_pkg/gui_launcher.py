"""
FoolGit GUI 运行时探测与友好引导启动器
不依赖 PyQt6 顶层导入，负责动态寻找已安装 PyQt6 的 Python 环境或给出友好安装引导。
"""

import glob
import os
import subprocess
import sys
from typing import List


def _discover_candidate_pythons() -> List[str]:
    """扫描本机常见的隔离 .venv / conda / Homebrew Python 路径"""
    pkg_root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    patterns = [
        os.path.join(pkg_root, ".venv", "bin", "python*"),
        os.path.expanduser("~/miniconda3/envs/*/bin/python"),
        os.path.expanduser("~/anaconda3/envs/*/bin/python"),
        os.path.expanduser("~/.conda/envs/*/bin/python"),
        "/opt/homebrew/Caskroom/miniconda/base/envs/*/bin/python",
        "/opt/homebrew/Caskroom/miniconda/base/bin/python3",
        "/opt/homebrew/bin/python3*",
        "/usr/local/bin/python3*",
    ]
    seen = {os.path.realpath(sys.executable)}
    candidates: List[str] = []
    for pat in patterns:
        for path in sorted(glob.glob(pat)):
            if os.path.basename(path).endswith("-config"):
                continue
            real = os.path.realpath(path)
            if real not in seen and os.path.isfile(path) and os.access(path, os.X_OK):
                seen.add(real)
                candidates.append(path)
    return candidates


def _show_macos_missing_pyqt6_alert() -> None:
    """从 Finder 启动 FoolGit.app 且缺少 PyQt6 时，弹出原生 macOS 提示框避免静默闪退"""
    script = (
        'display dialog "FoolGit GUI 需要 PyQt6 运行库，当前 Python 环境尚未安装。\\n\\n'
        '请在终端运行以下命令安装：\\n'
        f'{sys.executable} -m pip install PyQt6" '
        'with title "FoolGit" buttons {"复制安装命令", "关闭"} default button "复制安装命令" with icon caution'
    )
    try:
        res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=30)
        if "复制安装命令" in (res.stdout or ""):
            subprocess.run(["pbcopy"], input=f"{sys.executable} -m pip install PyQt6", text=True, timeout=5)
    except Exception:
        pass


def ensure_pyqt6_or_reexec(argv: List[str]) -> bool:
    """确保当前进程可导入 PyQt6；若缺失则自动切换至含 PyQt6 的环境或友好提示安装"""
    try:
        import PyQt6  # noqa: F401
        return True
    except ImportError:
        pass

    if not os.environ.get("FOOLGIT_REEXEC_GUARD"):
        for py_bin in _discover_candidate_pythons():
            try:
                chk = subprocess.run(
                    [py_bin, "-c", "import PyQt6"],
                    capture_output=True,
                    timeout=3,
                )
                if chk.returncode == 0:
                    env = dict(os.environ)
                    env["FOOLGIT_REEXEC_GUARD"] = "1"
                    os.execve(py_bin, [py_bin] + argv, env)
            except Exception:
                continue

    print("[FoolGit GUI] PyQt6 is not installed in the current Python environment.")
    print(f"  Install command: {sys.executable} -m pip install PyQt6")

    if sys.stdin is not None and sys.stdin.isatty():
        try:
            ans = input("\nInstall PyQt6 now? (y/n): ").strip().lower()
        except EOFError:
            ans = "n"
        if ans == "y":
            inst = subprocess.run([sys.executable, "-m", "pip", "install", "PyQt6"])
            if inst.returncode == 0:
                try:
                    import PyQt6  # noqa: F401
                    return True
                except ImportError:
                    pass
    elif sys.platform == "darwin":
        _show_macos_missing_pyqt6_alert()

    return False
