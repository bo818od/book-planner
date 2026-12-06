# Tool 정의

아래 세 Tool은 외부 API를 호출합니다. 계획 관리와 실행 로그 경로는 로컬 FastAPI 서비스가 제공하며 메인 Agent의 Tool 목록에는 등록하지 않습니다. 정확한 이름, 설명과 JSON 입력 스키마는 실행한 [Tool 목록](evidence/tool-catalog.json)을 참조하세요.

| Tool | 입력 | 성공 데이터 |
|---|---|---|
| `search_books` | `keyword` 필수, `language`, `as_of` 선택 | 후보 최대 10권, 요청일, 실제 조회 기준일, 기준이 다른 경우 안내 |
| `get_book_details` | 숫자 13자리 `isbn13` | 같은 ISBN에 해당하는 제목과 페이지 수 |
| `find_libraries` | `isbn13`, `region` 필수, `district` 선택 | 도서관 이름, 주소, 위치, 링크와 조회 결과 수 |

기준일을 생략하면 한국 기준 오늘입니다. Google Books 도서 검색은 과거 또는 미래 시점의 목록을 제공하는 기능이 없으므로 현재 목록을 조회하고 실제 기준일을 함께 반환합니다. 페이지 수가 없으면 `NO_PAGE_COUNT`를 사용합니다. 사용자가 직접 입력한 페이지 수에는 사용자 입력 출처를 붙입니다.

성공 형식은 `{ok:true,data:{…}}`, 실패 형식은 `{ok:false,error:{code,message}}`입니다. 대표 코드는 `BAD_ARGUMENT`, `INVALID_KEY`, `NO_DATA`, `NOT_FOUND`, `RATE_LIMITED`, `UPSTREAM_ERROR`입니다. Open Library 상세 조회는 프로젝트 키를 사용하지 않습니다.
