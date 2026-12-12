"""[Neon 실험판] generate_image.py 복사본. 실행: python -m pipeline.generate_image_neon

블로그 글로 이미지 프롬프트를 만들고 대표 이미지를 생성한 뒤, 그림을 점검한다.

1. 이미지 프롬프트: Gemini 4 Hydrogen이 쓴다. 브랜드를 떠올리게 하는 말이 있으면 다시 쓰게 한다 (코드 검사)
2. 생성: Gemini 이미지 모델, 막히면 Cloudflare Workers AI (FLUX.1 schnell), 그다음 Pollinations(워터마크 있음)
3. 그림 점검: Gemini 4 Neon이 그림을 보고 로고·글자·얼굴·깨짐·주제 불일치를 확인, 걸리면 다시 그린다 (최대 3번)
정사각형(X)과 가로형(벨로그 썸네일·링크드인, 1.91:1) 두 장을 저장한다.
"""
import base64
import io
import json
import os
import random
import re
import sys
import traceback
import urllib.parse

import requests
from PIL import Image

from . import config_neon as config, llm_neon as llm, prompts
from .safety import scrub

# 이미지 프롬프트에 있으면 실제 로고가 그려질 수 있는 말
BRAND_WORDS = ["logo", "brand", "trademark", "social media", "instagram", "facebook", "twitter",
               "youtube", "tiktok", "github", "linkedin", "velog", "notion", "google", "apple",
               "app icon", "company name"]
MAX_ROUNDS = 3


def make_image_prompt(inp: dict, blog: dict, feedback: str | None = None) -> dict:
    system, _ = prompts.load("common_neon.md")
    template, version = prompts.load("image_neon.md")
    d = blog.get("data") or {}
    user = prompts.fill(template, topic=inp["topic"], memo=inp.get("memo") or "(없음)",
                        blog_title=d.get("title", ""), blog_intro=d.get("intro", ""))
    if feedback:
        user += f"\n\n이전 그림 점검에서 걸린 점: {feedback}\n이 점이 생기지 않는 장면으로 바꿔라."
    messages = [{"role": "user", "content": user}]
    filtered: list[str] = []
    prompt, model = "", ""
    for _ in range(3):
        text, model, _ = llm.chat(system, messages, prefer=config.IMAGE_PROMPT_MODELS)
        prompt = str(llm.parse_json(text).get("image_prompt", "")).strip()
        bad = [w for w in BRAND_WORDS if re.search(rf"\b{re.escape(w)}s?\b", prompt.lower())]
        if prompt and not bad:
            break
        filtered.append(f"걸러낸 말: {', '.join(bad) or '빈 프롬프트'}")
        messages += [{"role": "assistant", "content": text},
                     {"role": "user", "content": f"이미지 프롬프트에 실제 브랜드를 떠올리게 하는 말({', '.join(bad)})이 있다. "
                                                 "그런 것 없이 이름 없는 도형으로 다시 써라. 같은 JSON 형식."}]
    if not prompt:
        raise RuntimeError("이미지 프롬프트가 비어 있음")
    return {"prompt": prompt, "version": f"image {version}", "model": model, "filtered": filtered}


def gemini_image(prompt: str) -> bytes:
    return llm.generate_image(config.GEMINI_IMAGE_MODEL, prompt)


def cloudflare(prompt: str) -> bytes:
    account, token = os.environ["CF_ACCOUNT_ID"], os.environ["CF_API_TOKEN"]
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{config.CLOUDFLARE_IMAGE_MODEL}"
    r = requests.post(url, headers={"Authorization": f"Bearer {token}"},
                      json={"prompt": prompt, "steps": 8}, timeout=120)  # 이 모델은 seed를 받지 않음
    if r.status_code != 200:
        raise RuntimeError(f"cloudflare HTTP {r.status_code}: {r.text[:300]}")
    if r.headers.get("content-type", "").startswith("image/"):
        return r.content
    data = r.json()
    image = (data.get("result") or {}).get("image") or data.get("image")
    if not image:
        raise RuntimeError(f"cloudflare 응답에 image가 없음: {str(data)[:300]}")
    return base64.b64decode(image)


def pollinations(prompt: str) -> bytes:
    seed = random.randint(1, 2_000_000_000)
    url = ("https://image.pollinations.ai/prompt/" + urllib.parse.quote(prompt)
           + f"?width=1024&height=1024&model=flux&nologo=true&seed={seed}")
    r = requests.get(url, timeout=180)
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
        raise RuntimeError(f"pollinations HTTP {r.status_code}: {r.text[:200]}")
    return r.content


def generate(prompt: str, errors: list[str]) -> tuple[bytes, str]:
    providers = []
    if os.environ.get("GEMINI_API_KEY"):
        providers.append((f"Gemini · {config.GEMINI_IMAGE_MODEL}", gemini_image))
    if os.environ.get("CF_API_TOKEN") and os.environ.get("CF_ACCOUNT_ID"):
        providers.append(("Cloudflare Workers AI · FLUX.1 schnell", cloudflare))
    providers.append(("Pollinations · flux (키 없는 공개 경로, 워터마크 있음)", pollinations))
    for name, fn in providers:
        try:
            return fn(prompt), name
        except Exception as e:
            errors.append(f"{name}: {e}"[:300])
    raise RuntimeError("모든 이미지 경로가 실패했습니다")


