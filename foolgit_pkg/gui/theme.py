"""
FoolGit 暗黑极简程序员主题与样式工具模块 (Dark/Charcoal Minimalist Theme)
"""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QDialog

DARK_QSS = """
QMainWindow, QWidget#MainWidget {
    background-color: #0E0F13;
    color: #F3F4F6;
    font-family: "Helvetica Neue", Helvetica, Arial;
}

QFrame.CardFrame {
    background-color: #191B22;
    border: 1px solid #272A34;
    border-radius: 12px;
}

QFrame#ContextBar {
    background-color: #15171D;
    border: 1px solid #242730;
    border-radius: 10px;
}

QPushButton#ToolButton {
    background-color: #1A1C23;
    color: #9CA3AF;
    border: 1px solid #272A34;
    border-radius: 7px;
    padding: 4px 10px;
    font-size: 11.5px;
    font-weight: 600;
}

QPushButton#ToolButton:hover {
    background-color: #252832;
    color: #F3F4F6;
    border-color: #3A3F4E;
}

QFrame.TerminalFrame {
    background-color: #0A0B0E;
    border: 1px solid #20232C;
    border-radius: 10px;
}

QProgressBar#SyncProgress {
    background-color: #222530;
    border: none;
    border-radius: 2px;
    max-height: 4px;
    min-height: 4px;
}

QProgressBar#SyncProgress::chunk {
    background-color: #10B981;
    border-radius: 2px;
}

QToolTip {
    background-color: #1F222B;
    color: #F3F4F6;
    border: 1px solid #323644;
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 11px;
}

QMenu {
    background-color: #1C1D21;
    color: #E5E7EB;
    border: 1px solid #2E3038;
    border-radius: 8px;
    padding: 4px;
}

QMenu::item {
    padding: 6px 14px;
    border-radius: 5px;
}

QMenu::item:selected {
    background-color: #2A2D34;
    color: #10B981;
}

QLabel {
    color: #F3F4F6;
    font-size: 13px;
}

QLabel.Muted {
    color: #8C8F99;
    font-size: 11px;
}

QLabel.SectionTitle {
    color: #8C8F99;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.5px;
}

/* 按钮基础样式 */
QPushButton {
    background-color: #27282D;
    color: #E4E7EB;
    border: 1px solid #36373E;
    border-radius: 7px;
    padding: 8px 14px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #32333A;
    border-color: #4A4B54;
    color: #FFFFFF;
}

QPushButton:pressed {
    background-color: #1F2024;
}

QPushButton:disabled {
    background-color: #1B1C20;
    color: #555863;
    border-color: #25262C;
}

/* 一键同步按钮 (Emerald Accent) */
QPushButton#SyncButton {
    background-color: #10B981;
    color: #FFFFFF;
    border: 1px solid #059669;
    font-size: 14px;
    font-weight: 700;
    padding: 12px 20px;
    border-radius: 8px;
}

QPushButton#SyncButton:hover {
    background-color: #059669;
    border-color: #047857;
}

QPushButton#SyncButton:pressed {
    background-color: #047857;
}

QPushButton#SyncButton:disabled {
    background-color: #14533D;
    color: #9CA3AF;
    border-color: #114231;
}

/* 后悔药/危险按钮 (Danger Accent) */
QPushButton#UndoButton {
    background-color: #2A1D20;
    color: #F87171;
    border: 1px solid #4D2529;
}

QPushButton#UndoButton:hover {
    background-color: #3B2227;
    border-color: #6E3036;
    color: #FCA5A5;
}

/* 语言切换标签按钮 */
QPushButton#LangButton {
    background-color: #1E2024;
    color: #9CA3AF;
    border: 1px solid #2E3036;
    padding: 4px 10px;
    font-size: 11px;
    border-radius: 6px;
}

QPushButton#LangButton:hover {
    background-color: #2A2C33;
    color: #FFFFFF;
    border-color: #3F424A;
}

/* 输入框 */
QLineEdit {
    background-color: #121316;
    border: 1px solid #2D2E35;
    border-radius: 7px;
    padding: 9px 12px;
    color: #F3F4F6;
    font-size: 13px;
    selection-background-color: #2563EB;
}

QLineEdit:focus {
    border: 1px solid #3B82F6;
    background-color: #16171B;
}

/* 下拉菜单 */
QComboBox {
    background-color: #222328;
    color: #E4E7EB;
    border: 1px solid #32333A;
    border-radius: 6px;
    padding: 5px 10px;
    font-size: 12px;
    font-weight: 600;
}

QComboBox:hover {
    border-color: #44454E;
}

QComboBox::drop-down {
    border: none;
    width: 20px;
}

QComboBox QAbstractItemView {
    background-color: #1C1D21;
    color: #E4E7EB;
    border: 1px solid #32333A;
    selection-background-color: #2B2C32;
    selection-color: #FFFFFF;
    outline: none;
    padding: 4px;
}

/* 控制台日志窗口 */
QTextEdit#LogConsole {
    background-color: #0A0A0C;
    color: #A7F3D0;
    border: none;
    font-family: Menlo, Monaco, Courier, monospace;
    font-size: 11.5px;
    line-height: 1.4;
    padding: 8px;
}

/* 列表控件 */
QListWidget {
    background-color: #0A0A0C;
    border: 1px solid #2B2C32;
    border-radius: 8px;
    color: #E4E7EB;
    padding: 4px;
}

QListWidget::item {
    padding: 6px 10px;
    border-radius: 5px;
}

QListWidget::item:selected {
    background-color: #27282D;
    color: #FFFFFF;
}

QListWidget::item:hover {
    background-color: #1F2024;
}

/* 极简暗黑滚动条 */
QScrollBar:vertical {
    background: #121316;
    width: 8px;
    border-radius: 4px;
}

QScrollBar::handle:vertical {
    background: #2E3038;
    min-height: 24px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #40434E;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

/* 状态胶囊 */
QLabel#StatusPill {
    padding: 4px 10px;
    border-radius: 6px;
    font-size: 11px;
    font-weight: 700;
}
/* Workspace surfaces */
QFrame#ChangesPane, QFrame#DiffPane {
    background-color: #17191f;
    border: 1px solid #2b2e38;
    border-radius: 10px;
}
QLabel.PaneTitle {
    color: #e6e9f0;
    font-size: 15px;
    font-weight: 600;
}
QListWidget#ChangesList {
    background-color: #13151a;
    border: 1px solid #272a32;
    border-radius: 7px;
    padding: 3px;
}
QListWidget#ChangesList::item {
    padding: 8px 6px;
    border-radius: 4px;
}
QListWidget#ChangesList::item:selected {
    background-color: #263b38;
    color: #e6f4ef;
}
QTextEdit#DiffView {
    background-color: #101217;
    color: #d7dce5;
    border: 1px solid #272a32;
    border-radius: 7px;
    padding: 10px;
    selection-background-color: #30524c;
}
QSplitter#Workspace::handle {
    background: transparent;
    width: 10px;
}
QPushButton#SyncButton {
    background-color: #35c99a;
    color: #10251e;
    border: 1px solid #35c99a;
    padding: 10px 14px;
}
QPushButton#SyncButton:hover {
    background-color: #59dbb1;
}
QPushButton#SyncButton:disabled {
    background-color: #234b3e;
    color: #a4b9b1;
}
"""


