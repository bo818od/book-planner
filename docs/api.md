# API 명세

세부 요청·응답 스키마는 서버의 `/docs` 또는 실행 중 내보낸 [OpenAPI JSON](evidence/openapi.json)을 참조하세요.

| 메서드와 경로 | 기능 |
|---|---|
| POST /api/reading/turn | 세션 UUID와 메시지를 받아 답변, 계획, 후보, 실행 ID 및 해당 실행의 이벤트를 반환 |
| POST /api/reading/resume | ISBN과 저장한 조건으로 이어 읽기 세션 복원 |
| POST /api/reading/playlist/video | `title`, `artist`로 임베드 가능 영상을 조회하고 `video_id` 반환. 결과 없으면 404, 검색 설정 또는 외부 서비스 오류면 503 |
| POST /api/plans | 새 독서 계획 저장 및 `overlapping_plan_ids` 반환 |
| GET /api/plans | 저장한 계획 목록 |
| GET /api/plans/{plan_id} | 계획 상세와 생성 시각 |
| PUT /api/plans/{plan_id} | 계획 수정, 생성 시각 유지 및 겹침 재계산 |
| DELETE /api/plans/{plan_id} | 계획 삭제 |
| GET /api/logs | 저장된 로그의 세션 목록 |
| GET /api/logs/{session_id} | 세션 이벤트와 이상 징후 판정 |
| DELETE /api/logs/{session_id} | 해당 세션의 로그 삭제 |
| POST /api/logs/{session_id}/diagnosis | 경고 실행의 OpenAI 원인 분석 요청 |

계획 저장 시 날짜 범위가 겹치고 양쪽 계획에 시각이 있으면 시작·종료 시각도 비교합니다. 종료 시간과 다음 계획의 시작 시간이 같으면 겹치지 않습니다. 시간이 비어 있으면 날짜 범위만 비교합니다.
