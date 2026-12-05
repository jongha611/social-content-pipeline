"""생성 결과를 노션 '콘텐츠 보관함'에 플랫폼별로 한 행씩 저장한다 (Notion API 2025-09-03)."""
import json
import os
import sys
import time
from pathlib import Path

import requests

from . import checks, config
from .md_to_notion import rich_text, text_block, to_blocks
from .safety import scrub

API = "https://api.notion.com/v1"
VERSION = "2025-09-03"


class NotionError(RuntimeError):
    pass


class Notion:
    def __init__(self, token: str):
        self.headers = {"Authorization": f"Bearer {token}", "Notion-Version": VERSION}

    def call(self, method: str, path: str, payload: dict | None = None) -> dict:
        for attempt in range(4):
            r = requests.request(method, API + path, json=payload, timeout=60,
                                 headers={**self.headers, "Content-Type": "application/json"})
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(2 ** attempt + 1)
                continue
            break
        if r.status_code >= 400:
            hint = ""
            if r.status_code == 401:
                hint = " (NOTION_TOKEN 시크릿 값을 확인하세요)"
            elif r.status_code == 404:
                hint = (" (노션 개발자 연결 social-content-bot → 콘텐츠 사용 권한 탭에서 "
                        "'소셜 콘텐츠 자동 생성 · 세미나 C' 페이지를 골랐는지 확인하세요)")
            raise NotionError(f"{method} {path} HTTP {r.status_code}: {r.text[:300]}{hint}")
        return r.json()

    def upload_png(self, path: Path) -> str:
        created = self.call("POST", "/file_uploads", {"filename": path.name, "content_type": "image/png"})
        with path.open("rb") as f:
            r = requests.post(f"{API}/file_uploads/{created['id']}/send", headers=self.headers,
                              files={"file": (path.name, f, "image/png")}, timeout=120)
        if r.status_code >= 400:
            raise NotionError(f"이미지 업로드 HTTP {r.status_code}: {r.text[:300]}")
        return created["id"]

    def create_page(self, data_source_id: str, properties: dict, children: list[dict]) -> dict:
        page = self.call("POST", "/pages", {
            "parent": {"type": "data_source_id", "data_source_id": data_source_id},
            "properties": properties,
            "children": children[:100],
        })
        rest = children[100:]
        while rest:  # 블록은 한 번에 100개까지라 나눠서 붙인다
            self.call("PATCH", f"/blocks/{page['id']}/children", {"children": rest[:100]})
            rest = rest[100:]
        return page


def _text(value: str) -> list[dict]:
    return [{"type": "text", "text": {"content": value[:1900]}}]


def image_block(upload_id: str, caption: str) -> dict:
    return {"object": "block", "type": "image",
            "image": {"type": "file_upload", "file_upload": {"id": upload_id}, "caption": rich_text(caption)}}


def callout(text: str, emoji: str) -> dict:
    return {"object": "block", "type": "callout",
            "callout": {"rich_text": rich_text(text), "icon": {"type": "emoji", "emoji": emoji},
                        "color": "gray_background"}}


def info_toggle(res: dict, extra: list[str]) -> dict:
    lines = [f"모델: {res.get('model')}", f"프롬프트: {res.get('prompt_version')}",
             f"형식 검사: {res.get('status')} (시도 {len(res.get('attempts', []))}번)"] + extra
    for a in res.get("attempts", []):
        lines.append(f"{a['n']}차: " + ("통과" if not a["problems"] else " / ".join(a["problems"]))
                     + "".join(f" (자동 정리: {c})" for c in a.get("cleanup", [])))
    review = res.get("review")
    if review:
        lines.append(f"사실 점검: 제안 {review.get('suggested', 0)}곳, 고침 {len(review.get('applied', []))}곳, "
                     f"확인 필요 {len(review.get('checks', []))}곳 {review.get('note', '')}".strip())
        for fix in review.get("applied", []):
            lines.append(f"고침: {fix['before']} → {fix['after']} ({fix.get('reason', '')})")
        for chk in review.get("checks", []):
            lines.append(f"확인 필요: {chk['sentence']} ({chk.get('reason', '')})")
    return {"object": "block", "type": "toggle",
            "toggle": {"rich_text": rich_text("생성 정보"),
                       "children": [text_block("bulleted_list_item", line) for line in lines]}}


def properties(title: str, platform: str, inp: dict, res: dict, chars: int) -> dict:
    status = res.get("status") if res.get("status") in ("통과", "재생성 후 통과", "실패") else "실패"
    return {
        "제목": {"title": _text(title)},
        "플랫폼": {"select": {"name": config.PLATFORMS[platform]["label"]}},
        "주제": {"rich_text": _text(inp["topic"])},
        "상태": {"select": {"name": "초안"}},
        "글자 수": {"number": chars},
        "형식 검사": {"select": {"name": status}},
        "프롬프트 버전": {"rich_text": _text(res.get("prompt_version", ""))},
        "메모 사용": {"checkbox": bool(inp.get("memo"))},
        "실행 기록": {"url": inp.get("run_url")},
        "요청 이슈": {"url": inp.get("issue_url")},
    }


