"""Dunkles, warmes Theme (angelehnt an die Claude-App)."""

BG = "#262624"
SIDEBAR = "#1f1e1d"
PANEL = "#30302e"
BORDER = "#3e3e3a"
TEXT = "#ece9e1"
MUTED = "#a3a097"
ACCENT = "#d97757"
ACCENT_HOVER = "#e58a6c"
USER_BUBBLE = "#3a3936"

STYLESHEET = f"""
* {{
    font-family: "Segoe UI", sans-serif;
    font-size: 10.5pt;
    color: {TEXT};
}}
QDialog, QMainWindow, QWidget#mainArea, QScrollArea, QWidget#chatContainer {{
    background: {BG};
}}
QWidget#sidebar {{
    background: {SIDEBAR};
    border-right: 1px solid {BORDER};
}}
QLabel#appTitle {{
    font-size: 14pt;
    font-weight: 600;
    padding: 6px 4px;
}}
QLabel#muted, QLabel#folderLabel {{
    color: {MUTED};
    font-size: 9pt;
}}
QLabel#chatTitle {{
    font-size: 12pt;
    font-weight: 600;
}}
QLabel#emptyTitle {{
    font-size: 22pt;
    font-family: Georgia, "Times New Roman", serif;
    color: {TEXT};
}}
QTreeWidget {{
    background: transparent;
    border: none;
    outline: 0;
}}
QTreeWidget::item {{
    padding: 5px 4px;
    border-radius: 6px;
}}
QTreeWidget::item:hover {{
    background: #2c2b29;
}}
QTreeWidget::item:selected {{
    background: #3a3936;
    color: {TEXT};
}}
QPushButton {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 12px;
}}
QPushButton:hover {{
    background: #3a3a37;
}}
QPushButton#primary {{
    background: {ACCENT};
    border: none;
    color: white;
    font-weight: 600;
}}
QPushButton#primary:hover {{
    background: {ACCENT_HOVER};
}}
QPushButton#primary:disabled {{
    background: #5a4a43;
    color: #bbb;
}}
QPushButton#flat {{
    background: transparent;
    border: none;
    text-align: left;
    padding: 6px 8px;
}}
QPushButton#flat:hover {{
    background: #2c2b29;
}}
QFrame#inputBox {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QPlainTextEdit#input {{
    background: transparent;
    border: none;
    padding: 4px;
}}
QLineEdit, QPlainTextEdit, QComboBox, QDoubleSpinBox, QSpinBox {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 5px;
    selection-background-color: {ACCENT};
}}
QComboBox QAbstractItemView {{
    background: {PANEL};
    border: 1px solid {BORDER};
    selection-background-color: #45443f;
}}
QFrame#userBubble {{
    background: {USER_BUBBLE};
    border-radius: 12px;
}}
QFrame#assistantBubble {{
    background: transparent;
}}
QFrame#toolNote {{
    background: #2b2a28;
    border: 1px solid {BORDER};
    border-radius: 8px;
}}
QPushButton#toolHeader {{
    background: transparent;
    border: none;
    color: {MUTED};
    font-family: Consolas, monospace;
    font-size: 9pt;
    text-align: left;
}}
QPlainTextEdit#toolResult {{
    background: #1f1e1d;
    font-family: Consolas, monospace;
    font-size: 9pt;
    color: {MUTED};
}}
QFrame#contextPanel {{
    background: {SIDEBAR};
    border-left: 1px solid {BORDER};
}}
QWidget#contextBody {{
    background: {SIDEBAR};
}}
QLabel#itemLabel {{
    font-size: 9pt;
}}
QPushButton:checked {{
    background: #4a3329;
    border: 1px solid {ACCENT};
}}
QFrame#kbRow {{
    background: #2b2a28;
    border: 1px solid {BORDER};
    border-radius: 8px;
}}
QFrame#kbRow:hover {{
    border-color: {ACCENT};
}}
QTabWidget#rightTabs::pane {{
    border: none;
    border-left: 1px solid {BORDER};
    background: {SIDEBAR};
}}
QTabWidget#rightTabs > QTabBar::tab {{
    background: {SIDEBAR};
    color: {MUTED};
    padding: 8px 18px;
    border: none;
    border-bottom: 2px solid transparent;
}}
QTabWidget#rightTabs > QTabBar::tab:selected {{
    color: {TEXT};
    border-bottom: 2px solid {ACCENT};
}}
QFrame#pcOverlay {{
    background: #2b2a28;
    border: 2px solid {ACCENT};
    border-radius: 12px;
}}
QPushButton#actionBtn {{
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 0;
    color: {MUTED};
}}
QPushButton#actionBtn:hover {{
    background: #3a3936;
}}
QPushButton#actionBtn:checked {{
    background: #4a3329;
}}
QWidget#pinsBar {{
    background: {SIDEBAR};
    border-bottom: 1px solid {BORDER};
}}
QPushButton#micBtn {{
    background: transparent;
    border: 1px solid {BORDER};
    border-radius: 8px;
    font-size: 12pt;
}}
QPushButton#micBtn:hover {{
    background: #3a3936;
}}
QPushButton#micBtnRec {{
    background: #8a2e22;
    border: 1px solid #e06c5a;
    border-radius: 8px;
    color: white;
    font-weight: 600;
    padding: 0 10px;
}}
QFrame#thinkNote {{
    background: transparent;
    border: 1px dashed {BORDER};
    border-radius: 8px;
}}
QFrame#questionCard {{
    background: #33302b;
    border: 1px solid {ACCENT};
    border-radius: 12px;
}}
QLabel#questionTitle {{
    color: {ACCENT};
    font-weight: 600;
}}
QPushButton#optionBtn {{
    text-align: left;
    padding: 8px 12px;
    background: #2b2a28;
}}
QPushButton#optionBtn:hover {{
    border-color: {ACCENT};
}}
QPushButton#optionBtn[chosen="true"] {{
    border: 1px solid {ACCENT};
    background: #4a3329;
    color: white;
}}
QLabel#noticeLabel {{
    color: #e0b04a;
    font-size: 9pt;
}}
QLabel#errorLabel {{
    color: #ff8f7a;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
}}
QScrollBar::handle:vertical {{
    background: #4a4945;
    border-radius: 5px;
    min-height: 30px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    height: 0;
}}
QSplitter::handle {{
    background: {BORDER};
}}
QMenu {{
    background: {PANEL};
    border: 1px solid {BORDER};
}}
QMenu::item:selected {{
    background: #45443f;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
}}
QFrame#systemBar {{
    background: {SIDEBAR};
    border-bottom: 1px solid {BORDER};
}}
QLabel#meterTitle {{
    color: {MUTED};
    font-size: 8.5pt;
}}
QLabel#meterValue {{
    font-size: 8.5pt;
    font-weight: 600;
}}
QProgressBar#meterBar, QProgressBar#dlBar {{
    background: #3a3936;
    border: none;
    border-radius: 2px;
}}
QProgressBar#meterBar::chunk {{
    background: #7fb069;
    border-radius: 2px;
}}
QProgressBar#meterBar[level="mid"]::chunk {{
    background: #e0b04a;
}}
QProgressBar#meterBar[level="high"]::chunk {{
    background: #e06c5a;
}}
QProgressBar#dlBar::chunk {{
    background: {ACCENT};
    border-radius: 2px;
}}
QFrame#card {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame#modelRow {{
    background: #2b2a28;
    border: 1px solid {BORDER};
    border-radius: 8px;
}}
QLabel#sectionTitle {{
    font-size: 12pt;
    font-weight: 600;
    padding-top: 10px;
}}
QLabel#groupTitle {{
    color: {MUTED};
    font-size: 9pt;
    font-weight: 600;
    padding-top: 6px;
}}
QPushButton#chip {{
    background: #2b2a28;
    border: 1px solid {BORDER};
    border-radius: 14px;
    padding: 5px 12px;
}}
QPushButton#chip:hover {{
    background: #3a3936;
}}
QPushButton#chip:checked {{
    background: #4a3329;
    border: 1px solid {ACCENT};
    color: white;
}}
QLabel#tagPill {{
    background: #353431;
    border-radius: 9px;
    padding: 1px 8px;
    color: #c9c5bb;
    font-size: 8.5pt;
}}
QLabel#starTag {{
    background: #4a3329;
    border: 1px solid {ACCENT};
    border-radius: 9px;
    padding: 1px 8px;
    color: #ffd9c9;
    font-size: 8.5pt;
    font-weight: 600;
}}
QToolTip {{
    background: #3a3936;
    color: {TEXT};
    border: 1px solid #5a5953;
    padding: 6px;
    font-size: 10pt;
}}
QLabel#infoIcon {{
    color: {ACCENT};
    font-size: 11pt;
    font-weight: 600;
}}
QLabel#infoIcon:hover {{
    color: {ACCENT_HOVER};
}}
"""
