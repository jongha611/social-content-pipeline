"""결과물 파일, 실행 기록, 이슈 댓글, 커밋 메시지를 만든다.

세 플랫폼 글과 이미지가 모두 나온 실행만 결과물/ 맨 위 파일(대표 결과)을 바꾼다.
모든 실행은 결과물/기록/<실행 이름>/ 에 따로 남는다.
"""
import json
import os
import shutil
import urllib.parse

from PIL import Image

from . import checks, config
from .safety import scrub

PLATFORMS = config.PLATFORMS
STAGES = {"input": "1. 주제 입력", "blog": "2. 벨로그 글", "sns": "3. 링크드인·X 글",
          "image": "3. 대표 이미지"}


def read(name: str) -> dict | None:
    path = config.OUT / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def header(res: dict, inp: dict) -> str:
    return (f"<!-- 자동 생성 {inp['created_kst']} · 프롬프트 {res.get('prompt_version')} · "
            f"모델 {res.get('model')} · 형식 검사 {res.get('status')} -->")


def render(platform: str, res: dict, inp: dict, ext: str) -> str:
    d = res["data"]
    stats = res["attempts"][-1]["stats"]
    if platform == "blog":
        tags = " ".join(f"`{t.lstrip('#')}`" for t in checks._tags(d))
        checks_list = (res.get("review") or {}).get("checks") or []
        lines = [header(res, inp), f"# {d['title']}", "",
                 f"- 포스트 소개 (벨로그 소개 칸, 150자 이내): {d['intro']}",
                 f"- 태그: {tags}",
                 f"- 썸네일: 대표이미지_가로.{ext}"]
        lines += [f"- 게시 전 확인: {c['sentence']} ({c.get('reason', '')})" for c in checks_list]
        lines += ["",
                 f"![썸네일](대표이미지_가로.{ext})", "", "---", "",
                 d["body_markdown"].strip()]
    elif platform == "linkedin":
        tags = checks._tags(d)
        lines = [header(res, inp), "# 링크드인 게시물", "",
                 f"![첨부 이미지](대표이미지_가로.{ext})", "",
                 "```text", d["post"].strip(), "", " ".join(tags), "```", "",
                 f"본문 {stats.get('post_chars')}자 · 첫 줄 {stats.get('first_line')}자 (휴대폰에서 약 140자 뒤 접힘) · "
                 f"해시태그 {len(tags)}개 · `{config.LINK_PLACEHOLDER}` 자리에 벨로그 글 주소를 넣어 게시 · "
                 f"형식 검사 {res.get('status')}"]
    else:
        text = checks.x_text(d)
        lines = [header(res, inp), "# X(트위터) 게시글 (영어)", "",
                 f"![대표 이미지](대표이미지.{ext})", "",
                 "```text", text, "```", "",
                 f"X 기준 {checks.x_weighted_length(text)}/280자 (링크는 23자로 셈) · 해외 AI 커뮤니티용 영어 글, "
                 f"블로그가 한국어라 (post in Korean) 표시 · `{config.X_LINK_PLACEHOLDER}` 자리에 벨로그 글 주소를 넣어 게시 · "
                 f"형식 검사 {res.get('status')}"]
    return "\n".join(lines).rstrip() + "\n"


def _stats(stats: dict) -> str:
    names = {"chars": "글자", "headings": "소제목", "tags": "태그", "post_chars": "본문",
             "first_line": "첫 줄", "paragraphs": "문단", "hashtags": "해시태그", "x_weighted": "X 기준",
             "formal": "존댓말 문장"}
    return ", ".join(f"{names.get(k, k)} {v}" for k, v in stats.items())