def image_line(image: dict) -> str:
    rounds = image.get("rounds", [])
    return f"대표 이미지: {image.get('status', '-')} · {image.get('provider', '-')} · 시도 {len(rounds)}번"


def save_one(notion: Notion, data_source_id: str, platform: str, inp: dict, res: dict, image: dict) -> dict:
    d = res["data"]
    stats = res["attempts"][-1]["stats"]
    square, wide = config.OUT / "image.png", config.OUT / "image_wide.png"
    children: list[dict] = []
    if platform == "blog":
        tags = checks._tags(d)
        children.append(callout(f"벨로그에 붙여넣을 때\n제목: {d['title']}\n포스트 소개: {d['intro']}\n"
                                f"태그: {', '.join(t.lstrip('#') for t in tags)}", "📝"))
        review_checks = (res.get("review") or {}).get("checks") or []
        if review_checks:
            children.append(callout("게시 전 확인할 문장 (사실 점검이 확실하지 않다고 표시)\n"
                                    + "\n".join(f"- {c['sentence']} ({c.get('reason', '')})" for c in review_checks),
                                    "🔎"))
        if wide.exists():
            children.append(image_block(notion.upload_png(wide), "벨로그 썸네일 (1200×628)"))
        children += to_blocks(d["body_markdown"])
        children.append(info_toggle(res, [f"본문 {stats.get('chars')}자, 소제목 {stats.get('headings')}개",
                                          image_line(image)]))
        title, chars = d["title"], stats.get("chars", 0)
    elif platform == "linkedin":
        tags = checks._tags(d)
        children.append(text_block("paragraph", f"{config.LINK_PLACEHOLDER} 자리에 벨로그 글 주소를 넣고, "
                                                "아래 가로 이미지를 첨부해 게시"))
        if wide.exists():
            children.append(image_block(notion.upload_png(wide), "첨부 이미지 (1200×628)"))
        for para in [p.strip() for p in d["post"].split("\n\n") if p.strip()]:
            children.append(text_block("paragraph", para))
        children.append(text_block("paragraph", " ".join(tags)))
        children.append(info_toggle(res, [f"본문 {stats.get('post_chars')}자, 첫 줄 {stats.get('first_line')}자 "
                                          f"(휴대폰에서 약 140자 뒤 접힘), 해시태그 {len(tags)}개",
                                          image_line(image)]))
        title, chars = d["post"].strip().splitlines()[0][:100], stats.get("chars", 0)
    else:
        text = checks.x_text(d)
        children.append(callout(text, "✖️"))
        children.append(text_block("paragraph", f"영어 글 · X 기준 {stats.get('x_weighted')}/280자 · "
                                                f"{config.X_LINK_PLACEHOLDER} 자리에 벨로그 글 주소를 넣어 게시"))
        if square.exists():
            children.append(image_block(notion.upload_png(square), "대표 이미지 (1080×1080)"))
        children.append(info_toggle(res, [image_line(image)]))
        title, chars = d["post"].strip().splitlines()[0][:100], stats.get("chars", 0)
    return notion.create_page(data_source_id, properties(title, platform, inp, res, chars), children)


def main() -> None:
    result: dict = {"pages": {}, "errors": []}
    try:
        token = os.environ.get("NOTION_TOKEN")
        data_source_id = os.environ.get("NOTION_DATA_SOURCE_ID")
        if not token:
            raise NotionError("NOTION_TOKEN 시크릿이 없습니다")
        notion = Notion(token)
        inp = json.loads((config.OUT / "input.json").read_text(encoding="utf-8"))
        image_path = config.OUT / "image.json"
        image = json.loads(image_path.read_text(encoding="utf-8")) if image_path.exists() else {}
        for platform, meta in config.PLATFORMS.items():
            path = config.OUT / f"text-{platform}.json"
            res = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
            if not res or not res.get("data"):
                reason = (res or {}).get("error") or "글 생성 단계 결과가 없음"
                result["errors"].append(f"{meta['label']}: 저장 안 함 ({reason})")
                continue
            try:
                page = save_one(notion, data_source_id, platform, inp, res, image)
                result["pages"][platform] = page.get("url")
                print(f"{meta['label']} 저장: {page.get('url')}")
            except (NotionError, requests.RequestException, KeyError) as e:
                result["errors"].append(f"{meta['label']}: {e}")
    except Exception as e:
        result["errors"].append(f"{type(e).__name__}: {e}")
    result = scrub(result)
    (config.OUT / "notion.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if result["errors"]:
        print("\n".join(result["errors"]), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
