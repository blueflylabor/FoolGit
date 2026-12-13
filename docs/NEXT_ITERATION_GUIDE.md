# FoolGit 竞品深度对比、现状盘点与下一阶段开发指南（Sprint I / J）

> 本文档面向下一次敏捷迭代编写，基于当前代码库实测状态（**6,525 行代码**，**32 个 `unittest` 回归测试全通过**，Sprint A–H 已全部交付），聚焦 **继续扩大与 Lazygit / GitHub Desktop 的竞争优势** 并推进 **CI 与实机打包落地**。

---

## 一、当前代码库资产盘点（实测 6,525 LOC）

```text
FoolGit/
├── foolgit_pkg/
│   ├── __init__.py       (5 LOC)     版本与包元信息
│   ├── presets.py        (34 LOC)    6 个默认核心预设 + 7 个扩展功能库
│   ├── cli_entry.py      (164 LOC)   秒开入口 + 直出子命令 (sync/pull/s/doctor/clone/log/web/pr/gui)
│   ├── config.py         (193 LOC)   JSON 持久化 (~/.foolgit/config.json)、recent_repos、自定义命令
│   ├── i18n.py           (1,088 LOC) 100% 纯净 EN / ZH 双语字典（0 死词条、全对等）
│   ├── core.py           (1,134 LOC) 解耦 GitEngine（porcelain=v2、体检、模板、Reflog、Cherry-Pick、搜索）
│   ├── cli.py            (1,182 LOC) 终端一屏速览仪表盘 + 数字点选 + 单键极速别名
│   └── gui/
│       ├── __init__.py   (11 LOC)    包导出 (__all__)
│       ├── theme.py      (376 LOC)   暗黑 QSS、_build_dark_modal、confirm/alert_dark_dialog
│       ├── window.py     (678 LOC)   PyQt6 暗黑主窗体 + 异步线程 + PR/Web 一键直达
│       └── dialogs.py    (1,129 LOC) 10+ 暗黑业务弹窗（后悔药/Reflog/时光机搜索/借用提交/体检）
├── tests/
│   └── test_foolgit.py   (531 LOC)   32 项自动化回归测试 (make test)
└── scripts/                          macOS / Linux / Windows 跨平台 PyInstaller 构建脚本
```

---

## 二、已交付里程碑速览（Sprint A–H ✅）

| 阶段 | 核心交付 |
| :--- | :--- |
| **Sprint A–B** | `run_git` 超时与 `GIT_TERMINAL_PROMPT=0` 防卡死、Git 署名引导、Auto-Locker 拉取、`gui/` 模块化拆包、`🔀 Create PR`、`unittest` 套件 |
| **Sprint C** | `scan_multi_repos()` 目录剪枝、可选 `exclude_paths`（兼容无 `HEAD`）、鉴权人话诊断、Reflog 紧急找回、暗黑弹窗视觉统一 |
| **Sprint D** | 冗余/死代码清理（`_build_dark_modal`、`format_risk_lines`）、一键幂等 `.gitignore` 模板（Python / Node / macOS / Secrets） |
| **Sprint E** | 一键仓库体检 `foolgit doctor`（支持 `--offline`）、`foolgit sync` 风险护栏（`--force` 放行）、Linux/Windows 构建脚本对齐 |
| **Sprint F** | 安全克隆 `foolgit clone <url> [dir]`（含鉴权人话诊断）、GUI 设置面板接入 `🩺 运行仓库健康体检 (Doctor)` |
| **Sprint G** | Lazygit 级终端一屏速览仪表盘（改动文件 + 最近 3 条快照）+ 单键捷径（`p/d/h/u/b`）、零黑话「借用提交 / Cherry-Pick」 |
| **Sprint H** | 可搜索时光机（CLI `/关键词` + GUI 实时搜索框）、未跟踪新文件 `+` Diff 预览（含二进制 `\x00` 安全跳过） |

---

## 三、最新竞品差距审计（FoolGit vs. Lazygit & GitHub Desktop）

经过 Sprint G–H 迭代，FoolGit 在**零黑话、安全防呆、一屏速览、时光机检索、新文件预览**上已拉齐甚至超越 Lazygit 的日常高频体验；当前仍存在以下 3 个高价值差距，适合作为 **Sprint I** 攻关重点：

1. **缺少「一键合并分支 + 合并前预览」（Lazygit 按 `M` 合并，GitHub Desktop 有 Compare & Merge）**：
   - 现状：FoolGit 的「平行宇宙（分支管理）」支持切换、新建、删除、以及「借用单次提交」，但**不支持把整个功能分支合并回 `main`**。用户做完功能分支后仍需退出去敲 `git merge`。
