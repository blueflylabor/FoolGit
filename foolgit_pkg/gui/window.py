"""
FoolGit PyQt6 极简桌面主窗体与异步工作线程模块
采用三段式极简空间规划（顶部工作区栏 → 核心同步区 → 精简快捷操作与活动日志）。
"""

import os
import sys
import webbrowser
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QKeySequence, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QSplitter,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QProgressBar, QPushButton, QTextEdit, QVBoxLayout, QWidget
)

from .. import __version__
from ..config import ConfigManager
from ..core import GitEngine, clone_repo, is_git_repo, parse_custom_git_args, resolve_startup_repo, run_git
from ..profiles import ContextResolver, UserContext
from ..i18n import get_language, t
from .dialogs import DialogsMixin
from .theme import (
    DARK_QSS, alert_dark_dialog, confirm_dark_dialog, create_app_icon,
    create_dark_dialog, get_logo_path, input_dark_dialog, render_diff_html, risk_dark_dialog,
)


class GitTaskThread(QThread):
    """异步执行 Git 操作的后台工作线程"""
    finished_signal = pyqtSignal(bool, list)

    def __init__(self, target_func):
        super().__init__()
        self.target_func = target_func

    def run(self):
        try:
            ok, logs = self.target_func()
            self.finished_signal.emit(ok, logs)
        except Exception as e:
            self.finished_signal.emit(False, [f"❌ Error: {str(e)}"])