def check_image(img: Image.Image, topic: str = "", memo: str = "") -> dict | None:
    """Gemini로 그림을 점검한다. 키가 없거나 점검이 실패하면 None."""
    if not os.environ.get("GEMINI_API_KEY"):
        return None
    system, _ = prompts.load("common_neon.md")
    template, version = prompts.load("image_check_neon.md")
    template = prompts.fill(template, topic=topic or "(없음)", memo=memo or "(없음)")
    buf = io.BytesIO()
    img.resize((768, 768)).save(buf, "JPEG", quality=85)
    try:
        text, model, _ = llm.chat_with_image(system, template, buf.getvalue(), prefer=config.IMAGE_CHECK_MODELS)
        result = llm.parse_json(text)
    except Exception as e:
        return {"error": f"그림 점검 실패: {e}"[:300], "version": f"image_check {version}"}
    problems = [label for key, label in (("logo", "로고·상표처럼 보이는 것"), ("text", "읽을 수 있는 글자"),
                                         ("face", "사람 얼굴"), ("broken", "깨진 형태"),
                                         ("off_topic", "주제와 맞지 않거나 대상을 틀리게 그림"),
                                         ("too_small", "대상이 너무 작아 썸네일에서 안 보임"))
                if result.get(key) is True]
    return {"ok": not problems, "problems": problems, "notes": str(result.get("notes", ""))[:200],
            "model": model, "version": f"image_check {version}"}


def fit_wide(img: Image.Image, size=(1200, 628)) -> Image.Image:
    """정사각형 그림을 자르지 않고 가로 캔버스 가운데에 놓는다. 여백은 그림 테두리 평균 색으로 채운다."""
    w, h = size
    sq = center_crop(img, 1, 1).convert("RGB")
    small = sq.resize((h, h), Image.LANCZOS)
    px = sq.load(); n = sq.size[0]
    edge = [px[x, y] for x in range(0, n, 8) for y in (0, n - 1)] + [px[x, y] for y in range(0, n, 8) for x in (0, n - 1)]
    bg = tuple(sum(c[i] for c in edge) // len(edge) for i in range(3))
    canvas = Image.new("RGB", size, bg)
    canvas.paste(small, ((w - h) // 2, 0))
    return canvas


def center_crop(img: Image.Image, ratio_w: float, ratio_h: float) -> Image.Image:
    w, h = img.size
    target = ratio_w / ratio_h
    if w / h > target:
        new_w = int(h * target)
        left = (w - new_w) // 2
        return img.crop((left, 0, left + new_w, h))
    new_h = int(w / target)
    top = (h - new_h) // 2
    return img.crop((0, top, w, top + new_h))


def main() -> None:
    config.OUT.mkdir(exist_ok=True)
    info: dict = {"errors": [], "rounds": []}
    try:
        inp = json.loads((config.OUT / "input.json").read_text(encoding="utf-8"))
        blog = json.loads((config.OUT / "text-blog.json").read_text(encoding="utf-8"))
        feedback, img, provider, made = None, None, "", {}
        for n in range(1, MAX_ROUNDS + 1):
            made = make_image_prompt(inp, blog, feedback)
            raw, provider = generate(made["prompt"], info["errors"])
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            check = check_image(img, inp["topic"], inp.get("memo", ""))
            info["rounds"].append({"n": n, "prompt": made["prompt"], "filtered": made["filtered"],
                                   "provider": provider, "check": check})
            print(f"[image] {n}차 {provider} / 점검: {check}")
            if not check or check.get("error") or check.get("ok"):
                break
            feedback = ", ".join(check["problems"]) + (f" ({check['notes']})" if check.get("notes") else "")
        last = info["rounds"][-1]["check"]
        info["safe"] = None if not last or last.get("error") else bool(last.get("ok"))
        info.update({"prompt": made["prompt"], "prompt_version": made["version"], "prompt_model": made["model"],
                     "provider": provider, "source_size": list(img.size)})
        center_crop(img, 1, 1).resize((1080, 1080), Image.LANCZOS).save(config.OUT / "image.png")
        fit_wide(img).save(config.OUT / "image_wide.png")
        info["status"] = {True: "성공 (그림 점검 통과)", None: "성공 (그림 점검 못 함)",
                          False: "점검 실패 (사람이 확인 필요)"}[info["safe"]]
    except Exception as e:
        info.update({"status": "오류", "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-2000:]})
        (config.OUT / "image.json").write_text(json.dumps(scrub(info), ensure_ascii=False, indent=2), encoding="utf-8")
        print(info["error"], file=sys.stderr)
        sys.exit(1)
    (config.OUT / "image.json").write_text(json.dumps(scrub(info), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"이미지: {info['status']} / {info['provider']} / {info['prompt'][:80]}")


if __name__ == "__main__":
    main()
