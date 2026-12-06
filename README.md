# BOOK:plan

현재 버전은 도서 검색과 판본 선택, 독서 분량 계산, 달력에서 마지막 페이지 기록, 완독 목록, 도서 추천, 소장 도서관 조회를 제공합니다.

## 실행

1. 프로젝트 폴더에서 `python -m pip install -r requirements.txt`를 실행합니다.
2. `.env.example`을 `.env`로 복사합니다. 필요한 키를 서버에서 설정합니다. 선택 기능인 자연어 분석과 진단에는 OPENAI_API_KEY를 사용합니다.
3. `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`을 실행합니다.
4. 브라우저에서 [BOOK:plan](http://127.0.0.1:8000/)을 열고 [API 문서](http://127.0.0.1:8000/docs)에서 서버 API를 확인합니다.

책을 펼친 뒤 목표를 입력하고, 응답 아래의 **실행 단계와 Tool 이력**을 열면 조회 순서, 재계획, 실패 사유와 소요 시간이 표시됩니다. **현재 책 → 계획 저장**으로 서버 저장을 시작합니다. 하단의 **저장한 계획 관리**에서 목록, 상세, 수정 및 삭제를 사용할 수 있습니다.

달력 기록과 책장·포스트잇은 브라우저에 저장됩니다. 관리 화면에서 저장한 계획과 실행 이벤트는 서버의 SQLite에 저장됩니다. 근접 도서관 검색은 도서관 버튼을 직접 눌러 시작합니다.

## 외부 API와 이용 조건

| 서비스 | 용도와 정책 |
|---|---|
| Google Books | 공개 도서 후보와 표지. Books API를 활성화한 프로젝트 키를 사용하며 할당량은 해당 프로젝트 콘솔에서 확인합니다. [사용법](https://developers.google.com/books/docs/v1/using) · [약관](https://developers.google.com/books/terms) |
| Open Library | ISBN 상세와 페이지 수. 기본 초당 1회, 앱 이름과 연락처를 표시한 요청은 초당 3회로 안내합니다. 대량 수집 대신 사용자 조회에 사용합니다. [개발자 문서](https://openlibrary.org/developers/api) |
| 도서관 정보나루 | 참여 도서관의 소장·대출 정보와 연관 도서. 승인 키가 필요하며 서버 IP 등록 시 일 30,000건 제한이 공지돼 있습니다. 대출 상태는 전날 기준입니다. [이용 안내](https://www.data4library.kr/apiUtilization) · [이용약관](https://www.data4library.kr/newSub01_01) · [호출 제한](https://www.data4library.kr/noticeV?cn=194) |
| OpenAI API | 자연어 독서 조건 추출과 요청한 경고 진단에 사용합니다. 키가 없으면 규칙 기반 분석이 작동합니다. |

## 프로젝트 문서

- [요구사항 및 기획 검증](docs/requirements.md)
- [Agent 설계](docs/agent-design.md)
- [Tool 정의](docs/tools.md)
- [API 명세](docs/api.md)

## Three.js 장면 소스

서재 모델과 두 카메라 전환의 소스는 `scene/room.js`에 있습니다. 실행에는 `assets/study`의 렌더 파일을 사용합니다. 장면을 다시 렌더링하려면 `scene` 폴더에서 `npm ci`를 실행하고 Python에 `Pillow`, `playwright`, `imageio-ffmpeg`를 설치합니다. Edge가 설치된 환경에서 `python render.py`로 책 모션을, `python render.py --shelf`로 책장 모션을 생성할 수 있습니다.



## 책 맞춤 플레이리스트

서재의 유선 헤드폰을 누르면 현재 책의 제목·분류·소개를 바탕으로 고른 곡이 표시됩니다. 곡을 누르면 FastAPI 서버가 YouTube에서 임베드 가능한 영상을 검색하고, 검색 결과를 앱의 YouTube IFrame에 표시합니다. 검색에 실패하면 YouTube 검색 링크를 이용할 수 있습니다.

앱 안 재생을 사용하려면 Google Cloud 프로젝트에서 YouTube Data API v3를 활성화한 뒤, YouTube 전용 API 키를 로컬 `.env`의 `YOUTUBE_API_KEY`에 설정하세요. 프로젝트의 검색 한도는 Google Cloud 콘솔에서 확인합니다. 검색은 곡을 누를 때만 실행하며, 검색 결과 영상 ID는 서버에서 최대 한 시간 캐시합니다. [YouTube API 설정](https://developers.google.com/youtube/data/guides/authentication) · [할당량 안내](https://developers.google.com/youtube/data/determine_quota_cost) · [IFrame 플레이어](https://developers.google.com/youtube/iframe_api_reference)
