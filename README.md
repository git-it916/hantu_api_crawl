# Post IPO Daily Monitoring System

IPO 이후 종목들의 일일 RSI 및 수익률을 자동으로 계산하고 모니터링하는 Python 프로그램입니다.

---

## 📁 프로젝트 구조

```
post_ipo/
├── post_ipo.py                    # 메인 실행 파일
├── post_ipo_daily/                # 핵심 패키지
│   ├── __init__.py                # 패키지 초기화
│   ├── config.py                  # 설정 관리
│   ├── data_loader.py             # 데이터 로더
│   ├── blp_interface.py           # Bloomberg API 인터페이스
│   ├── calculator.py              # 지표 계산기
│   ├── excel_updater.py           # Excel 업데이터
│   └── utils.py                   # 유틸리티
├── post_ipo_universe_list.xlsx    # [입력] 종목 리스트
├── output/                        # 출력 디렉토리
│   ├── rsi_result_1year_{날짜}.xlsx
│   └── post_ipo_monitoring_system.xlsx
└── logs/                          # 로그 디렉토리
```

---

## 📄 각 파일 역할 설명

### 메인 실행 파일

| 파일 | 역할 |
|------|------|
| `post_ipo.py` | **메인 엔트리포인트**. 전체 워크플로우를 오케스트레이션합니다. `python post_ipo.py`로 실행합니다. |

### 패키지 모듈 (`post_ipo_daily/`)

| 파일 | 역할 | 주요 클래스/함수 |
|------|------|-----------------|
| `config.py` | **설정 관리**. 파일 경로, Bloomberg/KRX 필드명, RSI 기간 등 모든 상수를 관리합니다. | `Config` 클래스 |
| `data_loader.py` | **데이터 로딩**. Universe Excel 파일을 읽고, 종목코드를 Bloomberg 티커로 변환합니다. | `DataLoader` 클래스 |
| `blp_interface.py` | **Bloomberg API 래퍼**. 벌크 요청, KS→KQ 폴백, 에러 핸들링을 처리합니다. | `BloombergInterface` 클래스 |
| `krx_crawler.py` | **KRX Open API 크롤러**. 투자자별 매매동향, 외국인 지분율, 공매도, 상장일 조회. | `KRXCrawler` 클래스 |
| `calculator.py` | **지표 계산**. RSI(14), 20일 수익률, 거래대금을 계산합니다. | `IndicatorCalculator` 클래스 |
| `excel_updater.py` | **Excel 저장**. 결과를 Excel로 저장하고, 기존 파일의 서식을 유지하며 업데이트합니다. | `ExcelUpdater` 클래스 |
| `utils.py` | **유틸리티**. 로깅 설정, 실행 시간 측정, 통계 관리 등 공통 기능을 제공합니다. | `setup_logging()`, `ExecutionTimer`, `ProcessingStats` |

---

## 📊 데이터 파일 상호작용

### 데이터 흐름도

```
┌─────────────────────────────────┐
│  post_ipo_universe_list.xlsx    │  ← 입력: 종목 리스트
│  (Code, Name, 상장일)            │
└──────────────┬──────────────────┘
               │
               ▼
┌─────────────────────────────────┬─────────────────────────────────┐
│      Bloomberg Terminal         │        KRX Open API             │
│  (PX_LAST, TURNOVER, RSI 등)    │  (투자자 수급, 상장일, 공매도)   │
└──────────────┬──────────────────┴──────────────┬──────────────────┘
               │                                  │
               └────────────────┬─────────────────┘
                                │
                                ▼
┌─────────────────────────────────┐
│         지표 계산               │
│  • RSI(14) - Wilder's Method    │
│  • 20일 수익률                   │
│  • 거래대금                      │
│  • 외국인/기관/개인 순매수       │
│  • 공매도 현황                   │
└──────────────┬──────────────────┘
               │
               ▼
┌─────────────────────────────────┬─────────────────────────────────┐
│  rsi_result_1year_{날짜}.xlsx   │  post_ipo_monitoring_system.xlsx │
│  (일별 백업 파일)                │  (마스터 대시보드)               │
└─────────────────────────────────┴─────────────────────────────────┘
```

### 1. 입력 파일: `post_ipo_universe_list.xlsx`

**역할**: 모니터링 대상 종목 리스트

| 컬럼 | 설명 | 예시 |
|------|------|------|
| `No` | 순번 | 1, 2, 3... |
| `Code` | 종목코드 (A + 6자리) | A425040 |
| `Name` | 종목명 | 티씨엠생명과학 |
| `상장일` | IPO 상장일 | 20230119 |

**코드에서 사용**:
```python
# data_loader.py
data_loader = DataLoader()
universe_df = data_loader.load_universe()  # Excel 읽기
tickers = data_loader.get_all_tickers()    # A425040 → "425040 KS Equity" 변환
```

### 2. 출력 파일: `rsi_result_1year_{날짜}.xlsx`

**역할**: 일별 RSI 결과 백업 (날짜별로 생성)

| 구조 | 설명 |
|------|------|
| 행 (Index) | 날짜 (2024-01-22 ~ 오늘) |
| 열 (Columns) | 종목코드 (A254490, A417860, ...) |
| 값 | RSI(14) 값 (0~100) |

**예시 데이터**:
```
            A254490   A417860   A450140
2024-01-22    40.00     59.31     20.00
2024-01-23    39.69     55.64     19.23
2024-01-24    40.60     56.11     21.51
```

**코드에서 생성**:
```python
# excel_updater.py
excel_updater.save_daily_result(rsi_df, prefix="rsi_result", period="1year")
# → output/rsi_result_1year_2025-01-15.xlsx 생성
```