def get_logo_path(variant: str = "dark"):
    """返回项目 Logo 图片路径（优先读取包内 assets/，回退到仓库根目录 pics/）"""
    from pathlib import Path

    pkg_dir = Path(__file__).resolve().parent.parent
    candidates = [
        pkg_dir / "assets" / f"{variant}.png",
        pkg_dir.parent / "pics" / f"{variant}.png",
    ]
    for p in candidates:
        if p.is_file():
            return p
    return None


def create_app_icon() -> QIcon:
    """加载项目 Logo 图标，缺失时回退为极简暗黑科技风绘制图标"""
    logo_path = get_logo_path("dark")
    if logo_path is not None:
        icon = QIcon(str(logo_path))
        if not icon.isNull():
            return icon

    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#10B981"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(4, 4, 56, 56, 14, 14)
    painter.setPen(QColor("#121316"))
    painter.setFont(QFont("Helvetica", 30, QFont.Weight.Bold))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "⚡")
    painter.end()
    return QIcon(pixmap)


def create_dark_dialog(parent, title: str, width: int, height: int, fixed: bool = True) -> QDialog:
    """创建统一暗黑极简风格的模态弹窗"""
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    if fixed:
        dialog.setFixedSize(width, height)
    else:
        dialog.resize(width, height)
    dialog.setStyleSheet("background-color: #1C1D21; color: #F3F4F6;")
    return dialog


