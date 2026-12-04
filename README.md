# 미국 시장 모닝 브리프

매 영업일 아침 미국 시장 데이터를 자동으로 모아서 대시보드를 갱신하고, Claude가 해설과 증권사 리포트 요약을 붙여 HTML 메일과 PDF 리포트로 보내는 프로젝트입니다.

- 대시보드: https://carasong00-spec.github.io/morning-brief/
- 학습용 자료이며 투자 권유가 아닙니다.

## 매일 일어나는 일

| 시각 (KST) | 누가 | 무엇을 |
|---|---|---|
| 06:30 | GitHub Actions | `scripts/collect.py` 실행. yfinance와 FRED에서 데이터를 받아 수익률을 계산하고, 차트를 그리고, `docs/`에 저장해 커밋 |
| 06:30 이후 | GitHub Pages | `docs/index.html` 대시보드가 새 데이터로 갱신 |
| 07:50 | Claude 예약 작업 | 저장소를 받아 숫자와 차트를 읽고, Gmail `리서치` 라벨의 증권사 리포트를 요약하고, 뉴스로 해설을 쓴 뒤 `scripts/build_report.py`로 메일과 PDF를 만들어 발송 |

## 폴더 구조

```
.github/workflows/collect.yml   데이터 수집 일정 (평일 06:30 KST)
scripts/collect.py              데이터 수집, 지표 계산, 차트 생성
scripts/build_report.py         HTML 메일 본문과 PDF 리포트 생성
report/commentary_sample.json   Claude가 매일 쓰는 해설 파일의 형식 예시
docs/index.html                 누적 대시보드 (GitHub Pages)
docs/data/                      latest.json, prices.csv, archive/ (자동 생성)
docs/charts/                    메일·PDF용 차트 (자동 생성)
```

증권사 리포트 원문과 요약은 이 저장소에 올리지 않습니다. 메일과 PDF에만 들어갑니다.

## 처음 한 번 해야 하는 설정

1. **FRED API 키**: fred.stlouisfed.org에서 무료로 발급받은 뒤, Settings → Secrets and variables → Actions → New repository secret에 `FRED_API_KEY`라는 이름으로 넣습니다. 키가 없어도 수집은 돌아가고, 공식 금리와 하이일드 스프레드만 빠집니다.
2. **Actions 쓰기 권한**: Settings → Actions → General → Workflow permissions에서 **Read and write permissions**를 선택합니다.
3. **GitHub Pages**: Settings → Pages에서 Source는 **Deploy from a branch**, Branch는 **main**, 폴더는 **/docs**로 지정합니다.
4. **첫 실행**: Actions 탭 → "미국 시장 데이터 수집" → **Run workflow**를 누릅니다.

## 로컬 테스트

```bash
pip install -r requirements.txt weasyprint
python scripts/collect.py --sample        # 네트워크 없이 가짜 데이터로 실행
python scripts/build_report.py --commentary report/commentary_sample.json
```
