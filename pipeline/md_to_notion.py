"""마크다운을 노션 블록으로 바꾼다. 벨로그 글에 쓰는 정도(소제목, 목록, 인용, 코드, 굵게, 링크)만 다룬다."""
import re

NOTION_LANGUAGES = {
    "bash", "c", "c#", "c++", "css", "dart", "diff", "docker", "go", "graphql", "html", "java",
    "javascript", "json", "kotlin", "makefile", "markdown", "mermaid", "php", "plain text",
    "powershell", "python", "r", "ruby", "rust", "scala", "shell", "sql", "swift", "typescript",
    "xml", "yaml",
}
ALIASES = {
    "": "plain text", "text": "plain text", "txt": "plain text", "plaintext": "plain text",
    "py": "python", "python3": "python", "sh": "shell", "zsh": "shell", "console": "shell",
    "terminal": "shell", "js": "javascript", "jsx": "javascript", "ts": "typescript",
    "tsx": "typescript", "yml": "yaml", "dockerfile": "docker", "md": "markdown",
    "cpp": "c++", "cs": "c#", "csharp": "c#", "kt": "kotlin", "ps1": "powershell",
}
INLINE_RE = re.compile(r"(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\([^)\s]+\))")
LIMIT = 1900  # 노션 rich_text 한 덩어리 제한(2,000자)보다 조금 작게


def _chunks(text: str, annotations: dict | None = None, link: str | None = None) -> list[dict]:
    items = []
    for i in range(0, len(text), LIMIT):
        item: dict = {"type": "text", "text": {"content": text[i:i + LIMIT]}}
        if link and link.startswith(("http://", "https://")):
            item["text"]["link"] = {"url": link}
        if annotations:
            item["annotations"] = annotations
        items.append(item)
    return items


def rich_text(text: str) -> list[dict]:
    items: list[dict] = []
    for token in INLINE_RE.split(text):
        if not token:
            continue
        if token.startswith("**") and token.endswith("**") and len(token) > 4:
            items += _chunks(token[2:-2], {"bold": True})
        elif token.startswith("`") and token.endswith("`") and len(token) > 2:
            items += _chunks(token[1:-1], {"code": True})
        else:
            link = re.fullmatch(r"\[([^\]]+)\]\(([^)\s]+)\)", token)
            items += _chunks(link.group(1), link=link.group(2)) if link else _chunks(token)
    return items[:100] or [{"type": "text", "text": {"content": ""}}]


def text_block(kind: str, text: str, **extra) -> dict:
    return {"object": "block", "type": kind, kind: {"rich_text": rich_text(text), **extra}}


def code_block(code: str, language: str) -> dict:
    lang = ALIASES.get(language.lower(), language.lower())
    if lang not in NOTION_LANGUAGES:
        lang = "plain text"
    return {"object": "block", "type": "code",
            "code": {"rich_text": _chunks(code)[:100] or [{"type": "text", "text": {"content": ""}}],
                     "language": lang}}


def to_blocks(markdown: str) -> list[dict]:
    blocks: list[dict] = []
    paragraph: list[str] = []
    lines = markdown.replace("\r\n", "\n").split("\n")

    def flush() -> None:
        if paragraph:
            blocks.append(text_block("paragraph", "\n".join(paragraph)))
            paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        fence = re.match(r"^\s*(`{3,}|~{3,})\s*([\w#+.-]*)\s*$", line)
        if fence:
            flush()
            mark, language = fence.group(1), fence.group(2)
            code: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(mark):
                code.append(lines[i])
                i += 1
            blocks.append(code_block("\n".join(code), language))
            i += 1
            continue
        if not line.strip():
            flush()
        elif m := re.match(r"^(#{1,6})\s+(.*)$", line):
            flush()
            blocks.append(text_block(f"heading_{min(len(m.group(1)), 3)}", m.group(2).strip()))
        elif re.match(r"^\s*([-*_])(\s*\1){2,}\s*$", line):
            flush()
            blocks.append({"object": "block", "type": "divider", "divider": {}})
        elif m := re.match(r"^\s*[-*+]\s+(.*)$", line):
            flush()
            blocks.append(text_block("bulleted_list_item", m.group(1)))
        elif m := re.match(r"^\s*\d+[.)]\s+(.*)$", line):
            flush()
            blocks.append(text_block("numbered_list_item", m.group(1)))
        elif m := re.match(r"^\s*>\s?(.*)$", line):
            flush()
            blocks.append(text_block("quote", m.group(1)))
        else:
            paragraph.append(line)
        i += 1
    flush()
    return blocks
