# FoolGit 竞品深度对比、迭代验收与下一阶段开发指南

> 本文档面向敏捷持续迭代编写，记录 **Sprint C** 的完整交付状态，并规划下一阶段 **Sprint D** 的工程重点。

---

## 一、市面主流 Git 工具横向深度对比

| 维度 | **GitHub Desktop** | **SmartGit / SourceTree** | **Fork / Tower** | **Lazygit / gitui** | **VS Code + GitLens** | **FoolGit (本项目)** |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **形态与技术栈** | Electron GUI（单桌面端） | Java JVM / Objective-C+Electron | 原生桌面 GUI（付费） | Go / Rust 终端 TUI | IDE 内置扩展 | **CLI (<0.2s) + 模块化 PyQt6 暗黑 GUI** |
| **目标人群** | 初学者 / GitHub 用户 | 企业发布管理 / 专职 Git 管理员 | 中高级个人开发者 / 团队 | Vim / Neovim 终端极客 | 编辑器重度用户 | **普通开发者 / AI 编程 / 学生 / 科研 / 厌恶复杂度人群** |
| **默认概念露出** | 较简洁，但仍需理解 Changes / History / Fetch / Publish | 极重（Stage/Index/HEAD/Rebase/Submodule/Bisect 全铺开） | 完整暴露分支图、Stashes、Reflog、Interactive Rebase | 5 分栏 + 50+ 单字母热键 + Hunk Stage | 杂糅行内 Blame、时间线、热力图等数十视图 | **0 黑话隐喻**（云存档、后悔药、临时储物柜、平行宇宙、时光机） |
| **日常保存步骤** | 填写 Summary → Commit to main → Push origin (2~3 步) | Stage → Commit → Pull → Push (4 步) | Stage → Commit → Pull → Push (4 步) | `Space` → `c` → `p` → `P` (4 步) | 暂存 → 输入 → 提交 → 同步 (3 步) | **1 步闭环**（同步前体检 → 智能摘要 → 自动 Pull/Commit/Push） |
| **防呆与安全护栏** | 仅提醒推送未跟踪仓库，无大文件/敏感文件/Auto-Locker | 弱默认保护，易误触发强操作 | 有部分确认框，仍依赖人脑判断 | 几乎无防呆，单键误触易 Reset | 无 `.env`/大文件专项提醒 | **内置体检（>=10MB / `.env` / 游离 HEAD）+ 一键加 `.gitignore` + Auto-Locker 拉取 + 鉴权人话诊断** |
| **冲突与误删拯救** | 外部编辑器或 ours/theirs | 复杂三方 Merge | 交互式冲突解决 + Reflog | 终端手工挑块 + Reflog | IDE 内联 Accept | **三键冲突急救 + 后悔药内置 Reflog 紧急找回保险箱** |
| **多仓库批量巡检** | ❌ 不支持 | ✅ 支持但配置繁琐 | ⚠️ 不支持一键全同步 | ❌ 不支持 | ⚠️ Workspace 级较卡 | **✅ 极速剪枝扫描（跳过 `node_modules`/`.venv`/`target`）+ 批量同步** |
| **双语纯净度** | 官方仅英文 | 英文为主 | 英文为主 | 英文为主 | 依赖插件质量 | **✅ 100% 纯净 EN / ZH，热切换零混杂** |

---

## 二、Sprint C 完成情况验收（Completed ✅）

1. **`scan_multi_repos()` 极速目录剪枝 (`core.py`)**：跳过 `_SCAN_SKIP_DIRS`（`node_modules`、`.venv`、`__pycache__`、`build`、`dist`、`target` 等），发现 `.git` 后立即停止向下深扫。
2. **可选「同步排除文件」防漏护栏 (`core.py` + `cli.py`)**：`one_click_sync(..., exclude_paths=...)` 支持本次暂不提交指定文件（兼容首次提交无 `HEAD` 的场景，自动回退 `git rm --cached`）。
3. **鉴权失败人话诊断助手 (`core.py` + `cli.py` + `gui/`)**：`diagnose_remote_error()` 覆盖 SSH publickey、HTTPS Token/`GIT_TERMINAL_PROMPT=0` 禁用提示、401/403 及网络超时，并在 Pull / Push / 远端测试中给出双语修复建议。
4. **Reflog「紧急找回」保险箱 (`core.py` + `cli.py` + `gui/dialogs.py`)**：`list_recovery_points()` + `recover_from_reflog()` 已同时接入 CLI 后悔药菜单与 GUI 后悔药弹窗底部的 `🚑 紧急找回` 入口。
5. **GUI 暗黑视觉统一与打包适配 (`gui/theme.py` + `gui/dialogs.py` + `gui/window.py` + `scripts/build_macos.sh`)**：
   - `confirm_dark_dialog`（支持 `danger=True/False` 自适应高度）与 `alert_dark_dialog` 已全面替换弹窗与主窗体中的原生 `QMessageBox` 确认/提示框。
   - `scripts/build_macos.sh` 已补充 `--collect-submodules foolgit_pkg.gui`。