def run_log(inp: dict, texts: dict, image: dict, notion: dict, jobs: dict) -> str:
    memo = f"있음 ({len(inp['memo'])}자)" if inp.get("memo") else "없음"
    out = [f"# 실행 기록 · {inp['slug']}", "",
           f"- 주제: {inp['topic']}", f"- 내 메모: {memo}",
           f"- 실행 화면: {inp['run_url']}", f"- 요청 이슈: {inp.get('issue_url') or '수동 실행'}",
           f"- 시작: {inp['created_kst']}", "", "## 단계별 결과", "", "| 단계 | 결과 |", "|---|---|"]
    for key, value in jobs.items():
        out.append(f"| {STAGES.get(key, key)} | {value.get('result')} |")
    out += ["", "## 글", "", "| 플랫폼 | 형식 검사 | 시도 | 모델 | 프롬프트 |", "|---|---|---|---|---|"]
    for platform, res in texts.items():
        label = PLATFORMS[platform]["label"]
        if not res:
            out.append(f"| {label} | 실행 안 됨 | - | - | - |")
            continue
        out.append(f"| {label} | {res.get('status')} | {len(res.get('attempts', []))} | "
                   f"{res.get('model', '-')} | {res.get('prompt_version', '-')} |")
    out += ["", "### 시도별 형식 검사", ""]
    for platform, res in texts.items():
        if not res:
            continue
        label = PLATFORMS[platform]["label"]
        if res.get("error"):
            out.append(f"- {label}: 오류 · {res['error']}")
        for a in res.get("attempts", []):
            verdict = "통과" if not a["problems"] else " / ".join(a["problems"])
            stats = _stats(a.get("stats", {}))
            out.append(f"- {label} {a['n']}차 ({a['model']}): {verdict}" + (f" · {stats}" if stats else ""))
            for skipped in a.get("fallbacks", []):
                out.append(f"  - 건너뛴 모델: {skipped}")
            for note in a.get("cleanup", []):
                out.append(f"  - 자동 정리: {note}")
        review = res.get("review")
        if review:
            out.append(f"- {label} 사실 점검 ({review.get('version')}, {review.get('model', '-')}): "
                       f"제안 {review.get('suggested', 0)}곳, 고침 {len(review.get('applied', []))}곳, "
                       f"확인 필요 {len(review.get('checks', []))}곳 {review.get('note', '')}".rstrip())
            for fix in review.get("applied", []):
                out.append(f"  - 고침: {fix['before']} → {fix['after']} ({fix.get('reason', '')})")
            for chk in review.get("checks", []):
                out.append(f"  - 확인 필요: {chk['sentence']} ({chk.get('reason', '')})")
    out += ["", "## 대표 이미지", ""]
    if image:
        out += [f"- 결과: {image.get('status')}", f"- 도구: {image.get('provider', '-')}",
                f"- 최종 이미지 프롬프트 ({image.get('prompt_version', '-')}, {image.get('prompt_model', '-')}): "
                f"{image.get('prompt', '-')}"]
        for rnd in image.get("rounds", []):
            chk = rnd.get("check")
            if not chk:
                verdict = "그림 점검 못 함 (Gemini 키 없음)"
            elif chk.get("error"):
                verdict = chk["error"]
            elif chk.get("ok"):
                verdict = f"그림 점검 통과 ({chk.get('model')})"
            else:
                verdict = f"그림 점검 걸림: {', '.join(chk.get('problems', []))} ({chk.get('notes', '')})"
            out.append(f"- {rnd['n']}차: {rnd.get('provider')} · {verdict}")
            out += [f"  - {f}" for f in rnd.get("filtered", [])]
            if rnd["n"] > 1 or len(image.get("rounds", [])) > 1:
                out.append(f"  - 프롬프트: {rnd.get('prompt')}")
        out += [f"- 건너뛴 경로: {e}" for e in image.get("errors", [])]
        if image.get("error"):
            out.append(f"- 오류: {image['error']}")
    else:
        out.append("- 기록 없음 (이미지 단계가 실행되지 않음)")
    out += ["", "## 노션 저장", ""]
    for platform, url in (notion.get("pages") or {}).items():
        out.append(f"- {PLATFORMS[platform]['label']}: {url}")
    out += [f"- 오류: {e}" for e in notion.get("errors", [])]
    if not notion:
        out.append("- 기록 없음")
    return "\n".join(out) + "\n"


