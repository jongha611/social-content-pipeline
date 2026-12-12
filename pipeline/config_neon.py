"""[Neon 실험판] config.py 복사본.

플랫폼 규칙, 모델 목록, 경로를 한곳에 모은 설정."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT / "prompts"
OUT = ROOT / "out"            # 잡 사이에 아티팩트로 넘기는 작업 폴더 (커밋하지 않음)
RESULTS = ROOT / "결과물"
RUN_LOGS = ROOT / "실행기록"

# 글 생성 모델. 위에서부터 시도하고, 할당량 초과나 모델 없음이면 다음으로 넘어간다.
GEMINI_MODELS = [
    "gemini-4-neon",            # 글 쓰기·사실 점검 기본 모델
    "gemini-flash-latest",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.7-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
]
# Gemini 키가 없거나 전부 막혔을 때 쓰는 대체 글 모델 (Cloudflare Workers AI)
CLOUDFLARE_TEXT_MODELS = [
    "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    "@cf/qwen/qwen3-30b-a3b-fp8",
]
CLOUDFLARE_IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"

# 역할별로 먼저 시도할 모델. 실패하면 GEMINI_MODELS 순서로 넘어간다.
IMAGE_PROMPT_MODELS = ["gemini-4-hydrogen"]   # 이미지 프롬프트 쓰기
IMAGE_CHECK_MODELS = ["gemini-4-neon"]        # 그림 점검 (그림을 보고 판단)
# 그림 그리기. Gemini 4 Neon은 글만 출력해서 그림은 Gemini 이미지 모델이 그린다. 막히면 Cloudflare FLUX.
GEMINI_IMAGE_MODEL = "gemini-nano-banana-3"

PLATFORMS = {
    "blog": {"label": "블로그(벨로그)", "file": "블로그.md", "prompt": "blog_neon.md"},
    "linkedin": {"label": "링크드인", "file": "링크드인.md", "prompt": "linkedin_neon.md"},
    "x": {"label": "X", "file": "X_트위터.md", "prompt": "x_neon.md"},  # X는 해외 AI 커뮤니티용 영어 글
}

MAX_RETRIES = 2          # 형식 검사에 걸리면 최대 두 번 더 생성
LINK_PLACEHOLDER = "[링크]"    # 링크드인 글에서 벨로그 주소가 들어갈 자리
X_LINK_PLACEHOLDER = "[LINK]"  # X(영어) 글에서 벨로그 주소가 들어갈 자리 (X는 링크를 23자로 셈)
