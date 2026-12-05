"""글 생성 클라이언트. Gemini를 먼저 쓰고, 막히면 Cloudflare 글 모델로 넘어간다."""
import json
import os
import re
import time

import requests

from . import config


class LLMError(RuntimeError):
    pass


def _gemini(model: str, system: str, messages: list[dict], json_mode: bool, temperature: float) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    contents = [
        {"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
        for m in messages
    ]
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": contents,
        "generationConfig": {"temperature": temperature, "maxOutputTokens": 16384},
    }
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    r = requests.post(
        url,
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"], "Content-Type": "application/json"},
        json=body,
        timeout=180,
    )
    if r.status_code != 200:
        raise LLMError(f"gemini {model} HTTP {r.status_code}: {r.text[:300]}")
    data = r.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise LLMError(f"gemini {model}: 응답 후보 없음 {json.dumps(data, ensure_ascii=False)[:300]}")
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text.strip():
        raise LLMError(f"gemini {model}: 빈 응답 (finishReason={candidates[0].get('finishReason')})")
    return text


def _cloudflare(model: str, system: str, messages: list[dict], json_mode: bool, temperature: float) -> str:
    account = os.environ["CF_ACCOUNT_ID"]
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions"
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}] + messages,
        "temperature": temperature,
        "max_tokens": 4096,
    }
    headers = {"Authorization": f"Bearer {os.environ['CF_API_TOKEN']}"}
    if json_mode:  # JSON 모드를 지원하는 모델이면 JSON으로만 답하게 한다
        r = requests.post(url, headers=headers, json={**body, "response_format": {"type": "json_object"}},
                          timeout=180)
        if r.status_code == 400:  # 지원하지 않으면 JSON 모드 없이 다시
            r = requests.post(url, headers=headers, json=body, timeout=180)
    else:
        r = requests.post(url, headers=headers, json=body, timeout=180)
    if r.status_code != 200:
        raise LLMError(f"cloudflare {model} HTTP {r.status_code}: {r.text[:300]}")
    data = r.json()
    data = data.get("result", data)
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        if isinstance(data, dict) and data.get("response"):
            return data["response"]
        raise LLMError(f"cloudflare {model}: 응답 형식을 모름 {json.dumps(data, ensure_ascii=False)[:300]}")


_last_ok: tuple[str, str] | None = None  # 같은 잡 안에서는 한 번 성공한 모델을 계속 쓴다


def _candidates(prefer_lite: bool) -> list[tuple[str, str]]:
    found = []
    if os.environ.get("GEMINI_API_KEY"):
        models = config.GEMINI_MODELS
        if prefer_lite:
            models = [m for m in models if "lite" in m] + [m for m in models if "lite" not in m]
        found += [("gemini", m) for m in models]
    if os.environ.get("CF_API_TOKEN") and os.environ.get("CF_ACCOUNT_ID"):
        found += [("cloudflare", m) for m in config.CLOUDFLARE_TEXT_MODELS]
    if _last_ok in found:
        found.remove(_last_ok)
        found.insert(0, _last_ok)
    return found


def chat(system: str, messages: list[dict], json_mode: bool = True, temperature: float = 0.8,
         prefer_lite: bool = False) -> tuple[str, str, list[str]]:
    """(응답 글, 실제로 쓴 모델, 실패한 시도 기록)을 돌려준다."""
    global _last_ok
    candidates = _candidates(prefer_lite)
    if not candidates:
        raise LLMError("글 생성 키가 없습니다. GEMINI_API_KEY 또는 CF_API_TOKEN과 CF_ACCOUNT_ID 시크릿을 등록하세요.")
    failures: list[str] = []
    for provider, model in candidates:
        call = _gemini if provider == "gemini" else _cloudflare
        for attempt in range(2):
            try:
                text = call(model, system, messages, json_mode, temperature)
                _last_ok = (provider, model)
                return text, f"{provider}:{model}", failures
            except LLMError as e:
                failures.append(str(e)[:240])
                if re.search(r"HTTP (500|502|503|504)", str(e)) and attempt == 0:
                    time.sleep(6)  # 일시적인 서버 오류면 같은 모델로 한 번 더
                    continue
                break  # 할당량 초과(429), 모델 없음(404) 등은 다음 모델로
            except requests.RequestException as e:
                failures.append(f"{provider} {model} 연결 오류: {e}"[:240])
                break
    raise LLMError("모든 글 모델이 실패했습니다: " + " | ".join(failures))


def parse_json(text: str) -> dict:
    """모델 답에서 JSON 객체 하나를 꺼낸다.

    블로그 본문 안에 코드 블록(```)이 들어 있을 수 있어서, 통째로 읽기를 먼저 시도하고
    답 전체가 코드 블록으로 감싸였을 때만 껍데기를 벗긴다.
    """
    text = text.strip()
    candidates = [text]
    if text.startswith("```"):
        inner = re.sub(r"^```(?:json)?\s*", "", text)
        candidates.append(re.sub(r"\s*```$", "", inner))
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    raise ValueError("JSON 객체를 찾지 못함")