### 3. 마스터 파일: `post_ipo_monitoring_system.xlsx`

**역할**: 통합 대시보드 (여러 시트로 구성)

| 시트명 | 내용 | 업데이트 방식 |
|--------|------|--------------|
| `RSI Result` | RSI(14) 데이터 | Append (날짜별 추가) |
| `Return 20D` | 20일 수익률 (%) | Append |
| `Amount` | 거래대금 | Append |
| `Foreign` | 외국인 순매수 | Append |
| `Display`, `Watch List` 등 | 수동 관리 시트 | **건드리지 않음** |

**코드에서 업데이트**:
```python
# excel_updater.py
excel_updater.update_master_file(indicators, preserve_formatting=True)
# → 기존 서식/수식 유지하면서 데이터만 Append
```

---

## 🚀 실행 방법

### 1. 사전 준비

```bash
# 필요 패키지 설치
pip install pandas openpyxl blpapi xbbg requests

# 입력 파일 배치
# post_ipo_universe_list.xlsx를 프로젝트 루트에 배치

# KRX Open API 키 설정 (환경변수)
# Windows
set KRX_API_KEY=your_api_key_here
# Linux/Mac
export KRX_API_KEY=your_api_key_here
```

### 2. 실행

```bash
# Bloomberg Terminal이 실행된 상태에서
python post_ipo.py
```

### 3. 실행 결과

```
============================================================
               Post IPO Daily Monitoring
============================================================
[Step 1: Universe 로드]
총 261개 종목 로드 완료

[Step 2: Bloomberg 데이터 수집]
1차 요청: KOSPI (KS) 티커
2차 요청: KOSDAQ (KQ) 티커 (실패한 종목)
가격 데이터 수집 완료: 259개 종목

[Step 3: 지표 계산]
  - rsi: 259개 종목, 405일
  - return_20d: 259개 종목, 405일
  - amount: 259개 종목, 405일

[Step 4: 결과 저장]
Daily Result: output/rsi_result_1year_20250115.xlsx
Master File: output/post_ipo_monitoring_system.xlsx

============================================================
                     처리 완료
============================================================
```

---

## ⚙️ 설정 변경

`post_ipo_daily/config.py`에서 파라미터 수정 가능:

```python
@dataclass
class Config:
    # 지표 파라미터
    RSI_PERIOD: int = 14          # RSI 기간 (기본 14일)
    RETURN_PERIOD: int = 20       # 수익률 기간 (기본 20일)
    LOOKBACK_DAYS: int = 365      # 데이터 조회 기간 (1년)

    # Bloomberg 설정
    BULK_REQUEST_SIZE: int = 50   # 벌크 요청 크기
    MAX_RETRY: int = 3            # 재시도 횟수

    # KRX Open API 설정
    KRX_API_KEY: str = ""         # API 키 (환경변수 KRX_API_KEY 사용 권장)
    KRX_REQUEST_DELAY: float = 0.2  # API 요청 간 대기시간
```

---

## 📡 KRX Open API 사용법

### 1. API 키 발급

1. https://openapi.krx.co.kr 접속
2. 회원가입 및 로그인
3. API 키 발급 신청

### 2. 사용 가능 데이터

| 데이터 | 설명 | 메서드 |
|--------|------|--------|
| 종목 기본정보 | 상장일, 시가총액, 상장주식수 | `get_stock_info()` |
| 투자자별 매매동향 | 외국인/기관/개인 순매수 | `get_investor_trading()` |
| 외국인 보유현황 | 외국인 지분율, 한도소진율 | `get_foreign_holding()` |
| 공매도 현황 | 공매도량, 공매도비중 | `get_short_selling()` |
| OHLCV 시세 | 시가/고가/저가/종가/거래량 | `get_ohlcv()` |

### 3. 사용 예시

```python
from post_ipo_daily import KRXCrawler

# API 키로 초기화
crawler = KRXCrawler(api_key="your_api_key")

# 또는 환경변수 사용
import os
os.environ["KRX_API_KEY"] = "your_api_key"
crawler = KRXCrawler()

# 종목 기본정보 (상장일 포함)
stocks = crawler.get_stock_info("ALL")

# 최근 1년 내 IPO 종목
recent_ipos = crawler.get_recent_ipos(365)

# 투자자별 매매동향
investor = crawler.get_investor_trading("005930", "20260101", "20260115")

# 외국인 보유현황
foreign = crawler.get_foreign_holding(market="KOSPI")

# 공매도 현황
short = crawler.get_short_selling(market="KOSPI")
```

---

## 📋 주요 기능

| 기능 | 설명 |
|------|------|
| **Bulk Request** | 50개씩 종목을 묶어 Bloomberg API 요청 (속도 최적화) |
| **KS/KQ 폴백** | KOSPI 티커 실패 시 자동으로 KOSDAQ으로 재시도 |
| **Wilder's RSI** | 정확한 RSI 계산 (Wilder's Smoothing Method) |
| **서식 보존** | 기존 Excel 파일의 조건부 서식, 수식, 차트 유지 |
| **증분 업데이트** | 이미 계산된 날짜는 스킵 가능 |
| **로깅** | 실행 기록을 `logs/` 폴더에 저장 |

---

## 🔧 문제 해결

| 문제 | 해결 방법 |
|------|----------|
| Bloomberg 연결 실패 | Bloomberg Terminal 실행 확인, 포트 8194 확인 |
| 종목 데이터 없음 | 상장폐지 여부 확인, 티커 형식 확인 |
| Excel 서식 깨짐 | `preserve_formatting=True` 옵션 확인 |

---

## 📝 라이센스

MIT License