def render_diff_html(widget, raw_diff: str, empty_msg: str = "") -> None:
    """Render a diff while preserving indentation and literal source text."""
    from PyQt6.QtGui import QTextCharFormat, QTextCursor

    widget.clear()
    cursor = QTextCursor(widget.document())
    if not raw_diff:
        cursor.insertText(empty_msg)
        return
    lines = raw_diff.splitlines()
    for index, line in enumerate(lines):
        fmt = QTextCharFormat()
        if line.startswith(("+++", "---")):
            color = "#a3adbd"
        elif line.startswith("+"):
            color = "#5ed7ad"
        elif line.startswith("-"):
            color = "#f38888"
        elif line.startswith("@@"):
            color = "#79b8f3"
        else:
            color = "#d1d5db"
        fmt.setForeground(QColor(color))
        cursor.insertText(line + ("\n" if index < len(lines) - 1 else ""), fmt)
    cursor.movePosition(QTextCursor.MoveOperation.Start)
    widget.setTextCursor(cursor)


def _build_dark_modal(parent, title: str, message: str, min_width: int = 420, text_color: str = "#F3F4F6"):
    """构建统一样式的暗黑圆角弹窗骨架，供确认框与提示框复用。"""
    from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel

    dlg = create_dark_dialog(parent, title, min_width, 160, fixed=False)
    dlg.setMinimumWidth(min_width)
    dlg.setStyleSheet("background-color: #1C1D21; color: #F3F4F6; border-radius: 10px;")

    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(24, 24, 24, 20)
    layout.setSpacing(16)

    lbl = QLabel(message)
    lbl.setWordWrap(True)
    lbl.setStyleSheet(f"color: {text_color}; font-size: 14px;")
    layout.addWidget(lbl)

    btn_row = QHBoxLayout()
    btn_row.setSpacing(10)
    btn_row.addStretch()
    layout.addLayout(btn_row)
    return dlg, btn_row


def confirm_dark_dialog(parent, title: str, message: str, danger: bool = True) -> bool:
    """Sprint C Task 5: 统一暗黑圆角确认框，替代原生 QMessageBox.question。
    返回 True = 用户点击「确定」，False = 点击「取消」或关闭弹窗。
    """
    from PyQt6.QtWidgets import QPushButton
    from foolgit_pkg.i18n import t

    dlg, btn_row = _build_dark_modal(parent, title, message, min_width=440)

    btn_cancel = QPushButton(t("gui_dark_confirm_no"))
    btn_cancel.setFixedHeight(34)
    btn_cancel.setStyleSheet(
        "QPushButton { background-color: #2B2C32; color: #9CA3AF; border-radius: 8px; "
        "font-size: 13px; padding: 0 20px; }"
        "QPushButton:hover { background-color: #35363D; }"
    )

    ok_bg = "#EF4444" if danger else "#3B82F6"
    ok_hover = "#DC2626" if danger else "#2563EB"
    btn_ok = QPushButton(t("gui_dark_confirm_yes"))
    btn_ok.setFixedHeight(34)
    btn_ok.setStyleSheet(
        f"QPushButton {{ background-color: {ok_bg}; color: #fff; border-radius: 8px; "
        f"font-size: 13px; font-weight: bold; padding: 0 20px; }}"
        f"QPushButton:hover {{ background-color: {ok_hover}; }}"
    )

    btn_row.addWidget(btn_cancel)
    btn_row.addWidget(btn_ok)

    result = [False]

    def _ok():
        result[0] = True
        dlg.accept()

    btn_ok.clicked.connect(_ok)
    btn_cancel.clicked.connect(dlg.reject)
    dlg.adjustSize()
    dlg.exec()
    return result[0]


