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
