"""이슈 폼 본문이나 수동 실행 입력에서 주제와 메모를 꺼내 out/input.json으로 저장한다.

이슈 본문은 셸 명령에 끼워 넣지 않고 환경 변수로만 받는다 (스크립트 주입 방지).
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

from . import config

KST = timezone(timedelta(hours=9))
EMPTY = {"", "_No response_", "No response", "None"}


def parse_issue_body(body: str) -> tuple[str, str]:
    """이슈 폼이 만드는 '### 제목' 단위로 나눠 주제와 메모를 찾는다."""
    sections: dict[str, list[str]] = {}
    current = None
    for line in (body or "").splitlines():
        heading = re.match(r"^###\s+(.*)$", line)
        if heading:
            current = heading.group(1).strip()
            sections[current] = []
        elif current is not None:
            sections[current].append(line)

    def get(prefix: str) -> str:
        for key, lines in sections.items():
            if key.startswith(prefix):
                text = "\n".join(lines).strip()
                return "" if text in EMPTY else text
        return ""

    return get("주제"), get("내 메모")


def main() -> None:
    event = os.environ.get("EVENT_NAME", "")
    issue = None
    if event == "workflow_dispatch":
        topic = os.environ.get("INPUT_TOPIC", "").strip()
        memo = os.environ.get("INPUT_MEMO", "").strip()
    else:
        topic, memo = parse_issue_body(os.environ.get("ISSUE_BODY", ""))
        issue = os.environ.get("ISSUE_NUMBER") or None
        if not topic:  # 폼 없이 연 이슈면 제목을 주제로 쓴다
            topic = re.sub(r"^\[콘텐츠\]\s*", "", os.environ.get("ISSUE_TITLE", "")).strip()
    if not topic:
        raise SystemExit("주제가 비어 있습니다. 이슈 폼의 주제 칸을 채워 주세요.")

    now = datetime.now(KST)
    slug = now.strftime("%Y%m%d-%H%M%S") + (f"-i{issue}" if issue else "-manual")
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    data = {
        "topic": topic[:200],
        "memo": memo[:6000],
        "issue": int(issue) if issue else None,
        "issue_url": f"{server}/{repo}/issues/{issue}" if issue else None,
        "slug": slug,
        "created_kst": now.isoformat(timespec="seconds"),
        "run_url": f"{server}/{repo}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}",
    }
    config.OUT.mkdir(exist_ok=True)
    (config.OUT / "input.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"주제: {data['topic']} / 메모 {len(data['memo'])}자 / {slug}")


if __name__ == "__main__":
    main()
