"""플랫폼별 형식 검사. 걸린 점은 모델에게 그대로 돌려줘서 다시 쓰게 한다."""
import re
import unicodedata

from .config import LINK_PLACEHOLDER, X_LINK_PLACEHOLDER

URL_RE = re.compile(r"https?://\S+")
HASHTAG_RE = re.compile(r"#[^\s#.,!?;:()\[\]{}\"'“”‘’·]+")
TAG_FORMAT_RE = re.compile(r"#[^\s#]+")
HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
CODE_FENCE_RE = re.compile(r"```.*?```", re.S)
HANGUL_RE = re.compile(r"[\uac00-\ud7a3\u3131-\u318e]")


def _without_code(text: str) -> str:
    return CODE_FENCE_RE.sub("", text)


def han_problems(text: str) -> list[str]:
    """한국어 글에 한자(중국어)가 섞였는지. 코드 블록 안은 보지 않는다."""
    found = sorted(set(HAN_RE.findall(_without_code(text))))
    return [f"한자(중국어)가 섞였다: {', '.join(found[:5])}. 한국어로 바꿔라"] if found else []


def formal_count(text: str) -> int:
    """~습니다/~입니다 같은 존댓말 문장 수."""
    return len(re.findall(r"니다[.!?]", _without_code(text)))


def plain_count(text: str) -> int:
    """~다로 끝나는 평서체 문장 수 (~니다 제외)."""
    return len(re.findall(r"(?<!니)다[.!?]", _without_code(text)))


def yo_count(text: str) -> int:
    """~요로 끝나는 해요체 문장 수."""
    return len(re.findall(r"요[.!?~]|요\s*$", _without_code(text), re.M))


def x_weighted_length(text: str) -> int:
    """X(트위터) 방식 글자 수 (twitter-text v3).

    라틴 문자·숫자·기본 문장부호는 1, 한글·한자·이모지 등은 2, 링크는 길이와 상관없이 23.
    이모지 조합(ZWJ)은 조금 넉넉하게(많게) 센다.
    """
    text = unicodedata.normalize("NFC", text)
    count = 23 * (len(URL_RE.findall(text)) + text.count(LINK_PLACEHOLDER) + text.count(X_LINK_PLACEHOLDER))
    text = URL_RE.sub("", text).replace(LINK_PLACEHOLDER, "").replace(X_LINK_PLACEHOLDER, "")
    for ch in text:
        cp = ord(ch)
        if cp in (0x200D, 0xFE0E, 0xFE0F):
            continue
        light = (cp <= 0x10FF or 0x2000 <= cp <= 0x200D
                 or 0x2010 <= cp <= 0x201F or 0x2032 <= cp <= 0x2037)
        count += 1 if light else 2
    return count


def _tags(data: dict) -> list[str]:
    tags = data.get("hashtags") or data.get("tags") or []
    if isinstance(tags, str):
        tags = tags.split()
    return [str(t).strip() for t in tags if str(t).strip()]


def check_blog(d: dict) -> tuple[list[str], dict]:
    problems = []
    title = str(d.get("title", "")).strip()
    intro = str(d.get("intro", "")).strip()
    tags = _tags(d)
    body = str(d.get("body_markdown", ""))
    if not title:
        problems.append("title이 비어 있다")
    elif len(title) > 40:
        problems.append(f"제목이 {len(title)}자다. 40자 이내로 줄여라")
    if not intro:
        problems.append("intro(포스트 소개)가 비어 있다")
    elif len(intro) > 150:
        problems.append(f"포스트 소개가 {len(intro)}자다. 150자 이내로 줄여라")
    if not 3 <= len(tags) <= 5:
        problems.append(f"태그가 {len(tags)}개다. 3~5개로 맞춰라")
    chars = len(body)
    if chars < 1500:
        problems.append(f"본문이 {chars}자다. 1,500자 이상으로 늘려라 (소제목마다 두세 문단)")
    elif chars > 4000:
        problems.append(f"본문이 {chars}자다. 3,000자 이내로 줄여라")
    headings = re.findall(r"^##\s+\S", body, re.M)
    if len(headings) < 3:
        problems.append(f"소제목(##)이 {len(headings)}개다. 3개 이상 넣어라")
    if re.search(r"^#\s", body, re.M):
        problems.append("본문에 # 제목을 넣었다. 제목은 title에만 쓰고 본문 소제목은 ##로")
    if re.search(r"^\s*\|.*\|\s*$", body, re.M):
        problems.append("표를 썼다. 표 없이 문장이나 목록으로 바꿔라")
    problems += han_problems(title + "\n" + intro + "\n" + body)
    formal, plain = formal_count(body), plain_count(body)
    if formal >= 3 and formal > plain * 0.3:
        problems.append(f"존댓말(~습니다) 문장이 {formal}개다. 모든 문장을 평서체(~다)로 바꿔라")
    return problems, {"chars": chars, "headings": len(headings), "tags": len(tags), "formal": formal}


