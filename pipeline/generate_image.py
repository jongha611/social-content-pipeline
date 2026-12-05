"""블로그 글로 이미지 프롬프트를 만들고 대표 이미지를 생성한다.

1순위 Cloudflare Workers AI (FLUX.1 schnell), 막히면 Pollinations(키 없는 공개 경로)로 넘어간다.
정사각형(인스타그램·X)과 가로형(벨로그 썸네일) 두 장을 저장한다.
"""
import base64
import io
import json
import os
import random
import sys
import traceback
import urllib.parse

import requests
from PIL import Image

from . import config, llm, prompts
from .safety import scrub


def make_image_prompt(inp: dict, blog: dict) -> tuple[str, str, str]:
    system, _ = prompts.load("common.md")
    template, version = prompts.load("image.md")
    d = blog.get("data") or {}
    user = prompts.fill(template, topic=inp["topic"], blog_title=d.get("title", ""),
                        blog_intro=d.get("intro", ""))
    text, model, _ = llm.chat(system, [{"role": "user", "content": user}], prefer_lite=True)
    prompt = str(llm.parse_json(text).get("image_prompt", "")).strip()
    if not prompt:
        raise RuntimeError("이미지 프롬프트가 비어 있음")
    return prompt, version, model


def cloudflare(prompt: str, seed: int) -> bytes:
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


def pollinations(prompt: str, seed: int) -> bytes:
    url = ("https://image.pollinations.ai/prompt/" + urllib.parse.quote(prompt)
           + f"?width=1024&height=1024&model=flux&nologo=true&seed={seed}")
    r = requests.get(url, timeout=180)
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
        raise RuntimeError(f"pollinations HTTP {r.status_code}: {r.text[:200]}")
    return r.content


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
    info: dict = {"errors": []}
    try:
        inp = json.loads((config.OUT / "input.json").read_text(encoding="utf-8"))
        blog = json.loads((config.OUT / "text-blog.json").read_text(encoding="utf-8"))
        prompt, version, model = make_image_prompt(inp, blog)
        info.update({"prompt": prompt, "prompt_version": f"image {version}", "prompt_model": model})

        seed = random.randint(1, 2_000_000_000)
        providers = []
        if os.environ.get("CF_API_TOKEN") and os.environ.get("CF_ACCOUNT_ID"):
            providers.append(("Cloudflare Workers AI · FLUX.1 schnell", cloudflare))
        providers.append(("Pollinations · flux (키 없는 공개 경로)", pollinations))
        raw = None
        for name, fn in providers:
            try:
                raw = fn(prompt, seed)
                info.update({"provider": name, "seed": seed})
                break
            except Exception as e:
                info["errors"].append(f"{name}: {e}"[:300])
        if raw is None:
            raise RuntimeError("모든 이미지 경로가 실패했습니다")

        img = Image.open(io.BytesIO(raw)).convert("RGB")
        info["source_size"] = list(img.size)
        center_crop(img, 1, 1).resize((1080, 1080), Image.LANCZOS).save(config.OUT / "image.png")
        center_crop(img, 1.91, 1).resize((1200, 628), Image.LANCZOS).save(config.OUT / "image_wide.png")
        info["status"] = "성공"
    except Exception as e:
        info.update({"status": "오류", "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-2000:]})
        (config.OUT / "image.json").write_text(json.dumps(scrub(info), ensure_ascii=False, indent=2), encoding="utf-8")
        print(info["error"], file=sys.stderr)
        sys.exit(1)
    (config.OUT / "image.json").write_text(json.dumps(scrub(info), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"이미지: {info['provider']} / {info['prompt'][:80]}")


if __name__ == "__main__":
    main()