2. **时光机仅支持按提交说明/作者搜索，尚不支持「按文件追踪历史」**：
   - 现状：开发者经常想问“*`config.py` 最近改了哪几次？*”。Lazygit 支持针对单个文件过滤提交历史，而 FoolGit 目前还只能全库搜索。
3. **缺少自动化 CI 与 PyQt6 `offscreen` 离线验收**：
   - 现状：当前环境暂无 `PyQt6` 与 `PyInstaller`，`gui/` 模块仅做了 `py_compile` 静态编译验证，尚未在 CI 或本地 Qt 环境中跑通 `QT_QPA_PLATFORM=offscreen` 启动冒烟与 `.app` 打包实测。

---

## 四、Sprint I 开发规格书（竞争加码：零黑话高阶闭环）

> **迭代目标**：保持主界面 **0 新增按钮** 的极简克制，把「分支合并」与「按文件查历史」塞进现有入口，补齐日常研发最后一块闭环。

### 任务 1：安全合并分支（`merge_branch_preview` + `merge_branch`）
- **位置**：`core.py` + `cli.py`（`_action_branch`）+ `gui/dialogs.py`（`_action_branch_dialog`）+ `i18n.py`
- **规格**：
  1. `GitEngine.get_merge_preview(source_branch: str) -> Dict[str, Any]`：
     - 统计 `git log HEAD..<source_branch> --oneline` 的待合入提交数与简要列表；若为 0 条则返回提示“无需合并”。
  2. `GitEngine.merge_branch(source_branch: str) -> Tuple[bool, str]`：
     - 执行 `git merge --no-edit <source_branch>`；若触发冲突，自动检测并提示使用「`[!] 冲突急救`」（保留我的 / 使用远程 / 中止合并）。
  3. **UI 入口**：仅在「平行宇宙（分支管理）」中新增 `[m]`（CLI）与 `🔀 合并到当前分支`（GUI），合并前先展示待合入提交数确认框（`confirm_dark_dialog(..., danger=False)`）。
- **验收标准**：临时仓库建分支提交 → 切回 `main` → `get_merge_preview` 返回 1 条待合并 → `merge_branch` 成功合入；制造冲突场景时返回冲突友好提示。

### 任务 2：时光机「按文件过滤历史」（`search_history(..., file_path=...)`）
- **位置**：`core.py` + `cli.py` + `gui/dialogs.py` + `i18n.py`
- **规格**：
  1. 扩展 `GitEngine.search_history(query: str = "", count: int = 25, file_path: Optional[str] = None)`：
     - 当传入 `file_path` 时追加 `["--", file_path]`，精准返回修改过该文件的快照。
  2. CLI 时光机支持输入 `@文件名`（例如 `@core.py`）过滤该文件的历史；GUI 时光机搜索框支持直接识别 `@文件名` 语法（并在 placeholder 提示），零新增控件！
- **验收标准**：单测验证多文件提交后 `search_history(file_path="a.py")` 只返回改过 `a.py` 的提交。

### 任务 3：CLI 终端单文件快捷操作（选做轻量增强）
- **位置**：`cli.py`
- **规格**：在 `_action_status` 或主菜单快捷别名中，允许用户按 `f` 直接选定某个改动文件并选择「看差异 / 丢弃该文件修改 / 加入 `.gitignore`」，把 Lazygit 文件栏的三步操作压成 1 个入口。

---

## 五、Sprint J 开发规格书（CI、离线视觉验收与分发落地）

### 任务 1：GitHub Actions CI 工作流（`.github/workflows/ci.yml`）
- 在 `ubuntu-latest` 与 `macos-latest` 上自动执行：
  1. `python3 -m py_compile foolgit_pkg/*.py foolgit_pkg/gui/*.py tests/test_foolgit.py`
  2. `make test`（32+ 项全量回归）
  3. 可选安装 `PyQt6` 后跑 `QT_QPA_PLATFORM=offscreen python3 -c "from foolgit_pkg.gui import FoolGitMainWindow; ..."` 冒烟检查（主窗体实例化、语言热切换 `en`/`zh`、`confirm_dark_dialog` 构造无异常）。

### 任务 2：macOS `.app` 实机打包与 Homebrew Formula
- 在安装有 `PyQt6` 与 `PyInstaller` 的环境中运行 `bash scripts/build_macos.sh`，验证：
  - `dist/foolgit` 启动耗时 `< 0.2s`
  - `dist/FoolGit.app` 可正常打开、无缺失 `foolgit_pkg.gui` 子模块报错
  - 产出 `dist/FoolGit-1.0.0-macOS.dmg` 与 Homebrew `Formula/foolgit.rb` 模板。

---

