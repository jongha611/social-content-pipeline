"""prompts/ 폴더의 프롬프트 파일을 읽고 자리표시자를 채운다."""
import re

from . import config


def load(name: str) -> tuple[str, str]:
    """프롬프트 본문과 버전(파일 맨 위 <!-- version: v1 -->)을 돌려준다."""
    raw = (config.PROMPTS / name).read_text(encoding="utf-8")
    m = re.search(r"<!--\s*version:\s*(\S+)\s*-->", raw)
    version = m.group(1) if m else "?"
    body = re.sub(r"<!--.*?-->\s*", "", raw, flags=re.S).strip()
    return body, version


def fill(template: str, **values: str) -> str:
    """{topic} 같은 자리표시자만 바꾼다. JSON 예시의 중괄호는 건드리지 않는다."""
    for key, value in values.items():
        template = template.replace("{" + key + "}", value)
    return template


def load_lines(name: str) -> list[str]:
    """목록 파일(.txt)을 한 줄에 하나씩 읽는다. 빈 줄과 # 로 시작하는 줄은 건너뛴다."""
    raw = (config.PROMPTS / name).read_text(encoding="utf-8")
    return [s for s in (line.strip() for line in raw.splitlines()) if s and not s.startswith("#")]


def load_labels(name: str) -> list[tuple[str, str]]:
    """'항목: 이름' 줄들을 [(항목, 이름), ...]으로 읽는다."""
    pairs = []
    for line in load_lines(name):
        key, _, label = line.partition(":")
        pairs.append((key.strip(), label.strip()))
    return pairs


# 파일별로 코드가 채워 주는 자리표시자. 여기 없는 이름을 쓰면 채워지지 않고 {이름} 그대로 모델에게 간다.
_BLOG = {"blog_title", "blog_intro", "blog_headings", "blog_body"}
PLACEHOLDERS = {
    "common.md": set(), "common_neon.md": set(),
    "blog.md": {"topic", "memo"}, "blog_neon.md": {"topic", "memo"},
    "linkedin.md": {"topic", "memo"} | _BLOG, "linkedin_neon.md": {"topic", "memo"} | _BLOG,
    "x.md": {"topic", "memo"} | _BLOG, "x_neon.md": {"topic", "memo"} | _BLOG,
    "review.md": {"memo", "blog_title", "blog_body"}, "review_neon.md": {"memo", "blog_title", "blog_body"},
    "retry_format.md": {"problems"}, "retry_format_neon.md": {"problems"},
    "image.md": {"topic", "blog_title", "blog_intro"},
    "image_neon.md": {"topic", "memo", "blog_title", "blog_intro"},
    "image_redraw.md": {"feedback"}, "image_redraw_neon.md": {"feedback"},
    "image_brand_retry.md": {"bad_words"}, "image_brand_retry_neon.md": {"bad_words"},
    "image_check.md": set(), "image_check_neon.md": {"topic", "memo"},
}


def check() -> int:
    """prompts/ 파일에서 채워지지 않을 자리표시자(오타 등)를 찾는다. 실행: python -m pipeline.prompts"""
    bad = 0
    for path in sorted(config.PROMPTS.glob("*.md")):
        if path.name == "README.md":
            continue
        found = set(re.findall(r"\{([a-z_]+)\}", path.read_text(encoding="utf-8")))
        allowed = PLACEHOLDERS.get(path.name)
        unknown = found - allowed if allowed is not None else set()
        note = "  <- 코드가 읽지 않는 파일" if allowed is None else ""
        if unknown:
            note = f"  <- 이 파일에서는 채워지지 않음: {', '.join(sorted(unknown))}"
        print(f"{'!!' if unknown else 'ok'} {path.name}: {', '.join(sorted(found)) or '-'}{note}")
        bad += bool(unknown)
    return bad


if __name__ == "__main__":
    raise SystemExit(1 if check() else 0)
