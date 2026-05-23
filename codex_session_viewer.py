import argparse
import ctypes
import html
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


INDEX_LINE_RE = re.compile(
    r'"id":"(?P<id>[^"]+)".*?"thread_name":"(?P<name>.*?)".*?"updated_at":"(?P<updated>[^"]+)"'
)

UI_FONT_CANDIDATES = [
    "Microsoft YaHei UI",
    "Microsoft YaHei",
    "Segoe UI",
    "PingFang SC",
    "SimSun",
    "Arial",
]
CODE_FONT_CANDIDATES = [
    "Cascadia Mono",
    "Consolas",
    "JetBrains Mono",
    "Cascadia Code",
    "Courier New",
    "Microsoft YaHei UI",
    "Microsoft YaHei",
]
UI_FONT_STACK = '"Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI"'
CODE_FONT_STACK = '"Cascadia Mono", "Consolas", "Microsoft YaHei UI", "Microsoft YaHei"'


@dataclass
class ThreadRecord:
    thread_id: str
    title: str = ""
    updated_at: str = ""
    titles: list[str] = field(default_factory=list)
    cwd: str = ""
    rollout_path: str = ""
    archived: bool = False

    def merged_title(self) -> str:
        return self.title or (self.titles[-1] if self.titles else self.thread_id)


def default_codex_home() -> Path:
    env = os.environ.get("CODEX_HOME")
    if env:
        return Path(env)
    return Path.home() / ".codex"


def app_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def resource_path(*parts: str) -> Path:
    return app_root().joinpath(*parts)