---

## 三、最近迭代：冗余清理与 Sprint D 敏捷增量（Completed ✅）

### 3.1 代码冗余与死代码清理
- **移除未使用导入**：清理 `cli.py`（`os`）、`config.py`（`get_language`）、`i18n.py`（`Any`）、`presets.py`（`List`），并在 `gui/__init__.py` 显式声明 `__all__`。
- **移除死词条与重复脚本入口**：删除 `i18n.py` 中已废弃的 `gitignore_add_prompt`；移除 `tests/test_foolgit.py` 中部多余的 `if __name__ == "__main__":` 块，确保直接运行测试文件时所有用例都能完整执行。
- **抽取公共复用函数**：
  - 在 `gui/theme.py` 抽取 `_build_dark_modal()`，消除 `confirm_dark_dialog` 与 `alert_dark_dialog` 的弹窗骨架重复代码。
  - 在 `core.py` 抽取 `GitEngine.format_risk_lines()`，统一 CLI 与 GUI 的同步前风险提示格式化逻辑。

### 3.2 新敏捷功能：一键智能 `.gitignore` 模板（幂等防漏）
- **核心能力 (`core.py`)**：新增 `GITIGNORE_TEMPLATES`（`python` / `node` / `macos` / `secrets`）与幂等方法 `apply_gitignore_template()`，自动跳过已存在的规则，杜绝重复写入。
- **CLI 与 GUI 零成本接入 (`cli.py` + `gui/dialogs.py`)**：在现有 `.gitignore` 编辑器中直接提供 `[1-4]` 数字快捷选项（CLI）与 4 个一键模板标签按钮（GUI），不增加主菜单任何负担。

---

## 四、Sprint E 交付：CLI 体检与跨平台打包对齐（Completed ✅）

1. **一键仓库体检 `foolgit doctor`（`core.py` + `cli_entry.py`）**：
   - 新增 `GitEngine.run_doctor(check_remote=True)`，1 秒内检查 Git 署名、分支/游离 HEAD/冲突状态、`.gitignore` 存在性、敏感/大文件风险以及远端连通性，CLI 支持 `foolgit doctor` 与 `foolgit doctor --offline`。
2. **命令行直出 `foolgit sync` 安全护栏（`cli_entry.py`）**：
   - 修复此前 `foolgit sync [msg]` 绕过风险体检的漏洞：检测到 `.env`、私钥、超大文件或游离 HEAD 时自动拦截并输出建议，需显式传入 `-f` / `--force` 方可强制放行。
3. **跨平台构建脚本同步（`scripts/build_linux.sh` + `scripts/build_windows.bat`）**：
   - 与 macOS 对齐：CLI 产物排除 Qt/Tkinter 依赖以瘦身，GUI 产物补充 `--collect-submodules foolgit_pkg.gui` 确保子包完整打包。

---

## 五、Sprint F 交付：安全克隆与 GUI 体检对齐（Completed ✅）

1. **安全克隆 `foolgit clone <url> [dir]`（`core.py` + `cli_entry.py`）**：
   - 新增 `clone_repo()`，内置 60s 超时与 `GIT_TERMINAL_PROMPT=0` 防卡死保护，克隆失败时自动调用 `diagnose_remote_error()` 输出人话修复建议。
2. **GUI 设置面板接入 `🩺 运行仓库健康体检 (Doctor)`（`gui/dialogs.py`）**：
   - 与 CLI `foolgit doctor` 对齐，点击即可在暗黑弹窗与日志台查看完整体检报告，不增加主窗体任何多余按钮。

---

## 六、下一迭代规划（Sprint G —— 实机打包与离线视觉验收）

1. **macOS `.app` 与 Homebrew Tap 打包实测**：在安装有 `PyQt6` + `PyInstaller` 的环境中运行 `scripts/build_macos.sh`，验证 `dist/FoolGit.app` 与 `dist/foolgit` 产物。
2. **PyQt6 `offscreen` 自动化冒烟测试**：在 CI 或本机 Qt 环境中跑 `QT_QPA_PLATFORM=offscreen` 启动检查，验证主窗体、暗黑确认框、Reflog 找回弹窗与中英热切换。