class FoolGitMainWindow(QMainWindow, DialogsMixin):
    """FoolGit 极简暗黑桌面主窗体"""

    def __init__(self, target_dir: str = ".", config_mgr=None, explicit_profile=None):
        super().__init__()
        self.target_dir = target_dir
        self.config_mgr = config_mgr if config_mgr is not None else ConfigManager()
        self.resolver = ContextResolver(self.config_mgr)
        self.explicit_profile = explicit_profile

        resolved = resolve_startup_repo(self.target_dir, self.config_mgr.get_recent_repos())
        if resolved:
            self.target_dir = resolved
        elif not is_git_repo(self.target_dir):
            self._handle_non_git_repo()

        ctx = self.resolver.resolve(self.target_dir, self.explicit_profile)
        self.engine = GitEngine(self.target_dir, user_context=ctx)
        self.setWindowTitle("FoolGit")
        self.setMinimumSize(760, 540)
        self.resize(1040, 700)
        self.setWindowIcon(create_app_icon())

        self._setup_ui()
        self._setup_shortcuts()
        self.config_mgr.add_recent_repo(self.engine.repo_path)
        self.refresh_status()
        self._render_quick_actions()
        QTimer.singleShot(350, self._prompt_missing_remote_if_needed)
        QTimer.singleShot(600, self._check_remote_freshness_async)

    def _setup_ui(self):
        """构建三段式极简桌面布局"""
        main_widget = QWidget(self)
        main_widget.setObjectName("MainWidget")
        self.setCentralWidget(main_widget)

        root_layout = QVBoxLayout(main_widget)
        root_layout.setContentsMargins(22, 18, 22, 16)
        root_layout.setSpacing(14)

        # ─────────────────────────────────────────────────────
        # 1. 顶部全局栏：Logo + 版本号 | 刷新 / 语言 / 设置
        # ─────────────────────────────────────────────────────
        title_row = QHBoxLayout()
        title_row.setSpacing(8)

        logo_path = get_logo_path("dark")
        if logo_path is not None and not QPixmap(str(logo_path)).isNull():
            lbl_icon = QLabel()
            lbl_icon.setPixmap(
                QPixmap(str(logo_path)).scaled(
                    24, 24, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
            title_row.addWidget(lbl_icon)
            self.lbl_logo = QLabel("FoolGit")
        else:
            self.lbl_logo = QLabel("⚡ FoolGit")
        self.lbl_logo.setFont(QFont("Helvetica", 15, QFont.Weight.Bold))
        self.lbl_logo.setStyleSheet("color: #FFFFFF;")
        title_row.addWidget(self.lbl_logo)

        self.lbl_ver = QLabel(f"v{__version__}")
        self.lbl_ver.setStyleSheet(
            "background-color: #222328; color: #8C8F99; padding: 2px 7px; border-radius: 5px; font-size: 10px;"
        )
        title_row.addWidget(self.lbl_ver)
        title_row.addStretch()

        self.btn_account = QPushButton("👤 default ▾")
        self.btn_account.setObjectName("ToolButton")
        self.btn_account.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_account.clicked.connect(self._action_account_menu)
        title_row.addWidget(self.btn_account)

        self.btn_refresh = QPushButton("↻")
        self.btn_refresh.setObjectName("ToolButton")
        self.btn_refresh.setFixedWidth(32)
        self.btn_refresh.setToolTip(t("gui_refresh_btn"))
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.clicked.connect(self.refresh_status)
        title_row.addWidget(self.btn_refresh)

        self.btn_lang = QPushButton(t("lang_toggle_btn"))
        self.btn_lang.setObjectName("LangButton")
        self.btn_lang.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lang.clicked.connect(self._toggle_language)
        title_row.addWidget(self.btn_lang)

        self.btn_settings = QPushButton(t("settings_btn"))
        self.btn_settings.setObjectName("ToolButton")
        self.btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings.clicked.connect(self._open_settings_dialog)
        title_row.addWidget(self.btn_settings)
        root_layout.addLayout(title_row)

        # ─────────────────────────────────────────────────────
        # 1.5 工作区上下文条：仓库切换 ▾ | 分支 ▾ [+] | 状态 + Web/PR
        # ─────────────────────────────────────────────────────
        ctx_bar = QFrame()
        ctx_bar.setObjectName("ContextBar")
        ctx_layout = QHBoxLayout(ctx_bar)
        ctx_layout.setContentsMargins(12, 8, 12, 8)
        ctx_layout.setSpacing(8)

        self.btn_repo_switch = QPushButton("📁 ... ▾")
        self.btn_repo_switch.setObjectName("ToolButton")
        self.btn_repo_switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_repo_switch.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #F3F4F6; font-size: 12.5px; font-weight: 700; padding: 2px 6px; }"
            "QPushButton:hover { background-color: #27282D; border-radius: 6px; }"
        )
        self.btn_repo_switch.clicked.connect(self._action_switch_repo)
        ctx_layout.addWidget(self.btn_repo_switch)

        self.branch_combo = QComboBox()
        self.branch_combo.setMinimumWidth(115)
        self.branch_combo.currentTextChanged.connect(self._on_branch_changed)
        ctx_layout.addWidget(self.branch_combo)

        self.btn_new_branch = btn_new_branch = QPushButton("+")
        btn_new_branch.setObjectName("ToolButton")
        btn_new_branch.setFixedWidth(28)
        btn_new_branch.setToolTip(t("gui_branch_create_btn"))
        btn_new_branch.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_new_branch.clicked.connect(self._action_new_branch)
        ctx_layout.addWidget(btn_new_branch)

        ctx_layout.addStretch()

        self.lbl_status_pill = QLabel("...")
        self.lbl_status_pill.setObjectName("StatusPill")
        ctx_layout.addWidget(self.lbl_status_pill)

        self.btn_open_web = QPushButton("Web")
        self.btn_open_web.setObjectName("ToolButton")
        self.btn_open_web.setToolTip(t("gui_open_remote_web"))
        self.btn_open_web.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_web.clicked.connect(self._action_open_web)
        ctx_layout.addWidget(self.btn_open_web)

        self.btn_create_pr = QPushButton(t("gui_create_pr_btn"))
        self.btn_create_pr.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_create_pr.setStyleSheet(
            "QPushButton { padding: 4px 9px; font-size: 11px; color: #34D399; border: 1px solid #1E4636; background: #13251E; border-radius: 6px; }"
            "QPushButton:hover { background: #1B382D; }"
        )
        self.btn_create_pr.clicked.connect(self._action_create_pr)
        self.btn_create_pr.hide()
        ctx_layout.addWidget(self.btn_create_pr)

        root_layout.addWidget(ctx_bar)

        # ─────────────────────────────────────────────────────
        # 1.8 冲突急救横幅 (无冲突时隐藏)
        # ─────────────────────────────────────────────────────
        self.conflict_banner = QFrame()
        self.conflict_banner.setStyleSheet(
            "QFrame { background-color: #2A1517; border: 1px solid #7F1D1D; border-radius: 10px; }"
        )
        cb_layout = QHBoxLayout(self.conflict_banner)
        cb_layout.setContentsMargins(14, 9, 14, 9)
        cb_layout.setSpacing(10)

        self.lbl_conflict_text = QLabel("⚠️  " + t("conflict_title"))
        self.lbl_conflict_text.setStyleSheet("color: #FCA5A5; font-weight: 700; font-size: 12px; border: none;")
        cb_layout.addWidget(self.lbl_conflict_text, stretch=1)

        self.btn_conflict_rescue = QPushButton("🚑  " + t("gui_conflict_rescue"))
        self.btn_conflict_rescue.setObjectName("UndoButton")
        self.btn_conflict_rescue.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_conflict_rescue.clicked.connect(self._action_conflict_dialog)
        cb_layout.addWidget(self.btn_conflict_rescue)

        self.conflict_banner.hide()
        root_layout.addWidget(self.conflict_banner)

        # Working changes and their diff share a persistent workspace.
        workspace = QSplitter(Qt.Orientation.Horizontal)
        workspace.setObjectName("Workspace")
        workspace.setHandleWidth(12)
        workspace.setChildrenCollapsible(False)
        sidebar = QFrame()
        sidebar.setObjectName("ChangesPane")
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 14, 14, 14)
        side.setSpacing(10)

        self.changes_hdr_widget = QWidget()
        ch_hdr_layout = QHBoxLayout(self.changes_hdr_widget)
        ch_hdr_layout.setContentsMargins(0, 0, 0, 0)
        self.lbl_changes_hint = QLabel(t("gui_workspace_changes"))
        self.lbl_changes_hint.setProperty("class", "PaneTitle")
        ch_hdr_layout.addWidget(self.lbl_changes_hint, stretch=1)
        self.btn_toggle_all_files = QPushButton(t("gui_clear_selection"))
        self.btn_toggle_all_files.setObjectName("ToolButton")
        self.btn_toggle_all_files.clicked.connect(self._toggle_all_changed_files)
        ch_hdr_layout.addWidget(self.btn_toggle_all_files)
        side.addWidget(self.changes_hdr_widget)

        self.changed_files_list = QListWidget()
        self.changed_files_list.setObjectName("ChangesList")
        self.changed_files_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.changed_files_list.customContextMenuRequested.connect(self._show_changed_file_menu)
        self.changed_files_list.currentItemChanged.connect(self._show_inline_diff)
        self.changed_files_list.itemChanged.connect(self._update_selection_summary)
        self.changed_files_list.itemDoubleClicked.connect(self._preview_changed_file_item)
        side.addWidget(self.changed_files_list, stretch=1)
        self.lbl_empty_changes = QLabel(t("gui_workspace_clean"))
        self.lbl_empty_changes.setWordWrap(True)
        self.lbl_empty_changes.setProperty("class", "Muted")
        side.addWidget(self.lbl_empty_changes)
        self.lbl_empty_changes.hide()
        self.lbl_selection_summary = QLabel()
        self.lbl_selection_summary.setProperty("class", "Muted")
        side.addWidget(self.lbl_selection_summary)

        self.lbl_sync_title = QLabel(t("gui_commit_section"))
        self.lbl_sync_title.setProperty("class", "SectionTitle")
        side.addWidget(self.lbl_sync_title)
        self.txt_commit = QLineEdit()
        self.txt_commit.setPlaceholderText(t("gui_commit_placeholder"))
        side.addWidget(self.txt_commit)
        self.btn_auto_msg = QPushButton(t("gui_auto_msg_chip"))
        self.btn_auto_msg.setObjectName("ToolButton")
        self.btn_auto_msg.clicked.connect(self._fill_smart_commit_msg)
        side.addWidget(self.btn_auto_msg, alignment=Qt.AlignmentFlag.AlignLeft)
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("SyncProgress")
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()
        side.addWidget(self.progress_bar)
        self.btn_sync = QPushButton(t("preset_sync_name"))
        self.btn_sync.setObjectName("SyncButton")
        self.btn_sync.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sync.clicked.connect(self._action_sync)
        side.addWidget(self.btn_sync)
        workspace.addWidget(sidebar)

        detail = QFrame()
        detail.setObjectName("DiffPane")
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(16, 14, 16, 14)
        detail_layout.setSpacing(10)
        self.lbl_sync_preview = QLabel(t("gui_workspace_diff"))
        self.lbl_sync_preview.setProperty("class", "PaneTitle")
        self.lbl_sync_preview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_layout.addWidget(self.lbl_sync_preview)
        self.txt_inline_diff = QTextEdit()
        self.txt_inline_diff.setObjectName("DiffView")
        self.txt_inline_diff.setReadOnly(True)
        self.txt_inline_diff.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.txt_inline_diff.setPlaceholderText(t("gui_preview_empty"))
        self.txt_inline_diff.setFont(QFont("Menlo", 12))
        detail_layout.addWidget(self.txt_inline_diff, stretch=1)
        workspace.addWidget(detail)
        workspace.setStretchFactor(0, 0)
        workspace.setStretchFactor(1, 1)
        workspace.setSizes([300, 680])
        root_layout.addWidget(workspace, stretch=1)

        # Secondary actions live in a menu so the review workspace stays visible.
        actions_row = QHBoxLayout()
        self.lbl_act_section = QLabel(t("gui_quick_actions"))
        self.lbl_act_section.setProperty("class", "SectionTitle")
        actions_row.addWidget(self.lbl_act_section)
        self.btn_pull = QPushButton(t("preset_pull_name"))
        self.btn_pull.setObjectName("ToolButton")
        self.btn_pull.clicked.connect(self._action_pull)
        actions_row.addWidget(self.btn_pull)
        self.btn_actions = QPushButton(t("gui_workspace_actions"))
        self.btn_actions.setObjectName("ToolButton")
        self.actions_menu = QMenu(self.btn_actions)
        self.btn_actions.setMenu(self.actions_menu)
        actions_row.addWidget(self.btn_actions)
        actions_row.addStretch()
        root_layout.addLayout(actions_row)

        # ─────────────────────────────────────────────────────
        # 4. 底部活动日志（带清空与折叠控制栏）
        # ─────────────────────────────────────────────────────
        term_frame = QFrame()
        term_frame.setProperty("class", "TerminalFrame")
        term_layout = QVBoxLayout(term_frame)
        term_layout.setContentsMargins(10, 8, 10, 8)
        term_layout.setSpacing(4)

        log_hdr = QHBoxLayout()
        log_hdr.setSpacing(6)
        self.lbl_log_title = QLabel(t("gui_log_title"))
        self.lbl_log_title.setProperty("class", "SectionTitle")
        log_hdr.addWidget(self.lbl_log_title)
        log_hdr.addStretch()

        self.btn_log_clear = QPushButton(t("gui_log_clear"))
        self.btn_log_clear.setObjectName("ToolButton")
        self.btn_log_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_log_clear.clicked.connect(lambda: self.txt_console.clear())
        log_hdr.addWidget(self.btn_log_clear)

        self.btn_log_toggle = QPushButton(t("gui_log_hide"))
        self.btn_log_toggle.setObjectName("ToolButton")
        self.btn_log_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_log_toggle.clicked.connect(self._toggle_console_visibility)
        log_hdr.addWidget(self.btn_log_toggle)
        term_layout.addLayout(log_hdr)

        self.txt_console = QTextEdit()
        self.txt_console.setObjectName("LogConsole")
        self.txt_console.setReadOnly(True)
        self.txt_console.setMinimumHeight(96)
        self.txt_console.append(f"> {t('gui_terminal_ready')}")
        term_layout.addWidget(self.txt_console)
        root_layout.addWidget(term_frame)
        self.txt_console.setMaximumHeight(160)
        self.txt_console.hide()
        self.btn_log_clear.hide()
        self.btn_log_toggle.setText(t("gui_log_show"))

    def _render_quick_actions(self):
        """动态构建 3 列精简快捷操作按钮"""
        self.actions_menu.clear()
        from ..presets import ALL_PRESET_IDS, get_preset_info
        for pid in self.config_mgr.get_active_preset_ids():
            if pid in ALL_PRESET_IDS and pid != "sync":
                meta = get_preset_info(pid)
                action = self.actions_menu.addAction(meta["name"])
                action.setToolTip(meta["short_desc"])
                action.triggered.connect(lambda _checked=False, aid=pid: self._dispatch_preset(aid))
        commands = self.config_mgr.get_custom_commands()
        if commands:
            self.actions_menu.addSeparator()
        for command in commands:
            action = self.actions_menu.addAction(command["name"])
            action.triggered.connect(lambda _checked=False, cmd=command["cmd"]: self._run_custom_command(cmd))

    def _show_inline_diff(self, item, _previous=None):
        path = item.data(Qt.ItemDataRole.UserRole) if item else None
        self.lbl_sync_preview.setText(path or t("gui_workspace_diff"))
        if not path:
            self.txt_inline_diff.clear()
            return
        staged = self.engine.get_diff(staged=True, file_path=path)
        working = self.engine.get_diff(file_path=path)
        parts = []
        if staged:
            parts.append(t("gui_diff_mode_staged") + "\n" + staged)
        if working:
            parts.append(t("gui_diff_mode_unstaged") + "\n" + working)
        render_diff_html(self.txt_inline_diff, "\n\n".join(parts), t("no_diff"))

    def _dispatch_preset(self, pid: str):
        handlers = {
            "pull": self._action_pull,
            "status": self._action_status,
            "undo": self._action_undo_dialog,
            "branch": self._action_branch_dialog,
            "stash": self._action_stash_dialog,
            "gitignore": self._action_gitignore_dialog,
            "clean": self._action_clean_dialog,
            "tag": self._action_tag_dialog,
            "remote": self._action_remote_dialog,
            "diff": self._action_diff_dialog,
            "history": self._action_history_dialog,
            "multi_sync": self._action_multi_sync_dialog,
        }
        fn = handlers.get(pid)
        if fn:
            fn()

    def log(self, text: str):
        from PyQt6.QtGui import QTextCursor
        cursor = self.txt_console.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText("\n" + str(text))
        self.txt_console.setTextCursor(cursor)
        sb = self.txt_console.verticalScrollBar()
        sb.setValue(sb.maximum())

    def refresh_status(self):
        """刷新仓库状态、账号胶囊、分支、改动勾选条与 PR 按钮"""
        ctx = self.resolver.resolve(self.engine.repo_path, self.explicit_profile)
        self.engine.set_user_context(ctx)
        self.btn_account.setText(f"{ctx.profile_id} ▾")
        self.btn_account.setToolTip(f"{ctx.git_name} <{ctx.git_email}> ({ctx.source})")

        info = self.engine.get_info()
        oid_suffix = f" · {info['commit_oid']}" if info.get("commit_oid") else ""
        self.btn_repo_switch.setText(f"{info['name']}{oid_suffix}  ▾")

        self.branch_combo.blockSignals(True)
        self.branch_combo.clear()
        for b in self.engine.list_branches():
            self.branch_combo.addItem(b["name"])
        self.branch_combo.setCurrentText(info["branch"])
        self.branch_combo.blockSignals(False)

        if not info["status_ok"]:
            status_text = t("gui_status_unavailable")
            self.lbl_status_pill.setStyleSheet(
                "background-color: #321c20; color: #fca5a5; padding: 3px 9px; border-radius: 6px;"
            )
        elif info["is_clean"]:
            status_text = t("clean_status")
            self.lbl_status_pill.setStyleSheet(
                "background-color: #12281F; color: #34D399; border: 1px solid #1A4736; padding: 3px 9px; border-radius: 6px; font-weight: 700; font-size: 11px;"
            )
        else:
            status_text = t("dirty_status", count=info["total_changes"])
            self.lbl_status_pill.setStyleSheet(
                "background-color: #2A2111; color: #FBBF24; border: 1px solid #4C3916; padding: 3px 9px; border-radius: 6px; font-weight: 700; font-size: 11px;"
            )

        if info["has_upstream"]:
            if info["ahead"] > 0 and info["behind"] > 0:
                status_text += f" (↑{info['ahead']} / ↓{info['behind']})"
            elif info["ahead"] > 0:
                status_text += f" (↑{info['ahead']})"
            elif info["behind"] > 0:
                status_text += f" (↓{info['behind']})"
            else:
                status_text += " (✓)"

        self.lbl_status_pill.setText(status_text)
        self.lbl_status_pill.setToolTip(info.get("status_error", ""))
        self.btn_sync.setEnabled(
            info["status_ok"] and not info["conflicts"] and info["branch"] not in ("HEAD", "(detached)")
            and not getattr(self, "_busy", False)
        )
        self.lbl_sync_preview.setToolTip(self.engine.get_sync_preview())
        self.btn_sync.setToolTip(self.engine.get_sync_preview())
        self._refresh_changed_files_strip(info)

        if self.engine.get_pr_compare_url():
            self.btn_create_pr.show()
        else:
            self.btn_create_pr.hide()

        conflicts = self.engine.get_conflict_files()
        if conflicts:
            self.lbl_conflict_text.setText(f"⚠️  {t('conflict_title')} ({len(conflicts)})")
            self.conflict_banner.show()
        else:
            self.conflict_banner.hide()

    def _run_in_background(self, task_func, on_finished=None):
        """后台异步运行任务，锁定同步按钮并展示进度条"""
        if getattr(self, "_busy", False):
            return
        self._busy = True
        controls = (self.btn_pull, self.btn_repo_switch, self.branch_combo, self.btn_actions,
                    self.btn_account, self.btn_settings, self.btn_new_branch,
                    self.changed_files_list, self.btn_toggle_all_files, self.txt_commit, self.btn_auto_msg)
        for control in controls:
            control.setEnabled(False)
        self.btn_sync.setEnabled(False)
        self.btn_sync.setText(t("gui_syncing_btn"))
        self.btn_refresh.setEnabled(False)
        self.progress_bar.show()
        self.worker = GitTaskThread(task_func)

        def handle_done(ok, logs):
            self._busy = False
            for control in controls:
                control.setEnabled(True)
            for l in logs:
                self.log(l)
            if not ok and self.txt_console.isHidden():
                self._toggle_console_visibility()
            self.progress_bar.hide()
            self.btn_sync.setEnabled(True)
            self.btn_sync.setText(t("preset_sync_name"))
            self.btn_refresh.setEnabled(True)
            if on_finished:
                on_finished(ok)
            self.refresh_status()

        self.worker.finished_signal.connect(handle_done)
        self.worker.start()

    def _fill_smart_commit_msg(self):
        """一键生成语义化提交摘要"""
        exclude_paths = self._get_unchecked_paths()
        self.txt_commit.setText(self.engine.generate_smart_commit_msg(exclude_paths=exclude_paths or None))
        self.txt_commit.setFocus()

    def _get_unchecked_paths(self):
        exclude_paths = []
        for idx in range(self.changed_files_list.count()):
            item = self.changed_files_list.item(idx)
            if item and item.checkState() == Qt.CheckState.Unchecked:
                fpath = item.data(Qt.ItemDataRole.UserRole)
                if fpath:
                    exclude_paths.append(fpath)
        return exclude_paths

    def _action_account_menu(self):
        """多账号快速切换与绑定菜单"""
        curr = self.resolver.resolve(self.engine.repo_path, self.explicit_profile)
        profiles = self.resolver.store.list_profiles()
        menu = QMenu(self)
        for p in profiles:
            mark = "✓ " if p.profile_id == curr.profile_id else "   "
            label = f"{mark}{p.profile_id}  ({p.git_email or '-'})"
            act = menu.addAction(label)
            act.triggered.connect(lambda _c=False, pid=p.profile_id: self._switch_account(pid))
        menu.addSeparator()

        act_new = menu.addAction("➕  " + t("gui_account_add"))
        act_bind = menu.addAction("📌  " + t("gui_account_bind_repo"))
        act_rule = menu.addAction("📁  " + t("gui_account_add_rule"))

        def do_new():
            pid, ok1 = input_dark_dialog(self, t("gui_account_add"), t("account_new_id_prompt"))
            if not ok1 or not pid.strip():
                return
            gname, ok2 = input_dark_dialog(self, t("gui_account_add"), t("identity_name_prompt"))
            if not ok2 or not gname.strip():
                return
            gemail, ok3 = input_dark_dialog(self, t("gui_account_add"), t("identity_email_prompt"))
            if not ok3 or not gemail.strip():
                return
            ssh_key, _ = input_dark_dialog(self, t("gui_account_add"), t("account_ssh_prompt"), placeholder="~/.ssh/id_ed25519_work")
            new_ctx = UserContext(
                profile_id=pid.strip(), display_name=pid.strip(),
                git_name=gname.strip(), git_email=gemail.strip(),
                ssh_key_path=ssh_key.strip(), source="active",
            )
            self.resolver.store.save_profile(new_ctx)
            self._switch_account(new_ctx.profile_id)

        def do_bind():
            if self.resolver.bind_repo_profile(self.engine.repo_path, curr.profile_id):
                self.log(f"> 📌 {t('account_bound_repo', pid=curr.profile_id)}")
                self.refresh_status()

        def do_rule():
            default_pat = str(Path(self.engine.repo_path).parent) + "/*"
            pat, ok_r = input_dark_dialog(self, t("gui_account_add_rule"), t("account_rule_prompt"), default_text=default_pat)
            if ok_r and pat.strip():
                self.config_mgr.add_profile_rule(pat.strip(), curr.profile_id)
                self.log(f"> 📁 {t('account_rule_added', pattern=pat.strip(), pid=curr.profile_id)}")
                self.refresh_status()

        act_new.triggered.connect(do_new)
        act_bind.triggered.connect(do_bind)
        act_rule.triggered.connect(do_rule)
        menu.exec(self.btn_account.mapToGlobal(self.btn_account.rect().bottomLeft()))

    def _switch_account(self, profile_id: str):
        self.explicit_profile = profile_id
        self.config_mgr.set_active_profile_id(profile_id)
        self.refresh_status()
        self.log(f"> 👤 {t('account_switched', pid=profile_id)}")

    def _prompt_missing_remote_if_needed(self):
        """第一次打开未绑定远端的仓库时，友好询问是否立即绑定 origin"""
        if not is_git_repo(self.engine.repo_path):
            return
        if self.engine.get_remote_url() or self.config_mgr.is_remote_prompted(self.engine.repo_path):
            return
        if confirm_dark_dialog(self, t("remote_first_time_title"), t("remote_first_time_gui_msg"), danger=False):
            url, ok = input_dark_dialog(
                self, t("remote_first_time_title"), t("remote_set_prompt"),
                placeholder="https://github.com/user/repo.git",
            )
            if ok and url.strip():
                _, msg = self.engine.set_remote_origin(url.strip())
                self.log(f"> {msg}")
                self.refresh_status()
                return
        self.config_mgr.mark_remote_prompted(self.engine.repo_path)

    def _switch_to_repo_path(self, chosen_dir: str):
        self.target_dir = chosen_dir
        if not is_git_repo(self.target_dir):
            self._handle_non_git_repo()
        ctx = self.resolver.resolve(self.target_dir, self.explicit_profile)
        self.engine = GitEngine(self.target_dir, user_context=ctx)
        self.config_mgr.add_recent_repo(self.engine.repo_path)
        self.refresh_status()
        self.log(f"> 📁 {self.engine.repo_path}")
        QTimer.singleShot(200, self._prompt_missing_remote_if_needed)
        QTimer.singleShot(400, self._check_remote_freshness_async)

    def _action_switch_repo(self):
        """弹出最近仓库快速切换菜单 + 浏览文件夹"""
        recent = self.config_mgr.get_recent_repos()
        menu = QMenu(self)
        if recent:
            header_act = menu.addAction(t("gui_recent_section"))
            header_act.setEnabled(False)
            for rp in recent:
                act = menu.addAction(f"📁  {Path(rp).name}  ({rp})")
                act.triggered.connect(lambda _checked=False, p=rp: self._switch_to_repo_path(p))
            menu.addSeparator()

        browse_act = menu.addAction("🔍  " + t("gui_browse_folder"))
        clone_act = menu.addAction("📥  " + t("gui_clone_menu_action"))

        def do_browse():
            chosen_dir = QFileDialog.getExistingDirectory(
                self, t("gui_switch_repo_btn"), str(Path(self.engine.repo_path).parent)
            )
            if chosen_dir:
                self._switch_to_repo_path(chosen_dir)

        def do_clone():
            url, ok_u = input_dark_dialog(
                self, t("gui_clone_menu_action"), t("clone_url_prompt"),
                placeholder="https://github.com/user/repo.git",
            )
            if not ok_u or not url.strip():
                return
            parent_dir = QFileDialog.getExistingDirectory(
                self, t("gui_clone_dest_prompt"), str(Path(self.engine.repo_path).parent)
            )
            if not parent_dir:
                return
            repo_folder = Path(url.strip().rstrip("/").removesuffix(".git")).name
            dest_path = str(Path(parent_dir) / repo_folder)
            self.log(f"> {t('cloning_msg', url=url.strip())}")

            def clone_job():
                ok_c, msg_c = clone_repo(url.strip(), dest=dest_path, cwd=parent_dir)
                return ok_c, [msg_c]

            def on_cloned(ok_c):
                if ok_c and is_git_repo(dest_path):
                    self._switch_to_repo_path(dest_path)

            self._run_in_background(clone_job, on_cloned)

        browse_act.triggered.connect(do_browse)
        clone_act.triggered.connect(do_clone)
        menu.exec(self.btn_repo_switch.mapToGlobal(self.btn_repo_switch.rect().bottomLeft()))

    def _check_remote_freshness_async(self):
        """后台静默检查远端更新"""
        def fetch_job():
            ok, _behind = self.engine.fetch_remote_status()
            return ok, []

        self._fetch_worker = GitTaskThread(fetch_job)
        self._fetch_worker.finished_signal.connect(lambda ok, _logs: self.refresh_status() if ok else None)
        self._fetch_worker.start()

    def _action_open_web(self):
        web_url = self.engine.get_remote_web_url()
        if not web_url:
            alert_dark_dialog(self, "FoolGit", t("gui_no_web_remote"))
            return
        webbrowser.open(web_url)
        self.log(f"> 🌐 {web_url}")

    def _action_create_pr(self):
        pr_url = self.engine.get_pr_compare_url()
        if pr_url:
            webbrowser.open(pr_url)
            self.log(f"> 🔀 {pr_url}")

    def apply_language(self, lang: str):
        """应用语言并刷新所有控件文字"""
        self.config_mgr.set_language(lang)
        self.btn_lang.setText(t("lang_toggle_btn"))
        self.btn_refresh.setToolTip(t("gui_refresh_btn"))
        self.btn_open_web.setToolTip(t("gui_open_remote_web"))
        self.btn_create_pr.setText(t("gui_create_pr_btn"))
        self.lbl_sync_title.setText(t("gui_commit_section"))
        self.txt_commit.setPlaceholderText(t("gui_commit_placeholder"))
        self.btn_auto_msg.setText(t("gui_auto_msg_chip"))
        self.lbl_changes_hint.setText(t("gui_workspace_changes"))
        self.lbl_empty_changes.setText(t("gui_workspace_clean"))
        self.btn_actions.setText(t("gui_workspace_actions"))
        self.btn_pull.setText(t("preset_pull_name"))
        self._update_selection_summary()
        self.txt_inline_diff.setPlaceholderText(t("gui_preview_empty"))
        self.btn_conflict_rescue.setText("🚑  " + t("gui_conflict_rescue"))
        self.btn_sync.setText(t("preset_sync_name"))
        self.lbl_act_section.setText(t("gui_quick_actions"))
        self.btn_settings.setText(t("settings_btn"))
        self.lbl_log_title.setText(t("gui_log_title"))
        self.btn_log_clear.setText(t("gui_log_clear"))
        self.btn_log_toggle.setText(t("gui_log_show") if self.txt_console.isHidden() else t("gui_log_hide"))
        self._render_quick_actions()
        self.refresh_status()

    def _toggle_language(self):
        self.apply_language("zh" if get_language() == "en" else "en")
        self.log(f"> {t('lang_changed')}")

    def _ensure_identity_gui(self) -> bool:
        has_id, _, _ = self.engine.check_git_identity()
        if has_id:
            return True
        name, ok1 = input_dark_dialog(self, t("identity_missing_title"), t("identity_name_prompt"))
        if not ok1 or not name.strip():
            return False
        email, ok2 = input_dark_dialog(self, t("identity_missing_title"), t("identity_email_prompt"))
        if not ok2 or not email.strip():
            return False
        ok_save, msg = self.engine.set_git_identity(name, email)
        self.log(f"> {msg}")
        return ok_save

    def _action_sync(self):
        """触发一键保存并同步（含账号一致性校验 + 身份检查 + 排除项感知安全体检）"""
        if getattr(self, "_busy", False):
            return
        if not self._ensure_identity_gui():
            self.log(f"> {t('identity_skipped')}")
            return

        mismatch = self.engine.check_profile_mismatch()
        if mismatch:
            warn_msg = t(
                "account_mismatch_warn",
                local_email=mismatch["local_email"],
                profile_id=mismatch["profile_id"],
                profile_email=mismatch["profile_email"],
            )
            if not confirm_dark_dialog(self, "FoolGit", warn_msg, danger=True):
                self.log(f"> {t('cancelled')}")
                return

        exclude_paths = self._get_unchecked_paths()
        reviewed_paths = [
            self.changed_files_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.changed_files_list.count())
        ]
        risks = self.engine.check_sync_risks(exclude_paths=exclude_paths or None)
        if risks["has_risk"]:
            lines = [t("risk_warning_title"), ""] + GitEngine.format_risk_lines(risks)
            can_ignore = bool(risks["sensitive_files"] and not risks["detached_head"])
            action = risk_dark_dialog(
                self, t("gui_risk_confirm_title"), "\n".join(lines), can_ignore=can_ignore
            )
            if action == "ignore":
                for sf in risks["sensitive_files"]:
                    _, ign_msg = self.engine.append_to_gitignore(sf)
                    self.log(f"> {ign_msg}")
                self.refresh_status()
                self.log(f"> {t('sync_ignore_review')}")
                return
            elif action != "yes":
                self.log(f"> {t('cancelled')}")
                return

        user_msg = self.txt_commit.text().strip()
        self.log(f"\n> ─── {t('sync_banner')} ───")
        self.log(f"> {t('syncing')}")

        def job():
            return self.engine.one_click_sync(
                user_msg if user_msg else None,
                exclude_paths=exclude_paths if exclude_paths else None,
                reviewed_paths=reviewed_paths,
            )

        self._run_in_background(job, lambda ok: self.txt_commit.clear() if ok else None)

    def _action_pull(self):
        if getattr(self, "_busy", False):
            return
        self.log(f"\n> ─── {t('preset_pull_name')} ───")

        def job():
            ok, msg = self.engine.safe_pull()
            return ok, [msg]

        def on_pull_done(ok):
            if not ok:
                last_text = self.txt_console.toPlainText().splitlines()[-1] if self.txt_console.toPlainText() else ""
                if self.engine.is_pull_blocked_by_local_changes(last_text):
                    if confirm_dark_dialog(
                        self, "FoolGit",
                        t("pull_blocked_local") + "\n\n" + t("pull_auto_locker_prompt"),
                        danger=False,
                    ):
                        self._run_in_background(self.engine.auto_locker_pull)

        self._run_in_background(job, on_pull_done)

    def _action_status(self):
        info = self.engine.get_info()
        self.log(f"\n> ─── {t('status_title')} ───")
        if info["is_clean"]:
            self.log(f"  {t('clean_workspace')}")
        else:
            for f in info["staged"]:
                self.log(f"  [+] {f}")
            for f in info["modified"]:
                self.log(f"  [M] {f}")
            for f in info["untracked"]:
                self.log(f"  [?] {f}")
            for f in info.get("conflicts", []):
                self.log(f"  [!] {f}")
            stat = self.engine.get_diff_stat()
            if stat:
                self.log("\n" + stat)

    def _run_custom_command(self, raw_cmd: str):
        self.log(f"\n> ─── {t('custom_running', cmd=raw_cmd)} ───")
        args = parse_custom_git_args(raw_cmd)

        def job():
            res = run_git(args, cwd=self.engine.repo_path)
            lines = []
            if res.stdout:
                lines.append(res.stdout)
            if res.stderr:
                lines.append(res.stderr)
            lines.append(t("custom_ok") if res.success else t("custom_failed"))
            return res.success, lines

        self._run_in_background(job)

    def _setup_shortcuts(self):
        """注册常用桌面快捷键（刷新 / 同步 / 切换语言）"""
        QShortcut(QKeySequence("Ctrl+R"), self, self.refresh_status)
        QShortcut(QKeySequence("F5"), self, self.refresh_status)
        QShortcut(QKeySequence("Ctrl+Return"), self, self._action_sync)
        QShortcut(QKeySequence("Ctrl+L"), self, self._toggle_language)

    def _toggle_all_changed_files(self):
        """一键全选 / 取消全选改动文件"""
        if self.changed_files_list.count() == 0:
            return
        any_unchecked = any(
            self.changed_files_list.item(i).checkState() == Qt.CheckState.Unchecked
            for i in range(self.changed_files_list.count())
        )
        new_state = Qt.CheckState.Checked if any_unchecked else Qt.CheckState.Unchecked
        self.changed_files_list.blockSignals(True)
        for i in range(self.changed_files_list.count()):
            self.changed_files_list.item(i).setCheckState(new_state)
        self.changed_files_list.blockSignals(False)
        self._update_selection_summary()

    def _update_selection_summary(self, _item=None):
        total = self.changed_files_list.count()
        selected = total - len(self._get_unchecked_paths())
        self.lbl_selection_summary.setText(t("gui_selection_count", selected=selected, total=total))
        self.lbl_selection_summary.setVisible(total > 0)
        self.btn_toggle_all_files.setText(t("gui_clear_selection") if selected == total else t("gui_select_all"))

    def _refresh_changed_files_strip(self, info: dict):
        """更新主界面极简改动文件勾选条（工作区干净时自动隐藏）"""
        unchecked = set(self._get_unchecked_paths())
        selected = self.changed_files_list.currentItem()
        selected_path = selected.data(Qt.ItemDataRole.UserRole) if selected else None
        self.changed_files_list.blockSignals(True)
        self.changed_files_list.clear()
        self._update_selection_summary()
        if not info["status_ok"]:
            self.changed_files_list.blockSignals(False)
            self.lbl_empty_changes.setText(t("gui_status_unavailable"))
            self.lbl_empty_changes.show()
            self.btn_toggle_all_files.hide()
            self.changed_files_list.hide()
            self._show_inline_diff(None)
            return
        self.lbl_empty_changes.setText(t("gui_workspace_clean"))
        if info["is_clean"]:
            self.changed_files_list.blockSignals(False)
            self.lbl_empty_changes.show()
            self.btn_toggle_all_files.hide()
            self._show_inline_diff(None)
            self.changes_hdr_widget.show()
            self.changed_files_list.hide()
            return

        entries = (
            [("!", f, "#F87171") for f in info.get("conflicts", [])]
            + [("S", f, "#65C6A7") for f in info.get("staged", [])]
            + [("M", f, "#FBBF24") for f in info.get("modified", [])]
            + [("?", f, "#38BDF8") for f in info.get("untracked", [])]
        )
        seen = set()
        for tag, fpath, color_hex in entries:
            if fpath in seen:
                continue
            seen.add(fpath)
            item = QListWidgetItem(f"[{tag}]  {fpath}")
            item.setData(Qt.ItemDataRole.UserRole, fpath)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked if fpath in unchecked else Qt.CheckState.Checked)
            item.setForeground(QColor(color_hex))
            self.changed_files_list.addItem(item)

        self.changed_files_list.blockSignals(False)
        self._update_selection_summary()
        self.lbl_empty_changes.hide()
        self.btn_toggle_all_files.show()
        self.changes_hdr_widget.show()
        self.changed_files_list.show()
        selected_row = next((i for i in range(self.changed_files_list.count())
                             if self.changed_files_list.item(i).data(Qt.ItemDataRole.UserRole) == selected_path), 0)
        if self.changed_files_list.count():
            self.changed_files_list.setCurrentRow(selected_row)
            self._show_inline_diff(self.changed_files_list.currentItem())

    def _toggle_console_visibility(self):
        """折叠/展开底部终端活动日志"""
        if self.txt_console.isHidden():
            self.txt_console.show()
            self.btn_log_clear.show()
            self.btn_log_toggle.setText(t("gui_log_hide"))
        else:
            self.txt_console.hide()
            self.btn_log_clear.hide()
            self.btn_log_toggle.setText(t("gui_log_show"))

    def _show_changed_file_menu(self, pos):
        """右键单文件快捷菜单：预览差异 / 加入 .gitignore / 丢弃此文件修改"""
        item = self.changed_files_list.itemAt(pos)
        if not item:
            return
        fpath = item.data(Qt.ItemDataRole.UserRole)
        if not fpath:
            return
        menu = QMenu(self)
        act_diff = menu.addAction("🔍  " + t("quick_file_opt_diff"))
        act_ign = menu.addAction("🚫  " + t("quick_file_opt_ignore"))
        act_disc = menu.addAction("🗑️  " + t("quick_file_opt_discard"))
        chosen = menu.exec(self.changed_files_list.mapToGlobal(pos))
        if chosen == act_diff:
            self._preview_changed_file_item(item)
        elif chosen == act_ign:
            _, msg = self.engine.append_to_gitignore(fpath)
            self.log(f"> {msg}")
            self.refresh_status()
        elif chosen == act_disc:
            if confirm_dark_dialog(self, "FoolGit", t("discard_file_confirm", target=fpath)):
                _, msg = self.engine.undo_action("discard_file", target=fpath)
                self.log(f"> {msg}")
                self.refresh_status()

    def _preview_changed_file_item(self, item: QListWidgetItem):
        fpath = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not fpath:
            return
        raw = self.engine.get_diff(file_path=fpath, color=False) or self.engine.get_diff(staged=True, file_path=fpath, color=False)
        dlg = create_dark_dialog(self, fpath, 660, 440, fixed=False)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(16, 14, 16, 14)
        txt = QTextEdit()
        txt.setObjectName("LogConsole")
        txt.setReadOnly(True)
        txt.setFont(QFont("Menlo", 12))
        render_diff_html(txt, raw, t("no_diff"))
        lay.addWidget(txt)
        dlg.exec()

    def _on_branch_changed(self, branch_name: str):
        if not branch_name:
            return
        ok, msg = self.engine.switch_branch(branch_name)
        self.log(f"> {msg}")
        if not ok and self.engine.is_checkout_blocked_by_local_changes(msg):
            if confirm_dark_dialog(
                self, "FoolGit",
                t("switch_blocked_local") + "\n\n" + t("switch_auto_locker_prompt"),
                danger=False,
            ):
                self._run_in_background(lambda: self.engine.auto_locker_switch(branch_name))
                return
        self.refresh_status()

    def _action_new_branch(self):
        text, ok = input_dark_dialog(self, t("gui_branch_create_btn"), t("new_branch_prompt"))
        if ok and text.strip():
            _, b_msg = self.engine.create_and_switch_branch(text.strip())
            self.log(f"> {b_msg}")
            self.refresh_status()

    def closeEvent(self, event):
        """Do not destroy a running Git worker when the window closes."""
        running = [getattr(self, attr, None) for attr in ("worker", "_fetch_worker")]
        running = [thread for thread in running if thread is not None and thread.isRunning()]
        if running:
            event.ignore()
            if not getattr(self, "_close_pending", False):
                self._close_pending = True
                self.log(t("gui_wait_to_close"))
                if self.txt_console.isHidden():
                    self._toggle_console_visibility()
                for thread in running:
                    thread.finished.connect(lambda: QTimer.singleShot(0, self.close))
            return
        super().closeEvent(event)

    def _handle_non_git_repo(self):
        try:
            is_system_root = Path(self.target_dir).resolve() in (Path("/"), Path.home())
        except OSError:
            is_system_root = True

        if is_system_root:
            if confirm_dark_dialog(self, t("gui_welcome_title"), t("gui_welcome_pick_msg"), danger=False):
                chosen = QFileDialog.getExistingDirectory(self, t("gui_browse_folder"), str(Path.home()))
                if chosen:
                    self.target_dir = chosen
            return

        if confirm_dark_dialog(self, "FoolGit", t("non_git_gui_prompt"), danger=False):
            res = run_git(["init"], cwd=self.target_dir)
            if res.success:
                alert_dark_dialog(self, "FoolGit", t("non_git_init_ok"))
            else:
                alert_dark_dialog(self, "FoolGit", t("non_git_init_fail", error=res.stderr), is_error=True)


def launch_gui(target_dir: str = "."):
    """启动 PyQt6 极简图形应用（含全局异常保护钩子）"""
    os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
    app = QApplication(sys.argv)
    app.setFont(QFont("Helvetica Neue" if sys.platform == "darwin" else "Helvetica", 12))
    app.setStyleSheet(DARK_QSS)

    window = FoolGitMainWindow(target_dir=target_dir)

    def _global_excepthook(exc_type, exc_value, _exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, _exc_tb)
            return
        err_str = f"{exc_type.__name__}: {exc_value}"
        try:
            window.log(f"❌ {err_str}")
            alert_dark_dialog(window, "FoolGit Error", err_str, is_error=True)
        except Exception:
            sys.__excepthook__(exc_type, exc_value, _exc_tb)

    sys.excepthook = _global_excepthook
    window.show()
    sys.exit(app.exec())
