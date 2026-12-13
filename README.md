# DisclosureCheck | 정기예금 상품설명서 점검 자동화

[한국어·영어 프로젝트 안내서](docs/guide.html) · 로컬에서 `open docs/guide.html`로 열면 실행 사례와 처리 순서를 두 언어로 볼 수 있습니다.

[경남은행 다시 ON 정기예금 공식 상품 페이지](https://m.knbank.co.kr/ib20/mnu/MBWSFM020101000?fnc_prd_no=0000211861&ib20_cur_mnu=MBWSFM020000000&ib20_cur_wgt=MBWSFM020LSTV01M&ib20_wc=MBWSFM020LSTV01M%3AMBWSFM021DETV01M)의 ‘약관 및 상품설명서’에 게시된 **2026.08.06 상품설명서**를 대상으로 한다. 심의번호 2026-A-1553, 총 4쪽이다.

공식 홈페이지와 설명서의 거래 조건을 대조하고 설명서의 필수 안내 후보를 검색한다. 담당자는 값이 다르거나 근거가 부족한 항목부터 원문을 확인한다. 단일 상품의 HTML 구조와 설명서 버전에 맞춘 macOS 실습 프로젝트다.

## 2026-12-13 실행 결과

[실행 로그](evidence/run.txt) · [비교 근거 CSV](evidence/conditions.csv) · [안내 검색 CSV](evidence/disclosures.csv)

| 항목 | 홈페이지 | 설명서 1쪽 | 검토 결과 |
|---|---:|---:|---|
| 가입기간 | 12개월 | 12개월 | 일치 |
| 최소 가입금액 | 100만원 | 100만원 | 일치 |
| 최대 가입금액 | 50억원 | 50억원 | 일치 |
| 상단 기본금리 | 2.00% | 2.3% | 표시값 차이 |
| 금리표 약정금리 | 2.30% | 기본 2.3% | 수치 동일, 명칭 확인 |
| 최고금리 | 3.45% | 3.60% | 표시값 차이 |
| 거래감사 우대금리 | 1.45% | 1.30% | 표시값 차이 |

홈페이지 금리표 조회일은 2026-12-13이고 설명서 작성일은 2026-08-06이다. 상단과 금리표는 구분해서 읽는다. 12개월 세전 기준으로 대조하되 설명서는 신규일 고시 기본이율을 적용한다고 명시한다. 우대는 중도해지 시 제외된다. 홈페이지 요약의 적용일과 개별 계약 조건은 확인되지 않아 **금리 4행 모두 담당자 검토**로 남긴다. 수치 차이만으로 오류나 현재 적용금리를 판단할 수 없다.

설명서 안내 10개 중 8개는 본문과 OCR에서 같은 쪽에 검색됐다. 우대이율 조건(1쪽)과 중도해지 산식(2쪽)은 본문에서만 검색됐다. 따라서 미리보기의 검토 대상은 총 6행이다. Apple Intelligence 비활성으로 8개 초안은 미생성, 나머지 2개는 근거 재검토로 생성 생략됐다.

## 로컬 웹 서비스

프로젝트 루트에서 Python 3와 아래 실행 환경을 준비하고 `python3 service/server.py`를 실행한다. [로컬 점검 서비스](http://127.0.0.1:8765/)에서 **점검 실행**을 누르면 서버가 임시 폴더에서 공식 자료 수집부터 XAML 실행과 결과 화면 생성까지 수행한다. 실행 로그와 최근 완료 시각을 확인하고 거래 조건·안내 점검·재검토 CSV와 통합 Markdown 보고서를 내려받을 수 있다.

동시 실행은 한 건으로 제한한다. 재실행 중이거나 실패하면 직전 성공 결과가 유지된다. 다운로드 파일과 실행 로그는 서버 메모리에만 남고 종료하면 사라진다. 터미널에서 실행했다면 Ctrl+C로 종료한다. launchctl로 등록한 시연 서버는 `launchctl remove local.disclosurecheck.runner`로 종료한다.

### 웹 실행 이력

**실행 이력**과 `GET /api/history`는 최근 20회를 최신순으로 보여 준다. 웹 작업이 끝날 때마다 시작 시각(시간대 포함), 소요 시간(ms), 성공 여부, 거래 조건·필수 안내·재검토 건수와 실패 요약을 `.local/history/runs.sqlite3`에 누적한다. XAML 완료 전 실패하면 건수는 미집계(`null`)로 남는다. 명령줄 실행은 이력에 포함되지 않는다.

작업별 임시 폴더와 별도로 소유자 전용 폴더(0700)를 만들고 SQLite 트랜잭션으로 기록한다. 원문·모델 응답·전체 로그는 이력에 저장하지 않는다. 이력 저장 실패 시 화면에 경고하고 점검 결과는 유지한다. 종료 후 다시 실행해도 이력은 남으며 과거 파일 다운로드는 제공하지 않는다.

## 명령줄 실행과 시연

macOS 26, Swift 개발 도구, .NET 8 SDK가 필요하다. 프로젝트 루트에서 한 번에 한 작업만 실행한다.

```sh
export PATH="$HOME/.dotnet:$PATH"
dotnet run --project tests/Verify.csproj -- --run
swift preview/build.swift
open preview.html
```

[실행기](tests/Program.cs)가 UiPath.Workflow 6.0.3 공개 런타임으로 [Main.xaml](Main.xaml)을 로드하고 실행한다. UiPath Studio에서 project.json을 열어 직접 실행하는 경로는 검증하지 않았다.

[Main.xaml](Main.xaml)은 설정 확인, 호출 순서와 예외 분류를 담당한다. [InvokeModule](tests/InvokeModule.cs)은 작업 폴더의 `workflows/<Module>.xaml`을 로드하고 호출 위치별로 컴파일 결과를 재사용한다. 실행마다 Main이 새 근거 표와 검토 표를 생성한다. 개별 호출 시 아래 인수명으로 `WorkflowInvoker.Invoke`에 객체를 전달하고 같은 작업 폴더에서 선행 단계 파일을 준비한다.

| 모듈 | 인수 | 주요 입출력 |
|---|---|---|
| [Collect](workflows/Collect.xaml) | Settings | 검증한 주소에서 HTML·PDF 수집 |
| [Ocr](workflows/Ocr.xaml) | Settings | PDF → pages.json, first-page.txt |
| [Search](workflows/Search.xaml) | Evidence | pages.json·체크리스트 → 근거 표 채우기, ocr.csv, evidence.json |
| [Compare](workflows/Compare.xaml) | 없음 | HTML·first-page.txt → comparison.csv, comparison.json |
| [Review](workflows/Review.xaml) | Evidence, Reviews | ocr.csv·근거 표·실습 기준 → 검토 표와 생성 요청, report.csv |
| [Generate](workflows/Generate.xaml) | Settings, Reviews | 검토 표 → 모델 응답 또는 미생성 사유 반영 |
| [Report](workflows/Report.xaml) | Settings, Reviews | 검토 표·comparison.json → review.md, recheck.csv |

### 실행 설정

[workflow.json](data/workflow.json)의 모든 키가 필요하다. 누락·중복·미등록 키와 범위 밖 값은 실행 전에 거부한다. 시간은 초 단위 정수다. [sources.txt](data/sources.txt)는 첫 줄 상품 페이지, 둘째 줄 첨부 파일 순서이며 Main이 `https://m.knbank.co.kr/ib20/` 아래 각각 `mnu/`, `fil/` 경로인지 검사한다. PDF가 바뀌면 문서와 첨부 링크를 검토한 뒤 승인 해시를 갱신한다.

| 설정 | 기본값 | 허용 범위 |
|---|---:|---|
| maxAttempts | 3 | 최초 포함 1~5회 |
| retryDelaySeconds | 1 | 1~30, 실패한 시도 번호를 곱해 대기 |
| downloadSeconds | 60 | 요청별 1~300 |
| ocrSeconds | 180 | 1~600 |
| modelInputSeconds | 30 | 1~120 |
| modelResponseSeconds | 120 | 1~600 |
| pdfSha256 | 승인 PDF 해시 | 16진수 64자리 |

### 처리 순서

1. XAML이 [공식 URL 두 곳](data/sources.txt)의 HTTPS 주소와 호스트를 확인하고 상품 페이지를 받는다. 상품명과 같은 링크 안의 첨부번호·문서명이 일치하면 PDF를 받아 SHA-256을 대조한다. [입출력 보조 코드](tests/SourceFiles.cs)는 HTTPS 전용 curl 전송(기본 요청당 60초), 해시 계산, 임시 파일 관리와 교체를 담당한다. 실패 시 개정 여부를 확인한다. 완료 로그가 없으면 이전 결과가 남아 있을 수 있다.
2. [OCR.swift](OCR.swift)가 페이지별 PDFKit 본문과 신뢰도 0.6 이상인 Vision 한국어 OCR 결과를 `data/pages.json`에 저장한다. [Search.xaml](workflows/Search.xaml)이 [체크리스트](data/checklist.csv)를 검증하고 두 채널을 독립적으로 검색한다. 한 쪽 안에서 검색어를 모두 포함하는 최대 24줄 구간 중 공백을 제외한 문자 수가 가장 적은 구간을 고른다. 동률이면 먼저 나온 구간을 택한다. 추가 조건 `%`는 첫 검색어 뒤에 숫자와 붙은 경우만 인정한다. [보조 코드](tests/EvidenceTable.cs)는 연속 줄 구간 생성과 텍스트 정규화, `ocr.csv`와 `evidence.json` 입출력을 담당한다. 표 읽기 순서나 인식 오류로 검색이 실패할 수 있다.
3. [Compare.xaml](workflows/Compare.xaml)의 거래 조건 비교 시퀀스가 HTML 상품 영역과 OCR.swift가 저장한 PDFKit 1쪽 원문(`data/first-page.txt`)에서 값을 추출해 금액을 원으로 환산하고 금리를 십진수로 비교한다. 기간과 금액이 다르면 불일치, 값이 없거나 금리 적용기간이 다르면 미확인이다. 금리 표시값은 별도 분류한다. [실행기 보조 코드](tests/ComparisonTable.cs)는 숫자 파싱과 행 보관, CSV·JSON 저장을 담당한다. HTML이나 표 구조가 바뀌면 XAML 추출식을 재검토한다.
4. XAML이 항목별 쪽 번호를 대조해 report.csv에 상태를 쓴다. 0은 검색 실패다. [독립 실습 기준](data/criteria.md)에서 항목명이 일치하는 행이 하나이고 질문과 출처가 모두 있는지 확인한다. 본문을 우선 발췌하고 본문이 없으면 OCR을 사용한다.
5. XAML은 유효한 기준과 발췌문이 있고 두 채널이 같은 쪽을 찾은 항목만 [RAG.swift](RAG.swift)에 JSON으로 일괄 전달한다. Swift는 기기 내 Foundation Models의 응답과 상태를 반환한다. 대상이 없으면 Swift 추론을 건너뛴다. 외부 모델 호출은 없으며 초안은 판정에 사용하지 않는다.
6. [Report.xaml](workflows/Report.xaml)이 출처와 날짜, 조건 비교표, 검토 건수, 항목별 기준·페이지·발췌·초안을 Markdown으로 구성한다. 재검토 CSV에는 거래 조건 중 불일치·미확인과 금리 전체(표시값 동일 포함), 필수 안내 중 기준이나 교차 확인 근거가 부족한 항목을 담는다. 모델 사용 불가만으로 재검토를 추가하지 않는다. [보조 코드](tests/ReportFiles.cs)는 JSON 읽기와 CSV 인용 처리, 파일별 원자적 교체를 맡는다.
7. 미리보기에서 **검토 필요**를 선택해 홈페이지 발췌와 PDF 원문을 대조한다. 노란 띠는 검색어 위치다. 필수 안내 행을 선택하면 실습 질문과 본문·OCR 근거가 보인다. 같은 쪽 검출은 모든 세부 조건 충족이나 법적 적합성을 보장하지 않는다.

실행 결과는 comparison.csv(거래 조건), report.csv(안내 검색), recheck.csv(재검토 목록), review.md(통합 보고서)에 저장된다. 원본, 중간 JSON, PDF 이미지를 포함한 preview.html은 로컬에 남는다. 결과가 바뀌면 미리보기를 다시 생성한다. Git에는 시연용 로그와 CSV만 별도로 보존한다.

### 예외와 재시도

- XAML은 수집 시도 번호를 기록한다. DNS·연결·전송 오류(curl 6, 7, 18, 28, 52, 55, 56)와 HTTP 408, 429, 500, 502, 503, 504(XAML 분류 코드 175)에 한해 기본 설정에서 1초, 2초 대기 후 최대 두 번 더 수집한다.
- 상품·첨부 링크 변경, PDF SHA-256 불일치는 업무 예외로 즉시 중단한다. 두 검사를 통과해야 원본을 교체한다. PDF 교체에 실패하면 먼저 교체한 HTML을 복원한다. 두 파일 교체 사이에 프로세스가 강제 종료되면 자동 복원되지 않는다. OCR 후 상품 원문 확인 실패도 업무 예외로 중단한다.
- 재시도 소진, 그 밖의 수집 오류, OCR 실행 실패 등은 시스템 예외로 중단한다. 두 예외 모두 사유를 기록하고 실행기에 실패를 전달한다.
- XAML은 기준이나 근거가 불충분하면 생성을 생략하고 담당자 확인 항목으로 분류한다. 모델 비활성·사용 불가, 빈 응답, 추론 오류에는 미생성 사유를 남긴다. 추론 프로세스 실패나 응답 형식 오류에도 기존 점검 상태와 근거를 유지하고 보고서를 작성한다.
- 거래 조건 불일치·미확인, 금리 비교 전체, 본문과 OCR의 근거 미확인·쪽 차이는 로그에 `업무 검토`로 표시한다. 기존 판정값을 보고서에 남기고 다음 항목을 계속 처리한다.

## 회귀 검사

먼저 위 실행으로 원본을 받는다. 아래 검사는 임시 폴더 사본에서만 수집을 건너뛰고 동일한 XAML을 실행한다. 2026-12-13 홈페이지 표시값과 [OCR 기대 결과](tests/expected.csv)를 사용하므로 공시 변경 시 먼저 원문을 검토한다.

```sh
dotnet run --project tests/Verify.csproj
```

- 원본 2회 실행으로 7개 비교값과 10개 안내 상태, 근거와 기준 검색을 확인한다. 두 채널 발췌문은 이전 Swift 검색으로 저장한 [기준 근거](tests/expected-evidence.json)와 대조한다. 조회일을 맞춘 [기존 CSV](tests/expected-conditions.csv)와 파일 형식을 대조하고 JSON의 9개 필드도 확인한다.
- 재검토 CSV의 열·인코딩과 보고서 집계를 대조한다. 원본은 금리 4건과 필수 안내 2건, 기간·금액 변경 시 총 8건, 3쪽 누락 시 총 8건이다. 합성 기준 누락과 OCR 단독 근거도 확인한다.
- 가입기간과 최대금액을 변경해 불일치와 금리 비교 보류를 검사한다. 최소금액은 원 단위 표기로 바꿔 동등성을 확인한다.
- 만원 환산과 정수 범위 초과, 상단 금리 적용기간 불일치와 표 조회일 누락이 각 판정에 미치는 영향을 확인한다.
- 홈페이지 최고금리를 지우고 설명서 3쪽을 제거한다. 기본금리는 유지되고 최고금리, 예금자보호, 민원 연락처가 미확인으로 바뀌는지 검사한다.
- 합성 페이지로 앞 행 금리 제외, 최단 구간과 동률 처리, 24줄과 25줄 경계, 페이지 분리, 5가지 검토 상태와 잘못된 체크리스트 6종을 검사한다.
- [RAG 분기 검사](tests/RagDecisions.cs)는 합성 기준과 Swift 대역으로 중복·누락·잘못된 열, 발췌 우선순위, 실제 요청 목록, 성공·빈 응답·모델 상태·응답 누락, 프로세스 실패와 잘못된 JSON, 대상이 없을 때 호출 생략을 확인한다.

Apple Intelligence를 켜고 로컬 모델이 준비되면 다음 명령으로 8건의 생성 성공까지 요구할 수 있다. 생성된 문장은 원문과 직접 대조한다.

```sh
dotnet run --project tests/Verify.csproj -- --require-generation
```

빌드 후 `python3 tests/exceptions.py`를 실행하면 임시 폴더에서 웹 서비스와 같은 `--run` 경로를 검사한다. curl을 모의해 HTTP 주소 차단, 시간 초과, HTTP 404, 상품명·첨부번호 변경, 링크와 문서명 분리, PDF 전송 중단·손상, 게시 실패 시 복원, OCR 실패, HTTP 503 복구 후 가입기간 불일치를 검증한다.

위 Python 검사는 설정 변경에 따른 시도 횟수·대기·전송 시간, 잘못된 설정과 주소 순서, 승인 해시 변경 및 OCR 시간 초과도 확인한다. 서비스 작업 함수와 GET 핸들러를 포트 없이 호출해 임시 폴더 복사, 다운로드, 성공 후 해시 실패 시 직전 결과 보존, 이력 재조회와 저장 실패 경고를 검사한다. 테스트 이력은 격리된 폴더에 쓴다. .NET 회귀 검사는 Search 모듈을 독립 호출해 근거 표 전달과 CSV 생성도 확인한다.