def check_linkedin(d: dict) -> tuple[list[str], dict]:
    problems = []
    post = str(d.get("post", "")).strip()
    tags = _tags(d)
    lines = [ln.strip() for ln in post.splitlines() if ln.strip()]
    first = lines[0] if lines else ""
    paragraphs = [p for p in re.split(r"\n\s*\n", post) if p.strip()]
    chars = len(post)
    full = post + ("\n\n" + " ".join(tags) if tags else "")
    if not post:
        problems.append("post가 비어 있다")
    elif chars < 400:
        problems.append(f"post가 {chars}자다. 400~1,200자로 늘려라 (문단 3~5개)")
    elif chars > 1500:
        problems.append(f"post가 {chars}자다. 1,200자 안팎으로 줄여라")
    if len(full) > 3000:
        problems.append("post와 해시태그를 합쳐 3,000자를 넘었다")
    if len(first) > 80:
        problems.append(f"첫 줄이 {len(first)}자다. 휴대폰 '더보기' 전에 보이도록 80자 이내로 줄여라")
    if len(paragraphs) < 3:
        problems.append(f"문단이 {len(paragraphs)}개다. 빈 줄(\\n\\n)로 나눠 첫 줄 + 문단 3~5개로 써라")
    if not 3 <= len(tags) <= 5:
        problems.append(f"해시태그가 {len(tags)}개다. 3~5개로 맞춰라")
    bad = [t for t in tags if not TAG_FORMAT_RE.fullmatch(t)]
    if bad:
        problems.append(f"해시태그 형식이 틀렸다(#로 시작, 띄어쓰기 없음): {bad}")
    in_post = HASHTAG_RE.findall(post)
    if in_post:
        problems.append(f"post 본문에 해시태그 {len(in_post)}개를 넣었다. 해시태그는 hashtags에만")
    if LINK_PLACEHOLDER not in post:
        problems.append(f"벨로그 글 주소가 들어갈 자리 {LINK_PLACEHOLDER}를 post 마지막 문단에 넣어라")
    formal, plain, yo = formal_count(post), plain_count(post), yo_count(post)
    if formal < max(plain, yo) or formal == 0:
        problems.append(f"합니다체 문장이 {formal}개, 반말(~다) {plain}개, 해요체 {yo}개다. 모든 문장을 합니다체(~했습니다)로 바꿔라")
    problems += han_problems(post)
    return problems, {"chars": len(full), "post_chars": chars, "first_line": len(first),
                      "paragraphs": len(paragraphs), "hashtags": len(tags)}


def x_text(d: dict) -> str:
    post = str(d.get("post", "")).strip()
    tags = _tags(d)
    return (post + ("\n\n" + " ".join(tags) if tags else "")).strip()


def check_x(d: dict) -> tuple[list[str], dict]:
    """X는 해외 AI 커뮤니티용 영어 글. 링크된 블로그가 한국어라는 표시를 붙인다."""
    problems = []
    post = str(d.get("post", "")).strip()
    tags = _tags(d)
    text = x_text(d)
    weighted = x_weighted_length(text)
    if not post:
        problems.append("post is empty")
    if weighted > 280:
        problems.append(f"X counts {weighted} characters (links count 23). Shorten to 280 or less, post about 200 characters")
    if HANGUL_RE.search(text):
        problems.append("Korean characters found. Write the post and hashtags in English only")
    if len(tags) > 2:
        problems.append(f"{len(tags)} hashtags. Use 1-2")
    if HASHTAG_RE.findall(post):
        problems.append("Hashtags inside post. Put them only in hashtags")
    if X_LINK_PLACEHOLDER not in post:
        problems.append(f"Put the link placeholder {X_LINK_PLACEHOLDER} at the end of post")
    if not re.search(r"in Korean", post, re.I):
        problems.append("Add (post in Korean) before the link so readers know the blog is written in Korean")
    return problems, {"chars": len(text), "x_weighted": weighted, "hashtags": len(tags)}


CHECKERS = {"blog": check_blog, "linkedin": check_linkedin, "x": check_x}
