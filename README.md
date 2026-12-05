# 소셜 콘텐츠 자동 생성 (세미나 C)

주제 하나를 넣으면 벨로그 글, 인스타그램 캡션, X 글과 대표 이미지를 만들어 노션 보관함과 이 저장소에 플랫폼별로 저장하는 자동화 워크플로우입니다. 실제 게시는 사람이 검토한 뒤 직접 합니다.

- 협업 도구(노션) 페이지 보기 링크: 정리 중
- 주제 입력 폼: [콘텐츠 만들기](../../issues/new?template=content-request.yml)

## 사용한 도구

| 역할 | 도구 |
|---|---|
| 입력 폼 | GitHub 이슈 폼 |
| 자동화 워크플로우 | GitHub Actions |
| 글 생성 | Gemini API (무료 등급) · 대체 경로 Cloudflare Workers AI 글 모델 |
| 이미지 생성 | Cloudflare Workers AI · FLUX.1 schnell · 대체 경로 Pollinations |
| 저장 | 노션 (Notion API) + 이 저장소의 `결과물/` 폴더 |

## 산출물 위치

| 미션 산출물 | 파일 |
|---|---|
| 1. 자동화 워크플로우 | `.github/workflows/social-content.yml`, `pipeline/`, `.github/ISSUE_TEMPLATE/content-request.yml` |
| 1. 워크플로우 구조 스크린샷 | `워크플로우구조.png` |
| 1. 단계별 역할과 연결 구조 설명 | `워크플로우설명.md` |
| 2. 플랫폼별 글 | `결과물/블로그.md`, `결과물/인스타그램.md`, `결과물/X_트위터.md` |
| 2. 대표 이미지 | `결과물/대표이미지.png` (정사각형), `결과물/대표이미지_가로.png` (벨로그 썸네일) |
| 2. 협업 도구 페이지 | 위 노션 링크, `결과물/협업도구페이지.png` |
| 3. 프롬프트 템플릿 문서 | `프롬프트템플릿.md`, 실제로 쓰는 프롬프트는 `prompts/` |
| 4. 코랩 세션 리포트 | `코랩세션리포트.md` (세션 후 추가) |
| 워크플로우 내보내기 | 워크플로우 정의 파일 `.github/workflows/social-content.yml` 자체 |

## 실행 방법

1. Issues → New issue → 콘텐츠 만들기 → 주제(필수), 내 메모(선택) 입력
2. 저장소 주인이 연 요청은 바로 실행되고, 다른 사람이 연 요청은 주인이 `생성` 라벨을 달면 실행
3. 몇 분 뒤 이슈에 결과 댓글이 달림 (노션 링크, 결과 파일, 실행 기록)

Actions 탭 → 소셜 콘텐츠 자동 생성 → Run workflow 로 직접 실행할 수도 있습니다.

## 필요한 시크릿

Settings → Secrets and variables → Actions 에 등록합니다. 키는 저장소 파일에 넣지 않습니다.

| 이름 | 용도 |
|---|---|
| `GEMINI_API_KEY` | 글 생성 |
| `CF_API_TOKEN`, `CF_ACCOUNT_ID` | 이미지 생성, 글 생성 대체 경로 |
| `NOTION_TOKEN` | 노션 저장 (노션 페이지에 연동을 연결해야 함) |