def comment(inp: dict, texts: dict, image: dict, notion: dict, complete: bool) -> str:
    base = f"https://github.com/{os.environ.get('GITHUB_REPOSITORY', '')}/blob/main/"
    archive = base + urllib.parse.quote(f"결과물/기록/{inp['slug']}/")
    log = base + urllib.parse.quote(f"실행기록/{inp['slug']}.md")
    out = ["### 자동 생성 결과" + ("" if complete else " (일부 실패)"), "",
           f"주제: {inp['topic']}", "", "| 플랫폼 | 형식 검사 | 노션 |", "|---|---|---|"]
    pages = notion.get("pages") or {}
    for platform, res in texts.items():
        url = pages.get(platform)
        out.append(f"| {PLATFORMS[platform]['label']} | {(res or {}).get('status', '실행 안 됨')} | "
                   f"{'[열기](' + url + ')' if url else '-'} |")
    out.append(f"| 대표 이미지 | {(image or {}).get('status', '실행 안 됨')} | - |")
    out += ["", f"- 결과 파일: [결과물/기록/{inp['slug']}]({archive})",
            f"- 실행 기록: [실행기록/{inp['slug']}.md]({log})", f"- 실행 화면: {inp['run_url']}"]
    if notion.get("errors"):
        out += ["", "노션 저장 오류:"] + [f"- {e}" for e in notion["errors"]]
    return "\n".join(out) + "\n"


def main() -> None:
    inp = read("input.json")
    if not inp:
        raise SystemExit("input.json이 없어 기록할 수 없습니다")
    texts = {p: read(f"text-{p}.json") for p in PLATFORMS}
    image = read("image.json") or {}
    notion = read("notion.json") or {}
    jobs = json.loads(os.environ.get("JOB_RESULTS") or "{}")

    archive = config.RESULTS / "기록" / inp["slug"]
    archive.mkdir(parents=True, exist_ok=True)
    square, wide = config.OUT / "image.png", config.OUT / "image_wide.png"
    has_image = square.exists() and wide.exists()
    image_safe = image.get("safe") is not False  # 그림 점검에서 걸린 이미지는 대표 결과로 안 씀
    complete = has_image and image_safe and all(r and r.get("data") for r in texts.values())

    if has_image:
        Image.open(square).convert("RGB").save(archive / "대표이미지.jpg", quality=85)
        Image.open(wide).convert("RGB").save(archive / "대표이미지_가로.jpg", quality=85)
    for platform, res in texts.items():
        if res and res.get("data"):
            (archive / PLATFORMS[platform]["file"]).write_text(render(platform, res, inp, "jpg"), encoding="utf-8")

    if complete:  # 대표 결과는 빠짐없이 나온 실행으로만 바꾼다
        shutil.copy(square, config.RESULTS / "대표이미지.png")
        shutil.copy(wide, config.RESULTS / "대표이미지_가로.png")
        for platform, res in texts.items():
            (config.RESULTS / PLATFORMS[platform]["file"]).write_text(render(platform, res, inp, "png"),
                                                                     encoding="utf-8")
        current = {meta["file"] for meta in PLATFORMS.values()}
        for old in config.RESULTS.glob("*.md"):  # 플랫폼을 바꾼 뒤 남은 예전 대표 글 (기록/ 에는 그대로 남음)
            if old.name not in current:
                old.unlink()

    config.RUN_LOGS.mkdir(exist_ok=True)
    (config.RUN_LOGS / f"{inp['slug']}.md").write_text(scrub(run_log(inp, texts, image, notion, jobs)),
                                                        encoding="utf-8")
    (config.OUT / "comment.md").write_text(scrub(comment(inp, texts, image, notion, complete)), encoding="utf-8")
    (config.OUT / "commit_msg.txt").write_text(f"결과물: {inp['topic'][:50]} ({inp['slug']})\n", encoding="utf-8")
    print("완료" if complete else "일부만 완료")


if __name__ == "__main__":
    main()