def alert_dark_dialog(parent, title: str, message: str, is_error: bool = False) -> None:
    """统一暗黑圆角提示框，替代原生 QMessageBox.information / QMessageBox.critical。"""
    from PyQt6.QtWidgets import QPushButton
    from foolgit_pkg.i18n import t

    text_color = "#FCA5A5" if is_error else "#F3F4F6"
    dlg, btn_row = _build_dark_modal(parent, title, message, min_width=420, text_color=text_color)

    btn_ok = QPushButton(t("gui_dark_info_ok"))
    btn_ok.setFixedHeight(34)
    btn_ok.setStyleSheet(
        "QPushButton { background-color: #3B82F6; color: #fff; border-radius: 8px; "
        "font-size: 13px; font-weight: bold; padding: 0 22px; }"
        "QPushButton:hover { background-color: #2563EB; }"
    )
    btn_ok.clicked.connect(dlg.accept)
    btn_row.addWidget(btn_ok)

    dlg.adjustSize()
    dlg.exec()


def risk_dark_dialog(parent, title: str, message: str, can_ignore: bool = False) -> str:
    """暗黑圆角同步风险提示框，替代原生 QMessageBox 警告弹窗。
    返回 'ignore'（加入 .gitignore 并继续）、'yes'（仍然同步）、或 'cancel'（取消）。
    """
    from PyQt6.QtWidgets import QPushButton
    from foolgit_pkg.i18n import t

    dlg, btn_row = _build_dark_modal(parent, title, message, min_width=480, text_color="#FDE68A")
    choice = ["cancel"]

    btn_cancel = QPushButton(t("gui_dark_confirm_no"))
    btn_cancel.setFixedHeight(34)
    btn_cancel.setStyleSheet(
        "QPushButton { background-color: #2B2C32; color: #9CA3AF; border-radius: 8px; "
        "font-size: 13px; padding: 0 18px; }"
        "QPushButton:hover { background-color: #35363D; }"
    )
    btn_cancel.clicked.connect(dlg.reject)
    btn_row.addWidget(btn_cancel)

    if can_ignore:
        btn_ign = QPushButton(t("gui_risk_ignore_btn"))
        btn_ign.setFixedHeight(34)
        btn_ign.setStyleSheet(
            "QPushButton { background-color: #10B981; color: #0B120F; border-radius: 8px; "
            "font-size: 13px; font-weight: bold; padding: 0 16px; }"
            "QPushButton:hover { background-color: #34D399; }"
        )

        def _ign():
            choice[0] = "ignore"
            dlg.accept()

        btn_ign.clicked.connect(_ign)
        btn_row.addWidget(btn_ign)

    btn_yes = QPushButton(t("gui_dark_confirm_yes"))
    btn_yes.setFixedHeight(34)
    btn_yes.setStyleSheet(
        "QPushButton { background-color: #D97706; color: #fff; border-radius: 8px; "
        "font-size: 13px; font-weight: bold; padding: 0 18px; }"
        "QPushButton:hover { background-color: #B45309; }"
    )

    def _yes():
        choice[0] = "yes"
        dlg.accept()

    btn_yes.clicked.connect(_yes)
    btn_row.addWidget(btn_yes)

    dlg.adjustSize()
    dlg.exec()
    return choice[0]