## 六、迭代完成状态与下一次重点（Sprint I 已完成 ✅ → Sprint J 待实机验收）

### Sprint I 本轮交付内容（Completed ✅）
1. **安全分支合并与合并前预览 (`core.py` + `cli.py` + `gui/dialogs.py`)**：
   - 新增 `GitEngine.get_merge_preview(source_branch)` 与 `GitEngine.merge_branch(source_branch)`，在「平行宇宙（分支管理）」接入 `[m]`（CLI）与 `🔀 合并到当前分支`（GUI），合并前展示待合入提交数与列表，冲突时自动引导至「冲突急救 [!]」。
2. **时光机 `@文件名` 文件级历史追踪 (`core.py` + `cli.py` + `gui/dialogs.py`)**：
   - 新增 `GitEngine.parse_history_query()`，并扩展 `search_history(query, count, file_path)`，CLI 与 GUI 时光机均可直接输入 `@文件名`（如 `@core.py`）过滤只修改过该文件的历史快照。
3. **CLI 单文件极速操作 (`cli.py`)**：
   - 主菜单支持按 `f` 进入 `_action_quick_file()`，一键选定工作区文件执行「查看差异 / 丢弃此文件修改 / 加入 `.gitignore`」。
4. **GitHub Actions CI 工作流 (`.github/workflows/ci.yml`)**：
   - 接入 `ubuntu-latest` / `macos-latest` 多版本编译与 `make test`，以及 `PyQt6` `QT_QPA_PLATFORM=offscreen` 启动与双语切换冒烟检查。

### 下一次会话衔接清单（Sprint J 实机打包验收）
- [ ] 在含 `PyQt6` + `PyInstaller` 的本地环境执行 `bash scripts/build_macos.sh`，验证 `dist/FoolGit.app` 与 `dist/foolgit`。
- [ ] 验证 `QT_QPA_PLATFORM=offscreen` 本地弹窗视觉与 `Formula/foolgit.rb` Homebrew tap 模板。

---

## 七、v1.1.0 重大升级交付（回归初心 · 核心体验跃迁 Completed ✅）

1. **语义化智能提交引擎 (`core.py` `generate_smart_commit_msg`)**：
   - 自动识别 `docs:`、`test:`、`chore:`、`feat:` 与目录作用域 `update(<scope>):`，无需打字也能生成符合工程规范的高可读提交摘要。
2. **GUI 主界面「实时改动勾选条」+ 双击预览 (`gui/window.py`)**：
   - 有未提交改动时在 Hero 卡片内自动展开勾选条（干净时自动隐藏，保持极简）；默认全选支持 1 键同步，取消勾选即传入 `exclude_paths` 暂不提交，双击任意条目立即暗黑弹窗高亮预览 diff。
3. **Auto-Locker 切分支救援 (`core.py` + `cli.py` + `gui/window.py` + `gui/dialogs.py`)**：
   - 抽取共享 `_run_with_auto_locker()` 流水线，新增 `is_checkout_blocked_by_local_changes()` 与 `auto_locker_switch()`；切换分支因本地改动受阻时，CLI 与 GUI 均一键提示「暂存 ➔ 切分支 ➔ 自动恢复」。
4. **版本统一至 `v1.1.0`**：同步更新 `__init__.py`、`pyproject.toml`、`setup.py` 及主窗体动态版本角标。

---

## 八、v1.1.1 深度自检与细节打磨（Completed ✅）

1. **排除项感知（`core.py` + `gui/window.py`）**：
   - `generate_smart_commit_msg(exclude_paths=...)` 与 `check_sync_risks(exclude_paths=...)` 现自动剔除用户排除的文件，不再对未勾选的 `.env` 误报风险或把未提交文件算进智能摘要。
2. **CLI 语义前缀拼接修复（`cli.py`）**：
   - 修复选择 `[1..4]` 前缀时若 `smart_default` 带 `docs:`/`update(scope):` 导致的双重前缀问题（统一按 `": "` 剥离）。
3. **1 键同步自动 Auto-Locker 救援（`core.py`）**：
   - `one_click_sync()` 期间若 `safe_pull()` 因本地修改被阻拦，自动触发 `auto_locker_pull()` 并无缝继续 Add → Commit → Push。
4. **无 `HEAD` 仓库安全擦除（`core.py`）**：
   - `undo_action("discard_all")` 兼容全新 `git init` 尚未首次提交的仓库。
5. **彻底消灭原生 `QMessageBox`（`gui/theme.py` + `gui/window.py`）**：
   - 新增 `risk_dark_dialog()` 替代主窗体最后的原生 `QMessageBox` 风险警告框，全应用实现 **100% 暗黑自绘弹窗统一**。
