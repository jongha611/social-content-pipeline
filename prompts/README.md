# prompts 폴더 안내

모델에게 보내는 말은 전부 이 폴더에 있다. 코드는 실행할 때마다 이 파일들을 새로 읽으므로, 파일을 고쳐서 main에 커밋하면 다음 실행부터 바로 적용된다 (GitHub 웹에서 연필 아이콘으로 고쳐도 된다). 코드는 고칠 필요가 없다.

기본판(`social-content.yml`)과 Neon 실험판(`social-content-neon.yml`)은 서로 다른 파일을 읽는다. 이름 끝에 `_neon`이 붙은 파일이 Neon판 것이다. 한쪽을 고쳐도 다른 쪽에는 영향이 없다.

## 파일별 역할

| 이름 (기본판 / Neon판) | 언제 쓰이나 | 쓸 수 있는 자리표시자 |
|---|---|---|
| `common.md` / `common_neon.md` | 모든 요청의 시스템 프롬프트 (글쓴이 설정, 공통 규칙) | 없음 |
| `blog.md` / `blog_neon.md` | 벨로그 글 쓰기 | `{topic}` `{memo}` |
| `linkedin.md` / `linkedin_neon.md` | 링크드인 글 쓰기 (벨로그 글을 바탕으로) | `{topic}` `{memo}` `{blog_title}` `{blog_intro}` `{blog_headings}` `{blog_body}` |
| `x.md` / `x_neon.md` | X 영어 글 쓰기 (벨로그 글을 바탕으로) | 링크드인과 같음 |
| `retry_format.md` / `retry_format_neon.md` | 형식 검사에 걸렸을 때 다시 쓰라고 보내는 말 | `{problems}` |
| `review.md` / `review_neon.md` | 벨로그 글을 메모와 대조하는 사실 점검 | `{memo}` `{blog_title}` `{blog_body}` |
| `image.md` / `image_neon.md` | 대표 이미지용 영어 이미지 프롬프트 쓰기 | 기본판 `{topic}` `{blog_title}` `{blog_intro}`, Neon판은 `{memo}`도 |
| `image_brand_retry.md` / `image_brand_retry_neon.md` | 이미지 프롬프트에 금지 단어가 있을 때 다시 쓰라고 보내는 말 | `{bad_words}` |
| `image_banned_words.txt` / `image_banned_words_neon.txt` | 이미지 프롬프트에 있으면 안 되는 단어 목록 (코드가 검사) | 해당 없음 |
| `image_check.md` / `image_check_neon.md` | 그린 그림을 보여 주고 로고·글자·얼굴 등을 점검 | 기본판 없음, Neon판 `{topic}` `{memo}` |
| `image_check_labels.txt` / `image_check_labels_neon.txt` | 점검 항목이 걸렸을 때 붙는 이름 (기록과 다시 그리기 요청에 쓰임) | 해당 없음 |
| `image_redraw.md` / `image_redraw_neon.md` | 그림 점검에 걸려 다시 그릴 때 이미지 프롬프트 요청 끝에 붙는 말 | `{feedback}` |

실행 순서로 보면: `common` + `blog` → (걸리면 `retry_format`) → `review` → `linkedin`·`x` → `image` → (금지 단어면 `image_brand_retry`) → 그림 → `image_check` → (걸리면 `image_redraw`를 붙여 `image`부터 다시).

## 쓰는 규칙

- 자리표시자는 `{topic}`처럼 중괄호 안에 영어 소문자 이름을 쓴다. 위 표에 있는 이름만 채워진다. 다른 이름을 쓰면 `{이름}` 글자 그대로 모델에게 간다.
- JSON 예시의 중괄호(`{"title": "..."}`)는 그대로 둬도 된다. 자리표시자 이름과 겹치지 않으면 건드리지 않는다.
- 파일 맨 위 `<!-- version: v4 -->`는 버전 표시다. 고칠 때 올려 두면 노션 `프롬프트 버전`과 `실행기록/`에 남아서 어떤 버전으로 만든 글인지 알 수 있다. `<!-- -->` 안의 말은 모델에게 가지 않는다 (메모로 써도 된다).
- `.txt` 목록 파일은 한 줄에 하나씩 쓴다. `#`로 시작하는 줄과 빈 줄은 무시한다.
- JSON 형식 부분(답의 칸 이름)을 바꾸면 코드가 그 칸을 못 읽는다. 칸 이름은 그대로 두고 설명만 고친다. 점검 항목을 늘릴 때만 `image_check*.md`와 `image_check_labels*.txt`를 같이 고친다.
- 고친 뒤 확인: `python -m pipeline.prompts` 를 돌리면 파일마다 쓰인 자리표시자를 보여 주고, 채워지지 않을 이름(오타)이 있으면 `!!`로 알려 준다.

## 프롬프트가 아닌 것 (코드에 남은 것)

- 형식 검사 기준과 걸렸을 때의 문장(`pipeline/checks.py`, 예: "제목이 45자다. 40자 이내로 줄여라"): 글자 수 같은 숫자를 코드가 세서 문장을 만들기 때문에 코드에 둔다. 걸린 문장은 `retry_format`의 `{problems}`로 들어간다. 글자 수 기준을 바꾸려면 프롬프트 파일과 `checks.py`의 숫자를 같이 고친다.
- 모델 목록과 재시도 횟수: `pipeline/config.py` / `pipeline/config_neon.py`. temperature(창의성 정도): `pipeline/llm*.py`(글 0.8, 그림 점검 0.1)와 `pipeline/generate_text*.py`(사실 점검 0.2).
