# 교육입법 모니터링 (GitHub Pages 자동 동기화)

구글 시트(`입법예고_목록`)에 정리된 초등교육 관련 국회 입법예고 안건을 매일 밤 **21:13, 22:37 KST**에 GitHub Actions가 자동으로 읽어 `data.js`로 반영하는 정적 웹페이지 패키지입니다.  
`기타 교육위(참고)` 및 `무관` 안건은 동기화 단계(`scripts/sync_sheet.py`)와 화면(`index.html`) 양쪽에서 자동 제외됩니다.

## 설정 방법 (4단계)

1. **구글 시트 공유 확인 (완료됨)**
   - 대상 시트(`1znYCJL9MIixPOK0spZtOm9ZNHqeXTgAa2eJZGVU5XbY`)는 이미 `링크가 있는 모든 사용자 → 뷰어`로 설정되어 있습니다.
2. **GitHub Public 저장소에 파일 업로드**
   - 새 Public 저장소를 만들고, 압축을 푼 모든 파일과 폴더를 저장소 루트에 업로드합니다.
   - 숨김 폴더인 **`.github/workflows/sync.yml`** 도 빠지지 않도록 반드시 함께 올려 주세요.
3. **GitHub Pages 활성화**
   - 저장소 `Settings → Pages → Build and deployment`에서 `Source: GitHub Actions`로 저장합니다.
4. **Actions 쓰기 권한 설정 및 테스트 실행**
   - 동기화와 배포에 필요한 권한은 워크플로 파일에서 지정합니다.
   - `Actions` 탭에서 **`Sync Legislative Notices from Google Sheet`** → **`Run workflow`**를 눌러 첫 동기화가 정상 완료되는지 확인합니다. 이후에는 매일 **21:13, 22:37 KST**(`13 12 * * *`, `37 13 * * *` UTC)에 자동 실행됩니다.

## 포함 파일

- `index.html`: **교육입법 모니터링** 웹페이지 (`./data.js` 연동)
- `data.js`: 2026-12-24 기준 초기 입법예고 데이터 (관련 10건: 교육위 7건 · 기타 3건)
- `scripts/sync_sheet.py`: Python 3 표준 라이브러리만으로 시트 CSV(`&headers=1`)를 읽어 `data.js`를 생성하는 스크립트
- `.github/workflows/sync.yml`: 매일 21:13, 22:37 KST 자동 동기화 및 변경 시 커밋/푸시 워크플로
- `README.md`: 본 설정 안내 문서

## 동기화 안전장치

`scripts/sync_sheet.py`는 아래 경우 `data.js`를 덮어쓰지 않고 0이 아닌 종료 코드로 실패합니다.

- 필수 CSV 헤더 열(`의안번호` … `진행상태`)이 빠진 경우
- 새로 반영할 유효 법안이 0건인 경우(시트가 비었거나 모두 마감/제외)
- 이전 `data.js`에 법안이 5건 이상 있었는데 새 법안 수가 그 50% 미만으로 급감한 경우

의도한 초기화라면 `python3 scripts/sync_sheet.py --allow-drop` 또는 `ALLOW_DROP=1` 환경변수로 실행합니다.

`data.js`에는 시트의 최신 `최종확인일시`에서 가져온 `updatedDate`와 실제 동기화 시각인 `syncedAt`(KST, `YYYY-MM-DD HH:MM KST`)이 기록됩니다. `최종확인일시`가 비어 있으면 `updatedDate`는 빈 문자열이며 오늘 날짜로 채우지 않습니다.

자체 테스트: `python3 scripts/test_sync_sheet.py` (임시 폴더만 사용하며 실제 `data.js`는 건드리지 않음)
