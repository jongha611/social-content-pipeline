"""[Neon 실험판] generate_text.py 복사본. 실행: python -m pipeline.generate_text_neon --platform blog

플랫폼 하나의 글을 만들고, 형식 검사를 통과할 때까지 최대 두 번 더 다시 만든다.

블로그는 주제와 메모로 쓰고, 링크드인(한국어)과 X(영어)는 완성된 블로그 글을 바탕으로 줄여서 쓴다.
"""
import argparse
import json
import re
import sys
import traceback

from . import checks, config_neon as config, llm_neon as llm, prompts
from .safety import scrub


def _read(name: str) -> dict:
    return json.loads((config.OUT / name).read_text(encoding="utf-8"))


def _blog_context() -> dict:
    blog = _read("text-blog.json")
    d = blog.get("data") or {}
    body = d.get("body_markdown", "")
    headings = re.findall(r"^##\s+(.+)$", body, re.M)
    return {
        "blog_title": d.get("title", ""),
        "blog_intro": d.get("intro", ""),
        "blog_headings": " / ".join(h.strip() for h in headings),
        "blog_body": body[:3500],
    }


def _review_blog(system: str, data: dict, memo: str) -> tuple[dict, dict]:
    """형식 검사를 통과한 블로그 글을 메모와 대조해 점검한다 (사실 점검).

    type fix 는 고치고(after가 비면 지움), type check 는 고치지 않고 '게시 전 확인' 목록에만 올린다.
    """
    template, version = prompts.load("review_neon.md")
    user = prompts.fill(template, memo=memo or "(없음)", blog_title=data.get("title", ""),
                        blog_body=data.get("body_markdown", ""))
    info: dict = {"version": f"review {version}", "suggested": 0, "applied": [], "checks": [], "note": ""}
    try:
        text, model, _ = llm.chat(system, [{"role": "user", "content": user}], temperature=0.2)
        info["model"] = model
        fixes = llm.parse_json(text).get("fixes") or []
    except Exception as e:
        info["note"] = f"사실 점검 실패, 원문 유지: {e}"[:300]
        return data, info
    info["suggested"] = len(fixes)
    body = data.get("body_markdown", "")
    applied, missing = [], 0
    for fix in fixes:
        if not isinstance(fix, dict):
            continue
        kind = str(fix.get("type", "fix")).strip().lower()
        before, after = str(fix.get("before", "")).strip(), str(fix.get("after", "")).strip()
        reason = str(fix.get("reason", "")).strip()
        if not before or before not in body:
            missing += 1
            continue
        if kind == "check":
            info["checks"].append({"sentence": before, "reason": reason})
            continue
        if before == after:
            continue
        body = body.replace(before, after, 1)
        applied.append({"before": before, "after": after or "(지움)", "reason": reason})
    body = re.sub(r"[ \t]{2,}", " ", body)
    body = re.sub(r"\n{3,}", "\n\n", body)
    if missing:
        info["note"] = f"원문에서 못 찾은 제안 {missing}개는 건너뜀"
    if not applied:
        return data, info
    revised = {**data, "body_markdown": body}
    problems, _ = checks.check_blog(revised)
    if problems:
        info["note"] = "고친 글이 형식 검사에 걸려 원문 유지: " + " / ".join(problems)
        return data, info
    info["applied"] = applied
    return revised, info


def run(platform: str) -> dict:
    inp = _read("input.json")
    system, common_v = prompts.load("common_neon.md")
    template, platform_v = prompts.load(config.PLATFORMS[platform]["prompt"])
    retry_template, _ = prompts.load("retry_format_neon.md")
    values = {"topic": inp["topic"], "memo": inp["memo"] or "(없음)"}
    if platform != "blog":
        values.update(_blog_context())
    messages = [{"role": "user", "content": prompts.fill(template, **values)}]

    attempts, data = [], None
    for n in range(1, config.MAX_RETRIES + 2):
        text, model, fallbacks = llm.chat(system, messages)
        cleanup = []
        try:
            data = llm.parse_json(text)
            if platform == "blog":  # 두 모델 모두 본문 첫 줄에 # 제목을 넣어서 코드로 지운다
                body = str(data.get("body_markdown", ""))
                stripped = re.sub(r"\A\s*#\s[^\n]*\n+", "", body)
                if stripped != body:
                    data["body_markdown"] = stripped
                    cleanup.append("본문 첫 줄 # 제목을 지움")
            problems, stats = checks.CHECKERS[platform](data)
        except (ValueError, json.JSONDecodeError) as e:
            data, problems, stats = None, [f"JSON 형식으로 답하지 않았다 ({e})"], {}
        attempts.append({"n": n, "model": model, "problems": problems, "stats": stats, "fallbacks": fallbacks,
                         "cleanup": cleanup})
        print(f"[{platform}] {n}차 {model}: {'통과' if not problems else ' / '.join(problems)}")
        if not problems:
            break
        messages += [
            {"role": "assistant", "content": text},
            {"role": "user", "content": prompts.fill(retry_template, problems="\n- ".join(problems))},
        ]

    passed = not attempts[-1]["problems"]
    review = None
    if platform == "blog" and passed and data:
        data, review = _review_blog(system, data, inp["memo"])
        attempts[-1]["stats"] = checks.check_blog(data)[1]
        print(f"[blog] 사실 점검: 제안 {review['suggested']}곳, 고침 {len(review['applied'])}곳, "
              f"확인 필요 {len(review['checks'])}곳 {review['note']}")
    status = ("통과" if len(attempts) == 1 else "재생성 후 통과") if passed else "실패"
    version = f"common {common_v} · {platform} {platform_v}" + (f" · {review['version']}" if review else "")
    return {
        "platform": platform,
        "status": status,
        "data": data,
        "attempts": attempts,
        "review": review,
        "model": attempts[-1]["model"],
        "prompt_version": version,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--platform", choices=list(config.PLATFORMS), required=True)
    platform = parser.parse_args().platform
    config.OUT.mkdir(exist_ok=True)
    out_path = config.OUT / f"text-{platform}.json"
    try:
        result = run(platform)
    except Exception as e:  # 실패해도 기록을 남겨서 저장 단계가 이유를 보고할 수 있게
        result = {"platform": platform, "status": "오류", "error": f"{type(e).__name__}: {e}",
                  "trace": traceback.format_exc()[-2000:]}
        out_path.write_text(json.dumps(scrub(result), ensure_ascii=False, indent=2), encoding="utf-8")
        print(result["error"], file=sys.stderr)
        sys.exit(1)
    out_path.write_text(json.dumps(scrub(result), ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
