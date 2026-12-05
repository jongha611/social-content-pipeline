"""저장소에 커밋되는 기록에 키·토큰 값이 섞이지 않게 지운다. (액션 로그는 GitHub가 따로 가린다)"""
import os

SECRET_ENVS = ("GEMINI_API_KEY", "CF_API_TOKEN", "CF_ACCOUNT_ID", "NOTION_TOKEN")


def scrub(obj):
    if isinstance(obj, str):
        for name in SECRET_ENVS:
            value = os.environ.get(name)
            if value and len(value) >= 6:
                obj = obj.replace(value, "***")
        return obj
    if isinstance(obj, dict):
        return {k: scrub(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    return obj