def input_dark_dialog(parent, title: str, prompt: str, default_text: str = "", placeholder: str = ""):
    """统一暗黑圆角文本输入框，替代原生 QInputDialog.getText。返回 (text, ok)。"""
    from PyQt6.QtWidgets import QLineEdit, QPushButton
    from foolgit_pkg.i18n import t

    dlg, btn_row = _build_dark_modal(parent, title, prompt, min_width=440)
    layout = dlg.layout()

    edit = QLineEdit(default_text)
    if placeholder:
        edit.setPlaceholderText(placeholder)
    edit.setStyleSheet(
        "QLineEdit { background-color: #111318; border: 1px solid #2F3340; border-radius: 8px; "
        "padding: 9px 12px; color: #F3F4F6; font-size: 13px; }"
        "QLineEdit:focus { border: 1px solid #3B82F6; }"
    )
    layout.insertWidget(1, edit)

    btn_cancel = QPushButton(t("gui_dark_confirm_no"))
    btn_cancel.setFixedHeight(34)
    btn_cancel.setStyleSheet(
        "QPushButton { background-color: #2B2C32; color: #9CA3AF; border-radius: 8px; "
        "font-size: 13px; padding: 0 18px; }"
        "QPushButton:hover { background-color: #35363D; }"
    )
    btn_ok = QPushButton(t("gui_dark_confirm_yes"))
    btn_ok.setFixedHeight(34)
    btn_ok.setStyleSheet(
        "QPushButton { background-color: #3B82F6; color: #fff; border-radius: 8px; "
        "font-size: 13px; font-weight: bold; padding: 0 20px; }"
        "QPushButton:hover { background-color: #2563EB; }"
    )
    btn_row.addWidget(btn_cancel)
    btn_row.addWidget(btn_ok)

    res = ["", False]

    def _accept():
        res[0] = edit.text()
        res[1] = True
        dlg.accept()

    edit.returnPressed.connect(_accept)
    btn_ok.clicked.connect(_accept)
    btn_cancel.clicked.connect(dlg.reject)
    edit.setFocus()
    dlg.adjustSize()
    dlg.exec()
    return res[0], res[1]


def select_dark_dialog(parent, title: str, prompt: str, items):
    """统一暗黑圆角列表选择框，替代原生 QInputDialog.getItem。返回 (selected_text, ok)。"""
    from PyQt6.QtWidgets import QListWidget, QPushButton
    from foolgit_pkg.i18n import t

    dlg, btn_row = _build_dark_modal(parent, title, prompt, min_width=480)
    layout = dlg.layout()

    lst = QListWidget()
    lst.setMaximumHeight(220)
    for item_text in items:
        lst.addItem(item_text)
    if lst.count() > 0:
        lst.setCurrentRow(0)
    layout.insertWidget(1, lst)

    btn_cancel = QPushButton(t("gui_dark_confirm_no"))
    btn_cancel.setFixedHeight(34)
    btn_cancel.setStyleSheet(
        "QPushButton { background-color: #2B2C32; color: #9CA3AF; border-radius: 8px; "
        "font-size: 13px; padding: 0 18px; }"
        "QPushButton:hover { background-color: #35363D; }"
    )
    btn_ok = QPushButton(t("gui_dark_confirm_yes"))
    btn_ok.setFixedHeight(34)
    btn_ok.setStyleSheet(
        "QPushButton { background-color: #3B82F6; color: #fff; border-radius: 8px; "
        "font-size: 13px; font-weight: bold; padding: 0 20px; }"
        "QPushButton:hover { background-color: #2563EB; }"
    )
    btn_row.addWidget(btn_cancel)
    btn_row.addWidget(btn_ok)

    res = ["", False]

    def _accept():
        curr = lst.currentItem()
        if curr:
            res[0] = curr.text()
            res[1] = True
            dlg.accept()

    lst.itemDoubleClicked.connect(lambda _it: _accept())
    btn_ok.clicked.connect(_accept)
    btn_cancel.clicked.connect(dlg.reject)
    dlg.adjustSize()
    dlg.exec()
    return res[0], res[1]