def find_app_icon() -> Path | None:
    candidates = [
        resource_path("assets", "codex-viewer.ico"),
        resource_path("assets", "codex-viewer-256.png"),
        resource_path("assets", "codex-viewer-128.png"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def parse_iso_sort_key(value: str) -> tuple[int, str]:
    if not value:
        return (0, "")
    try:
        return (1, datetime.fromisoformat(value.replace("Z", "+00:00")).isoformat())
    except ValueError:
        return (1, value)


def parse_index_line(line: str) -> dict | None:
    line = line.strip()
    if not line:
        return None
    try:
        return json.loads(line)
    except json.JSONDecodeError:
        match = INDEX_LINE_RE.search(line)
        if not match:
            return None
        return {
            "id": match.group("id"),
            "thread_name": match.group("name"),
            "updated_at": match.group("updated"),
        }


def flatten_text_parts(content: list[dict]) -> str:
    parts: list[str] = []
    for item in content or []:
        text = item.get("text")
        if text:
            parts.append(text)
    return "\n".join(parts).strip()


def extract_conversation_items(rollout_path: Path) -> tuple[dict, list[dict]]:
    meta: dict = {}
    items: list[dict] = []
    with rollout_path.open("r", encoding="utf-8") as handle:
        for raw in handle:
            raw = raw.strip()
            if not raw:
                continue
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                continue
            entry_type = entry.get("type")
            payload = entry.get("payload", {})
            if entry_type == "session_meta":
                meta = payload
                continue
            if entry_type != "response_item":
                continue
            if payload.get("type") != "message":
                continue
            role = payload.get("role", "")
            if role not in {"user", "assistant"}:
                continue
            text = flatten_text_parts(payload.get("content", []))
            if not text:
                continue
            items.append(
                {
                    "timestamp": entry.get("timestamp", ""),
                    "role": role,
                    "phase": payload.get("phase", ""),
                    "text": text,
                }
            )
    return meta, items


def scan_rollouts(codex_home: Path) -> dict[str, tuple[str, bool]]:
    mapping: dict[str, tuple[str, bool]] = {}
    roots = [
        (codex_home / "sessions", False),
        (codex_home / "archived_sessions", True),
    ]
    for root, archived in roots:
        if not root.exists():
            continue
        for path in root.rglob("rollout-*.jsonl"):
            name = path.name
            parts = name[:-6].split("-")
            if len(parts) < 8:
                continue
            thread_id = "-".join(parts[-5:])
            mapping[thread_id] = (str(path), archived)
    return mapping


def load_threads(codex_home: Path) -> list[ThreadRecord]:
    index_path = codex_home / "session_index.jsonl"
    if not index_path.exists():
        raise FileNotFoundError(f"session_index.jsonl not found under {codex_home}")

    records: dict[str, ThreadRecord] = {}
    with index_path.open("r", encoding="utf-8") as handle:
        for raw in handle:
            parsed = parse_index_line(raw)
            if not parsed:
                continue
            thread_id = parsed.get("id", "").strip()
            if not thread_id:
                continue
            title = (parsed.get("thread_name") or "").strip()
            updated_at = (parsed.get("updated_at") or "").strip()
            record = records.setdefault(thread_id, ThreadRecord(thread_id=thread_id))
            if title and title not in record.titles:
                record.titles.append(title)
            if parse_iso_sort_key(updated_at) >= parse_iso_sort_key(record.updated_at):
                record.updated_at = updated_at
                if title:
                    record.title = title

    rollouts = scan_rollouts(codex_home)
    for thread_id, record in records.items():
        rollout_info = rollouts.get(thread_id)
        if rollout_info:
            rollout_path, archived = rollout_info
            record.rollout_path = rollout_path
            record.archived = archived
            try:
                meta, _ = extract_conversation_items(Path(rollout_path))
                record.cwd = meta.get("cwd", "")
            except OSError:
                pass

    return sorted(
        records.values(),
        key=lambda item: parse_iso_sort_key(item.updated_at),
        reverse=True,
    )


def summarize_check(codex_home: Path) -> str:
    threads = load_threads(codex_home)
    with_rollout = sum(1 for item in threads if item.rollout_path)
    archived = sum(1 for item in threads if item.archived)
    lines = [
        f"CODEX_HOME: {codex_home}",
        f"threads: {len(threads)}",
        f"threads_with_rollout: {with_rollout}",
        f"archived_threads: {archived}",
    ]
    for item in threads[:5]:
        lines.append(
            f"- {item.updated_at} | {item.merged_title()} | {item.thread_id} | cwd={item.cwd or '?'}"
        )
    return "\n".join(lines)


def group_label_for_cwd(cwd: str) -> str:
    if not cwd:
        return "Unknown"
    normalized = cwd.rstrip("\\/")
    leaf = Path(normalized).name
    return leaf or normalized


def format_display_time(value: str) -> str:
    if not value:
        return ""
    try:
        updated = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    return updated.strftime("%Y-%m-%d %H:%M")


def iso_to_local_display(value: str) -> str:
    if not value:
        return ""
    try:
        updated = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    return updated.astimezone().strftime("%Y-%m-%d %H:%M")


def css_font_stack_from_candidates(candidates: list[str], available: set[str]) -> str:
    chosen = [name for name in candidates if name in available]
    if not chosen:
        chosen = candidates[:1]
    return ", ".join(f'"{name}"' for name in chosen)


def apply_inline_code(text: str) -> str:
    return re.sub(
        r"`([^`]+)`",
        lambda m: (
            "<code style='background:#101214;color:#d7dee7;padding:1px 5px;border-radius:5px;"
            f"font-family:{CODE_FONT_STACK};'>"
            + html.escape(m.group(1))
            + "</code>"
        ),
        html.escape(text),
    )


def basic_markdown_to_html(text: str) -> str:
    lines = text.splitlines()
    parts: list[str] = []
    in_code = False
    code_lang = ""
    in_list = False
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        nonlocal paragraph
        if paragraph:
            joined = "<br>".join(apply_inline_code(line) for line in paragraph)
            parts.append(f"<p style='margin:0 0 12px 0;line-height:1.75;'>{joined}</p>")
            paragraph = []

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            parts.append("</ul>")
            in_list = False

    for line in lines:
        if line.startswith("```"):
            flush_paragraph()
            close_list()
            if not in_code:
                in_code = True
                code_lang = line[3:].strip()
                parts.append(
                    "<pre style='margin:10px 0 14px 0;padding:12px 14px;background:#111315;"
                    "border:1px solid #2b3137;border-radius:12px;overflow:auto;'>"
                )
                if code_lang:
                    parts.append(
                        f"<div style='color:#7aa2f7;font-size:12px;margin-bottom:8px;'>{html.escape(code_lang)}</div>"
                    )
                parts.append(
                    f"<code style='font-family:{CODE_FONT_STACK};color:#d8dee9;'>"
                )
            else:
                parts.append("</code></pre>")
                in_code = False
                code_lang = ""
            continue

        if in_code:
            parts.append(html.escape(line) + "\n")
            continue

        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            close_list()
            continue

        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            flush_paragraph()
            close_list()
            level = min(len(heading.group(1)), 6)
            title = apply_inline_code(heading.group(2))
            parts.append(
                f"<h{level} style='margin:10px 0 10px 0;color:#f4f7fa;line-height:1.35;'>{title}</h{level}>"
            )
            continue

        bullet = re.match(r"^[-*]\s+(.*)$", stripped)
        ordered = re.match(r"^\d+\.\s+(.*)$", stripped)
        if bullet or ordered:
            flush_paragraph()
            if not in_list:
                parts.append("<ul style='margin:0 0 12px 18px;padding:0;'>")
                in_list = True
            item_text = bullet.group(1) if bullet else ordered.group(1)
            parts.append(
                f"<li style='margin:4px 0;line-height:1.75;'>{apply_inline_code(item_text)}</li>"
            )
            continue

        close_list()
        paragraph.append(line)

    flush_paragraph()
    close_list()
    if in_code:
        parts.append("</code></pre>")
    return "".join(parts)


def assistant_markdown_to_html(text: str) -> str:
    try:
        import markdown  # type: ignore

        rendered = markdown.markdown(
            text,
            extensions=["fenced_code", "tables", "sane_lists", "nl2br", "codehilite"],
        )
        return enhance_task_list_html(rendered)
    except Exception:
        return enhance_task_list_html(basic_markdown_to_html(text))


def enhance_task_list_html(rendered_html: str) -> str:
    rendered_html = re.sub(
        r"<li>\s*\[ \]\s*(.*?)</li>",
        (
            "<li class='task-item'>"
            "<span class='task-box task-open'></span>"
            "<span class='task-text'>\\1</span>"
            "</li>"
        ),
        rendered_html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    rendered_html = re.sub(
        r"<li>\s*\[(x|X)\]\s*(.*?)</li>",
        (
            "<li class='task-item'>"
            "<span class='task-box task-done'>✓</span>"
            "<span class='task-text task-done-text'>\\2</span>"
            "</li>"
        ),
        rendered_html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return rendered_html


def render_message_body(item: dict) -> str:
    role = item["role"].lower()
    if role == "assistant":
        return assistant_markdown_to_html(item["text"])
    return html.escape(item["text"])


def conversation_to_html(meta: dict, items: list[dict]) -> str:
    sections = [
        """
        <html>
        <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
        body {
            background: #171717;
            color: #e8e6e3;
            font-family: """ + UI_FONT_STACK + """;
            margin: 0;
            padding: 0;
        }
        .page {
            padding: 14px 18px 24px 18px;
        }
        .meta-card {
            margin: 0 0 18px 0;
            padding: 14px 16px;
            background: #202225;
            border: 1px solid #2f3338;
            border-radius: 14px;
            color: #c7d0d8;
        }
        .meta-card div { margin: 2px 0; }
        .message-row {
            display: flex;
            margin: 0 0 16px 0;
        }
        .message-row.user { justify-content: flex-end; }
        .message-row.assistant { justify-content: flex-start; }
        .message-bubble {
            max-width: 82%;
            border-radius: 18px;
            border: 1px solid #2f3338;
            overflow: hidden;
            box-shadow: 0 8px 20px rgba(0, 0, 0, 0.12);
        }
        .message-row.user .message-bubble {
            background: linear-gradient(180deg, #133f5a 0%, #11354c 100%);
            border-color: #255673;
        }
        .message-row.assistant .message-bubble {
            background: #23262a;
        }
        .message-meta {
            padding: 10px 14px 0 14px;
            font-size: 12px;
            font-weight: 600;
            letter-spacing: 0.3px;
        }
        .message-row.user .message-meta { color: #7fd1ff; }
        .message-row.assistant .message-meta { color: #7fdc93; }
        .message-content {
            padding: 10px 14px 14px 14px;
            font-size: 14px;
            line-height: 1.78;
            color: #eef2f5;
        }
        .user-body {
            white-space: pre-wrap;
            word-break: break-word;
        }
        .assistant-body p { margin: 0 0 12px 0; line-height: 1.75; }
        .assistant-body h1, .assistant-body h2, .assistant-body h3,
        .assistant-body h4, .assistant-body h5, .assistant-body h6 {
            color: #f4f7fa;
            margin: 14px 0 10px 0;
            line-height: 1.35;
        }
        .assistant-body ul, .assistant-body ol {
            margin: 0 0 12px 22px;
            padding: 0;
        }
        .assistant-body li { margin: 4px 0; line-height: 1.75; }
        .assistant-body blockquote {
            margin: 12px 0;
            padding: 10px 14px;
            border-left: 4px solid #4db6ff;
            background: linear-gradient(180deg, #1b2329 0%, #1a2026 100%);
            color: #d6dde6;
            border-radius: 0 12px 12px 0;
        }
        .assistant-body blockquote p:last-child { margin-bottom: 0; }
        .assistant-body pre {
            margin: 10px 0 14px 0;
            padding: 14px 16px;
            background: linear-gradient(180deg, #111315 0%, #0d0f11 100%);
            border: 1px solid #2b3137;
            border-radius: 14px;
            overflow: auto;
            box-shadow: inset 0 1px 0 rgba(255,255,255,0.02);
        }
        .assistant-body code {
            background: #101214;
            color: #d7dee7;
            padding: 1px 5px;
            border-radius: 5px;
            font-family: """ + CODE_FONT_STACK + """;
        }
        .assistant-body a {
            color: #8cc9ff;
            text-decoration: none;
            border-bottom: 1px solid rgba(140, 201, 255, 0.35);
            padding-bottom: 1px;
        }
        .assistant-body a:hover {
            color: #b8deff;
            border-bottom-color: rgba(184, 222, 255, 0.75);
        }
        .assistant-body a[href^="http"]::after,
        .assistant-body a[href^="https"]::after {
            content: " ↗";
            font-size: 0.92em;
            color: #91c8ff;
        }
        .assistant-body pre code {
            background: transparent;
            padding: 0;
            border-radius: 0;
        }
        .assistant-body .codehilite {
            margin: 10px 0 14px 0;
            border: 1px solid #2b3137;
            border-radius: 14px;
            overflow: auto;
            background: #0d0f11;
        }
        .assistant-body .codehilite pre {
            margin: 0;
            border: none;
            border-radius: 0;
            background: transparent;
            box-shadow: none;
        }
        .assistant-body table {
            border-collapse: separate;
            border-spacing: 0;
            margin: 10px 0 14px 0;
            width: 100%;
            overflow: hidden;
            border-radius: 12px;
        }
        .assistant-body th, .assistant-body td {
            border-right: 1px solid #2f3338;
            border-bottom: 1px solid #2f3338;
            padding: 8px 10px;
            text-align: left;
        }
        .assistant-body th:first-child, .assistant-body td:first-child {
            border-left: 1px solid #2f3338;
        }
        .assistant-body tr:first-child th {
            border-top: 1px solid #2f3338;
        }
        .assistant-body th {
            background: #1d2328;
            color: #eef2f5;
        }
        .assistant-body tr:nth-child(even) td { background: #1b1f23; }
        .assistant-body tr:nth-child(odd) td { background: #20252a; }
        .assistant-body hr {
            border: none;
            border-top: 1px solid #2f3338;
            margin: 16px 0;
        }
        .assistant-body .task-item {
            list-style: none;
            margin-left: -18px;
            display: flex;
            align-items: flex-start;
            gap: 10px;
        }
        .assistant-body .task-box {
            width: 16px;
            height: 16px;
            border-radius: 5px;
            border: 1px solid #587186;
            background: #162028;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            font-size: 12px;
            line-height: 1;
            margin-top: 4px;
            flex: 0 0 16px;
        }
        .assistant-body .task-open { color: transparent; }
        .assistant-body .task-done {
            background: #143c2a;
            border-color: #2e8b57;
            color: #8ef0b5;
        }
        .assistant-body .task-text { flex: 1; }
        .assistant-body .task-done-text { color: #b8c6cf; }
        </style>
        </head>
        <body>
        <div class='page'>
        """,
        "<div class='meta-card'>",
        f"<div><b>Originator:</b> {html.escape(meta.get('originator', ''))}</div>",
        f"<div><b>CLI Version:</b> {html.escape(meta.get('cli_version', ''))}</div>",
        f"<div><b>Source:</b> {html.escape(meta.get('source', ''))}</div>",
        "</div>",
    ]
    if not items:
        sections.append(
            "<div style='color:#a9b1bb;'>No user/assistant message items were extracted.</div>"
        )
    for item in items:
        role = item["role"].lower()
        is_user = role == "user"
        header = f"[{html.escape(item['timestamp'])}] {role.upper()}"
        if item["phase"]:
            header += f" ({html.escape(item['phase'])})"
        body = render_message_body(item)
        sections.extend(
            [
                f"<div class='message-row {'user' if is_user else 'assistant'}'>",
                "<div class='message-bubble'>",
                f"<div class='message-meta'>{header}</div>",
                (
                    f"<div class='message-content assistant-body'>{body}</div>"
                    if not is_user
                    else f"<div class='message-content user-body'>{body}</div>"
                ),
                "</div>",
                "</div>",
            ]
        )
    sections.append("</div></body></html>")
    return "".join(sections)


def run_gui(initial_home: Path) -> int:
    global UI_FONT_STACK, CODE_FONT_STACK
    try:
        from PySide6.QtCore import Qt, QUrl
        from PySide6.QtGui import QAction, QBrush, QColor, QDesktopServices, QFont, QIcon
        from PySide6.QtWidgets import (
            QApplication,
            QFileDialog,
            QFrame,
            QHBoxLayout,
            QLabel,
            QLineEdit,
            QMainWindow,
            QMessageBox,
            QPushButton,
            QSplitter,
            QStatusBar,
            QTextBrowser,
            QToolButton,
            QTreeWidget,
            QTreeWidgetItem,
            QVBoxLayout,
            QWidget,
        )
        from PySide6.QtGui import QFontDatabase
        try:
            from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView

            web_engine_available = True
        except ImportError:
            QWebEngineView = None  # type: ignore[assignment]
            QWebEnginePage = None  # type: ignore[assignment]
            QWebEngineSettings = None  # type: ignore[assignment]
            web_engine_available = False
    except ImportError:
        print(
            "PySide6 is not installed in this Python environment.\n"
            "Install it with:\n"
            "  python -m pip install PySide6",
            file=sys.stderr,
        )
        return 1

    app = QApplication(sys.argv)
    available_fonts = set(QFontDatabase.families())
    UI_FONT_STACK = css_font_stack_from_candidates(UI_FONT_CANDIDATES, available_fonts)
    CODE_FONT_STACK = css_font_stack_from_candidates(CODE_FONT_CANDIDATES, available_fonts)
    ui_font_name = next(
        (name for name in UI_FONT_CANDIDATES if name in available_fonts),
        UI_FONT_CANDIDATES[0],
    )
    code_font_name = next(
        (name for name in CODE_FONT_CANDIDATES if name in available_fonts),
        CODE_FONT_CANDIDATES[0],
    )
    icon_path = find_app_icon()
    app_icon = QIcon(str(icon_path)) if icon_path else QIcon()

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Eason.CodexSessionViewer")
    except Exception:
        pass

    if web_engine_available:
        class ExternalLinkPage(QWebEnginePage):  # type: ignore[misc,valid-type]
            def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
                if navigation_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
                    if url.scheme() in {"http", "https", "mailto"}:
                        QDesktopServices.openUrl(url)
                        return False
                return super().acceptNavigationRequest(url, navigation_type, is_main_frame)

    class SessionViewerWindow(QMainWindow):
        def __init__(self, home: Path):
            super().__init__()
            self.setWindowTitle("Codex Session Viewer")
            self.resize(1560, 940)
            if not app_icon.isNull():
                self.setWindowIcon(app_icon)

            self.all_threads: list[ThreadRecord] = []
            self.filtered_threads: list[ThreadRecord] = []
            self.thread_by_id: dict[str, ThreadRecord] = {}

            self.codex_home_input = QLineEdit(str(home))
            self.search_input = QLineEdit()
            self.search_input.setPlaceholderText("搜索标题、thread id、路径")

            self.thread_tree = QTreeWidget()
            self.thread_tree.setColumnCount(1)
            self.thread_tree.setHeaderHidden(True)
            self.thread_tree.setIndentation(0)
            self.thread_tree.setRootIsDecorated(False)
            self.thread_tree.setUniformRowHeights(True)
            self.thread_tree.setAnimated(False)

            self.title_label = QLabel("请选择左侧 session")
            self.title_label.setObjectName("TitleLabel")
            self.subtitle_label = QLabel("按工作目录分组浏览 thread")
            self.subtitle_label.setObjectName("SubtitleLabel")
            self.updated_label = QLabel("")
            self.cwd_label = QLabel("")
            self.id_label = QLabel("")
            self.rollout_label = QLabel("")
            self.titles_label = QLabel("")
            for label in (
                self.title_label,
                self.subtitle_label,
                self.updated_label,
                self.cwd_label,
                self.id_label,
                self.rollout_label,
                self.titles_label,
            ):
                label.setWordWrap(True)
                label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

            self.use_web_engine = web_engine_available
            if self.use_web_engine:
                self.conversation_text = QWebEngineView()  # type: ignore[assignment]
                self.conversation_text.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
                self.conversation_text.setPage(ExternalLinkPage(self.conversation_text))
                self.conversation_text.page().linkHovered.connect(self.on_link_hovered)
                settings = self.conversation_text.settings()
                if QWebEngineSettings is not None:
                    settings.setAttribute(
                        QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True
                    )
                    settings.setAttribute(
                        QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False
                    )
                    settings.setAttribute(
                        QWebEngineSettings.WebAttribute.ErrorPageEnabled, True
                    )
            else:
                self.conversation_text = QTextBrowser()
                self.conversation_text.setOpenExternalLinks(False)
                self.conversation_text.setOpenLinks(False)
                self.conversation_text.setFont(QFont(ui_font_name, 10))
                self.conversation_text.document().setDefaultFont(QFont(ui_font_name, 10))
                self.conversation_text.highlighted.connect(self.on_link_hovered)

            self.details_panel = QWidget()
            self.details_toggle = QToolButton()
            self.details_toggle.setText("Hide Details")
            self.details_toggle.setCheckable(True)
            self.details_toggle.setChecked(True)
            self.details_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)

            self.status = QStatusBar()
            self.setStatusBar(self.status)
            self.base_status_message = "Ready"
            self.status.showMessage(self.base_status_message)

            self._build_ui()
            self._wire_signals()
            self._apply_styles()
            self.reload_data()

        def _build_ui(self) -> None:
            central = QWidget()
            self.setCentralWidget(central)

            root = QHBoxLayout(central)
            root.setContentsMargins(0, 0, 0, 0)
            root.setSpacing(0)

            sidebar = QFrame()
            sidebar.setObjectName("Sidebar")
            sidebar.setFixedWidth(390)
            sidebar_layout = QVBoxLayout(sidebar)
            sidebar_layout.setContentsMargins(16, 16, 12, 16)
            sidebar_layout.setSpacing(12)

            sidebar_title = QLabel("Session Index")
            sidebar_title.setObjectName("SidebarTitle")
            sidebar_layout.addWidget(sidebar_title)

            sidebar_hint = QLabel("按工作目录归档本地 thread")
            sidebar_hint.setObjectName("SidebarHint")
            sidebar_layout.addWidget(sidebar_hint)

            sidebar_layout.addWidget(self.search_input)
            sidebar_layout.addWidget(self.thread_tree, stretch=1)

            main_panel = QFrame()
            main_panel.setObjectName("MainPanel")
            main_layout = QVBoxLayout(main_panel)
            main_layout.setContentsMargins(20, 18, 20, 18)
            main_layout.setSpacing(14)

            toolbar = QHBoxLayout()
            home_tag = QLabel("CODEX_HOME")
            home_tag.setObjectName("MetaTag")
            toolbar.addWidget(home_tag)
            toolbar.addWidget(self.codex_home_input, stretch=1)

            browse_button = QPushButton("Browse")
            browse_button.clicked.connect(self.choose_home)
            toolbar.addWidget(browse_button)

            reload_button = QPushButton("Reload")
            reload_button.clicked.connect(self.reload_data)
            toolbar.addWidget(reload_button)

            open_button = QPushButton("Open Rollout")
            open_button.clicked.connect(self.open_rollout_file)
            toolbar.addWidget(open_button)
            main_layout.addLayout(toolbar)

            hero = QFrame()
            hero.setObjectName("HeroCard")
            hero_layout = QVBoxLayout(hero)
            hero_layout.setContentsMargins(18, 16, 18, 16)
            hero_layout.setSpacing(8)

            hero_header = QHBoxLayout()
            hero_text = QVBoxLayout()
            hero_text.setSpacing(8)
            hero_text.addWidget(self.title_label)
            hero_text.addWidget(self.subtitle_label)
            hero_header.addLayout(hero_text, stretch=1)
            hero_header.addWidget(self.details_toggle, alignment=Qt.AlignmentFlag.AlignTop)
            hero_layout.addLayout(hero_header)

            details_layout = QVBoxLayout(self.details_panel)
            details_layout.setContentsMargins(0, 0, 0, 0)
            details_layout.setSpacing(6)
            details_layout.addWidget(self._meta_row("Updated", self.updated_label))
            details_layout.addWidget(self._meta_row("CWD", self.cwd_label))
            details_layout.addWidget(self._meta_row("Thread ID", self.id_label))
            details_layout.addWidget(self._meta_row("Rollout", self.rollout_label))
            details_layout.addWidget(self._meta_row("Title History", self.titles_label))
            hero_layout.addWidget(self.details_panel)
            main_layout.addWidget(hero)

            conversation_card = QFrame()
            conversation_card.setObjectName("ConversationCard")
            conversation_layout = QVBoxLayout(conversation_card)
            conversation_layout.setContentsMargins(0, 0, 0, 0)
            conversation_layout.addWidget(self.conversation_text)
            main_layout.addWidget(conversation_card, stretch=1)

            splitter = QSplitter(Qt.Orientation.Horizontal)
            splitter.addWidget(sidebar)
            splitter.addWidget(main_panel)
            splitter.setHandleWidth(1)
            splitter.setSizes([390, 1170])
            root.addWidget(splitter, stretch=1)

            open_action = QAction("Open Rollout File", self)
            open_action.triggered.connect(self.open_rollout_file)
            self.addAction(open_action)

        def _meta_row(self, name: str, value_label: QLabel) -> QWidget:
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(8)
            name_label = QLabel(name)
            name_label.setObjectName("MetaName")
            value_label.setObjectName("MetaValue")
            layout.addWidget(name_label)
            layout.addWidget(value_label, stretch=1)
            return row

        def set_status_message(self, message: str) -> None:
            self.base_status_message = message
            self.status.showMessage(message)

        def _set_conversation_html(self, content: str) -> None:
            if self.use_web_engine:
                self.conversation_text.setHtml(content)  # type: ignore[union-attr]
            else:
                self.conversation_text.setHtml(content)

        def _wire_signals(self) -> None:
            self.search_input.textChanged.connect(self.apply_filters)
            self.thread_tree.itemSelectionChanged.connect(self.on_select_thread)
            self.thread_tree.itemClicked.connect(self.on_tree_item_clicked)
            self.details_toggle.toggled.connect(self.on_toggle_details)

        def _apply_styles(self) -> None:
            self.setStyleSheet(
                """
                QMainWindow {
                    background: #171717;
                    color: #e7e7e7;
                    font-family: __UI_FONT_STACK__;
                }
                QStatusBar {
                    background: #111315;
                    color: #9ea7b3;
                    border-top: 1px solid #25292d;
                }
                QFrame#Sidebar {
                    background: #172126;
                    border-right: 1px solid #253038;
                }
                QLabel#SidebarTitle {
                    font-size: 24px;
                    font-weight: 700;
                    color: #f3f5f7;
                    padding-top: 2px;
                }
                QLabel#SidebarHint {
                    color: #8ea0ab;
                    font-size: 13px;
                    padding-bottom: 4px;
                }
                QLineEdit {
                    background: #20282d;
                    color: #eef2f5;
                    border: 1px solid #2d3840;
                    border-radius: 10px;
                    padding: 10px 12px;
                    selection-background-color: #27577f;
                }
                QPushButton {
                    background: #232a30;
                    color: #eef2f5;
                    border: 1px solid #313942;
                    border-radius: 10px;
                    padding: 9px 14px;
                }
                QPushButton:hover {
                    background: #2a333a;
                }
                QFrame#MainPanel {
                    background: #171717;
                }
                QFrame#HeroCard, QFrame#ConversationCard {
                    background: #1d1f22;
                    border: 1px solid #2c3136;
                    border-radius: 18px;
                }
                QLabel#TitleLabel {
                    font-size: 28px;
                    font-weight: 700;
                    color: #f5f7f8;
                }
                QLabel#SubtitleLabel {
                    font-size: 14px;
                    color: #97a2ae;
                    padding-bottom: 6px;
                }
                QLabel#MetaName {
                    color: #90a0ad;
                    font-size: 12px;
                    font-weight: 600;
                    min-width: 96px;
                }
                QLabel#MetaValue {
                    color: #ebedf0;
                    font-size: 13px;
                }
                QLabel#MetaTag {
                    color: #8fa0aa;
                    font-weight: 700;
                    font-size: 12px;
                    padding-right: 8px;
                }
                QTreeWidget {
                    background: transparent;
                    color: #e7ecef;
                    border: none;
                    outline: none;
                }
                QTreeWidget::item {
                    border-radius: 10px;
                    padding: 10px 14px;
                    margin: 1px 0;
                }
                QTreeWidget::item:selected {
                    background: #26333a;
                }
                QTreeWidget::item:hover {
                    background: #213038;
                }
                QTreeWidget::branch {
                    background: transparent;
                    border: none;
                }
                QToolButton {
                    background: #232a30;
                    color: #eef2f5;
                    border: 1px solid #313942;
                    border-radius: 10px;
                    padding: 7px 12px;
                }
                QToolButton:hover {
                    background: #2a333a;
                }
                QTextBrowser {
                    background: transparent;
                    border: none;
                    padding: 14px;
                    color: #e7ecef;
                    font-family: __UI_FONT_STACK__;
                }
                QWebEngineView {
                    background: transparent;
                    border: none;
                }
                """
                .replace("__UI_FONT_STACK__", UI_FONT_STACK)
            )

        def choose_home(self) -> None:
            selected = QFileDialog.getExistingDirectory(
                self,
                "Select CODEX_HOME",
                self.codex_home_input.text() or str(Path.home()),
            )
            if selected:
                self.codex_home_input.setText(selected)
                self.reload_data()

        def reload_data(self) -> None:
            codex_home = Path(self.codex_home_input.text()).expanduser()
            try:
                self.all_threads = load_threads(codex_home)
                self.thread_by_id = {record.thread_id: record for record in self.all_threads}
            except Exception as exc:
                QMessageBox.critical(self, "Load Failed", str(exc))
                self.set_status_message(f"Load failed: {exc}")
                return

            self.apply_filters()
            self.set_status_message(f"Loaded {len(self.all_threads)} threads from {codex_home}")

        def apply_filters(self) -> None:
            query = self.search_input.text().strip().lower()
            self.filtered_threads = []
            self.thread_tree.clear()

            grouped: dict[str, list[ThreadRecord]] = {}
            for record in self.all_threads:
                haystack = " ".join(
                    [
                        record.thread_id,
                        record.merged_title(),
                        record.updated_at,
                        record.cwd,
                        " ".join(record.titles),
                    ]
                ).lower()
                if query and query not in haystack:
                    continue
                self.filtered_threads.append(record)
                grouped.setdefault(record.cwd or "Unknown", []).append(record)

            ordered_groups = sorted(
                grouped.items(),
                key=lambda item: parse_iso_sort_key(item[1][0].updated_at),
                reverse=True,
            )

            group_font = QFont()
            group_font.setBold(True)
            group_font.setPointSize(12)

            child_font = QFont(ui_font_name, 10)

            for cwd, records in ordered_groups:
                group = QTreeWidgetItem(self.thread_tree)
                group.setText(0, self.group_title_text(cwd, len(records), True))
                group.setToolTip(0, cwd)
                group.setFlags(Qt.ItemFlag.ItemIsEnabled)
                group.setExpanded(True)
                group.setFont(0, group_font)
                group.setForeground(0, QBrush(QColor("#f3f5f7")))
                group.setSizeHint(0, self._size_hint(0, 34))
                group.setData(0, Qt.ItemDataRole.UserRole, "__group__")
                group.setData(0, Qt.ItemDataRole.UserRole + 1, cwd)
                group.setData(0, Qt.ItemDataRole.UserRole + 2, len(records))

                for record in records:
                    child = QTreeWidgetItem(group)
                    child.setText(0, f"    {record.merged_title()}")
                    child.setToolTip(
                        0,
                        (
                            f"{record.merged_title()}\n"
                            f"{'archived' if record.archived else format_display_time(record.updated_at)}\n"
                            f"{record.cwd}\n{record.thread_id}"
                        ),
                    )
                    child.setData(0, Qt.ItemDataRole.UserRole, record.thread_id)
                    child.setFont(0, child_font)
                    child.setForeground(0, QBrush(QColor("#e7ecef")))
                    child.setSizeHint(0, self._size_hint(0, 38))

            self.thread_tree.expandAll()

            first_thread = self._first_thread_item()
            if first_thread is not None:
                self.thread_tree.setCurrentItem(first_thread)
            else:
                self.clear_thread_details()

            self.set_status_message(
                f"Showing {len(self.filtered_threads)} / {len(self.all_threads)} threads"
            )

        def _first_thread_item(self) -> QTreeWidgetItem | None:
            for i in range(self.thread_tree.topLevelItemCount()):
                group = self.thread_tree.topLevelItem(i)
                if group and group.childCount():
                    return group.child(0)
            return None

        def _size_hint(self, width: int, height: int):
            from PySide6.QtCore import QSize

            return QSize(width, height)

        def group_title_text(self, cwd: str, count: int, expanded: bool) -> str:
            marker = "▾" if expanded else "▸"
            return f"{marker}  {group_label_for_cwd(cwd)} ({count})"

        def current_record(self) -> ThreadRecord | None:
            item = self.thread_tree.currentItem()
            if item is None:
                return None
            thread_id = item.data(0, Qt.ItemDataRole.UserRole)
            if not thread_id:
                return None
            return self.thread_by_id.get(thread_id)

        def clear_thread_details(self) -> None:
            self.title_label.setText("请选择左侧 session")
            self.subtitle_label.setText("按工作目录分组浏览 thread")
            self.updated_label.setText("")
            self.cwd_label.setText("")
            self.id_label.setText("")
            self.rollout_label.setText("")
            self.titles_label.setText("")
            self._set_conversation_html(
                "<html><body style='background:#171717;color:#9ea7b3;font-family:Segoe UI,Microsoft YaHei,sans-serif;'>"
                "<div style='padding:20px;'>选择左侧一个 thread 后，这里会显示会话详情与对话内容。</div>"
                "</body></html>"
            )

        def on_tree_item_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
            marker = item.data(0, Qt.ItemDataRole.UserRole)
            if marker != "__group__":
                return
            new_state = not item.isExpanded()
            item.setExpanded(new_state)
            cwd = item.data(0, Qt.ItemDataRole.UserRole + 1) or ""
            count = item.data(0, Qt.ItemDataRole.UserRole + 2) or item.childCount()
            item.setText(0, self.group_title_text(cwd, int(count), new_state))

        def on_toggle_details(self, checked: bool) -> None:
            self.details_panel.setVisible(checked)
            self.details_toggle.setText("Hide Details" if checked else "Show Details")

        def on_link_hovered(self, url) -> None:
            text = str(url).strip()
            if text:
                self.status.showMessage(text)
            else:
                self.status.showMessage(self.base_status_message)

        def on_select_thread(self) -> None:
            record = self.current_record()
            if not record:
                return

            self.title_label.setText(record.merged_title())
            subtitle_bits = [group_label_for_cwd(record.cwd)]
            if record.archived:
                subtitle_bits.append("archived")
            self.subtitle_label.setText(" / ".join(subtitle_bits))
            self.updated_label.setText(iso_to_local_display(record.updated_at))
            self.cwd_label.setText(record.cwd)
            self.id_label.setText(record.thread_id)
            self.rollout_label.setText(record.rollout_path or "(not found)")
            self.titles_label.setText(" | ".join(record.titles))

            if not record.rollout_path:
                self._set_conversation_html(
                    "<html><body style='background:#171717;color:#9ea7b3;'>"
                    "<div style='padding:20px;'>No rollout file found for this thread.</div>"
                    "</body></html>"
                )
                return

            try:
                meta, items = extract_conversation_items(Path(record.rollout_path))
            except Exception as exc:
                self._set_conversation_html(
                    "<html><body style='background:#171717;color:#ff9d8f;'>"
                    f"<div style='padding:20px;'>Failed to read rollout: {html.escape(str(exc))}</div>"
                    "</body></html>"
                )
                return

            self._set_conversation_html(conversation_to_html(meta, items))

        def open_rollout_file(self) -> None:
            record = self.current_record()
            if not record or not record.rollout_path:
                QMessageBox.information(
                    self,
                    "Open Rollout File",
                    "Please select a thread with a rollout file.",
                )
                return
            opened = QDesktopServices.openUrl(QUrl.fromLocalFile(record.rollout_path))
            if not opened:
                QMessageBox.warning(
                    self,
                    "Open Failed",
                    f"Could not open rollout file:\n{record.rollout_path}",
                )

    app.setFont(QFont(ui_font_name, 10))
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    window = SessionViewerWindow(initial_home)
    window.show()
    return app.exec()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Browse local Codex session history.")
    parser.add_argument(
        "--codex-home",
        default=str(default_codex_home()),
        help="Path to CODEX_HOME. Defaults to the CODEX_HOME env var or ~/.codex.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Read the session index and print a short summary without opening the GUI.",
    )
    args = parser.parse_args(argv)

    codex_home = Path(args.codex_home).expanduser()
    if args.check:
        print(summarize_check(codex_home))
        return 0

    return run_gui(codex_home)


if __name__ == "__main__":
    raise SystemExit(main())
