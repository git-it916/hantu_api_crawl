"""
Post IPO Daily Monitoring - KRX Data Crawler
=============================================
한국 주식 시장 데이터 수집

데이터 소스:
- FinanceDataReader: 종목 리스트, 상장일, OHLCV
- 네이버 금융: 외국인/기관 매매동향, 외국인 지분율
"""

import logging
import requests
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, Optional
from io import BytesIO

logger = logging.getLogger(__name__)


class KRXCrawler:
    """
    한국 주식 데이터 크롤러

    사용 가능 데이터:
    - 종목 리스트 (상장일, 시가총액 포함)
    - OHLCV 시세 데이터
    - 외국인/기관 매매동향 (네이버 금융)
    - 외국인 보유현황
    """

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
    }

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)
        self._stock_list_cache = None
        self._cache_date = None

    # =========================================================================
    # 1. 종목 리스트 (FinanceDataReader)
    # =========================================================================
    def get_stock_list(self, market: str = "ALL") -> pd.DataFrame:
        """
        전체 종목 리스트 조회 (상장일, 시가총액 포함)

        Args:
            market: "ALL", "KOSPI", "KOSDAQ"

        Returns:
            DataFrame with 종목코드, 종목명, 시장구분, 시가총액 등
        """
        import FinanceDataReader as fdr

        try:
            # 캐시 확인 (당일 데이터 재사용)
            today = datetime.now().date()
            if self._stock_list_cache is not None and self._cache_date == today:
                df = self._stock_list_cache.copy()
            else:
                df = fdr.StockListing("KRX")
                self._stock_list_cache = df.copy()
                self._cache_date = today

            # 컬럼명 정리
            column_map = {
                "Code": "종목코드",
                "Name": "종목명",
                "Market": "시장구분",
                "Marcap": "시가총액",
                "Stocks": "상장주식수",
                "Close": "종가",
                "Volume": "거래량",
                "Amount": "거래대금",
            }
            df = df.rename(columns={k: v for k, v in column_map.items() if k in df.columns})

            # 시장 필터링
            if market == "KOSPI":
                df = df[df["시장구분"] == "KOSPI"]
            elif market == "KOSDAQ":
                df = df[df["시장구분"] == "KOSDAQ"]

            logger.info(f"종목 리스트 조회: {len(df)}개 ({market})")
            return df

        except Exception as e:
            logger.error(f"종목 리스트 조회 실패: {e}")
            return pd.DataFrame()

    def get_stock_info(self, stock_code: str) -> Dict:
        """
        개별 종목 정보 조회

        Args:
            stock_code: 종목코드 (예: "005930")

        Returns:
            종목 정보 딕셔너리
        """
        df = self.get_stock_list("ALL")

        if df.empty:
            return {}

        stock = df[df["종목코드"] == stock_code]

        if stock.empty:
            return {}

        return stock.iloc[0].to_dict()

    # =========================================================================
    # 2. 상장일 조회 (OHLCV 첫 데이터 기준)
    # =========================================================================
    def get_listing_date(self, stock_code: str) -> Optional[datetime]:
        """
        종목의 상장일 조회 (OHLCV 데이터 첫 날짜 기준)

        Args:
            stock_code: 종목코드 (예: "005930")

        Returns:
            상장일 datetime 또는 None
        """
        import FinanceDataReader as fdr

        try:
            # 30년 전부터 조회
            start_date = (datetime.now() - timedelta(days=365 * 30)).strftime("%Y-%m-%d")
            end_date = datetime.now().strftime("%Y-%m-%d")

            df = fdr.DataReader(stock_code, start_date, end_date)

            if not df.empty:
                first_date = df.index[0]
                if isinstance(first_date, pd.Timestamp):
                    return first_date.to_pydatetime()
                return first_date

            return None

        except Exception as e:
            logger.error(f"상장일 조회 실패 ({stock_code}): {e}")
            return None

    def get_recent_ipos(self, days: int = 365) -> pd.DataFrame:
        """
        최근 N일 이내 상장 종목 조회

        Note: FinanceDataReader는 상장일 컬럼을 제공하지 않아
              OHLCV 데이터 첫 날짜로 추정 필요
        """
        import FinanceDataReader as fdr

        try:
            df = self.get_stock_list("ALL")

            if df.empty:
                return pd.DataFrame()

            # 각 종목의 OHLCV 첫 날짜 확인 (시간이 오래 걸림)
            cutoff_date = datetime.now() - timedelta(days=days)
            start_date = cutoff_date.strftime("%Y-%m-%d")
            end_date = datetime.now().strftime("%Y-%m-%d")

            recent_ipos = []

            for _, row in df.iterrows():
                code = row["종목코드"]
                try:
                    ohlcv = fdr.DataReader(code, start_date, end_date)
                    if not ohlcv.empty:
                        first_date = ohlcv.index[0]
                        # 시작일 근처에서 첫 데이터가 있으면 신규 상장으로 간주
                        if first_date >= pd.Timestamp(cutoff_date):
                            recent_ipos.append({
                                **row.to_dict(),
                                "상장일": first_date,
                            })
                except Exception:
                    continue

            result = pd.DataFrame(recent_ipos)
            if not result.empty:
                result = result.sort_values("상장일", ascending=False)

            logger.info(f"최근 {days}일 내 상장 종목: {len(result)}개")
            return result

        except Exception as e:
            logger.error(f"최근 IPO 조회 실패: {e}")
            return pd.DataFrame()

    # =========================================================================
    # 3. OHLCV 데이터 (FinanceDataReader)
    # =========================================================================
    def get_ohlcv(
        self,
        stock_code: str,
        start_date: str,
        end_date: str,
    ) -> pd.DataFrame:
        """
        개별 종목의 OHLCV 데이터 조회

        Args:
            stock_code: 종목코드
            start_date: 시작일 (YYYY-MM-DD 또는 YYYYMMDD)
            end_date: 종료일

        Returns:
            DataFrame with OHLCV
        """
        import FinanceDataReader as fdr

        try:
            # 날짜 형식 변환
            if len(start_date) == 8:
                start_date = f"{start_date[:4]}-{start_date[4:6]}-{start_date[6:]}"
            if len(end_date) == 8:
                end_date = f"{end_date[:4]}-{end_date[4:6]}-{end_date[6:]}"

            df = fdr.DataReader(stock_code, start_date, end_date)

            if df.empty:
                return pd.DataFrame()

            # 인덱스를 컬럼으로
            df = df.reset_index()
            df = df.rename(columns={
                "Date": "일자",
                "Open": "시가",
                "High": "고가",
                "Low": "저가",
                "Close": "종가",
                "Volume": "거래량",
            })

            return df

        except Exception as e:
            logger.error(f"OHLCV 조회 실패 ({stock_code}): {e}")
            return pd.DataFrame()

    # =========================================================================
    # 4. 외국인/기관 매매동향 (네이버 금융)
    # =========================================================================
    def get_investor_trading(
        self,
        stock_code: str,
        pages: int = 5,
    ) -> pd.DataFrame:
        """
        네이버 금융에서 외국인/기관 매매동향 조회

        Args:
            stock_code: 종목코드 (예: "005930")
            pages: 조회할 페이지 수 (기본 5페이지, 약 50일 데이터)

        Returns:
            DataFrame with 일자별 외국인/기관 순매수
        """
        if stock_code.startswith("A"):
            stock_code = stock_code[1:]

        all_data = []

        try:
            for page in range(1, pages + 1):
                url = "https://finance.naver.com/item/frgn.nhn"
                params = {"code": stock_code, "page": page}

                resp = self.session.get(url, params=params, timeout=10)
                resp.raise_for_status()

                # HTML 테이블 파싱
                tables = pd.read_html(BytesIO(resp.content), encoding="euc-kr")

                # 테이블 3이 매매동향 데이터
                if len(tables) > 3:
                    df = tables[3]

                    # 컬럼 정리 (멀티인덱스 처리)
                    if isinstance(df.columns, pd.MultiIndex):
                        df.columns = [
                            "_".join(str(c) for c in col).strip()
                            for col in df.columns.values
                        ]

                    # NaN 행 제거
                    df = df.dropna(how="all")

                    if not df.empty:
                        all_data.append(df)

            if all_data:
                result = pd.concat(all_data, ignore_index=True)

                # 컬럼명 정리
                result = result.rename(
                    columns={
                        "날짜_날짜": "일자",
                        "종가_종가": "종가",
                        "전일비_전일비": "전일비",
                        "기관_순매매량": "기관_순매수",
                        "외국인_순매매량": "외국인_순매수",
                        "외국인_보유주수": "외국인_보유주수",
                        "외국인_보유율": "외국인지분율",
                    }
                )

                # 일자 변환
                if "일자" in result.columns:
                    result["일자"] = pd.to_datetime(result["일자"], errors="coerce")
                    result = result.dropna(subset=["일자"])
                    result = result.sort_values("일자", ascending=True)

                # 숫자 컬럼 변환
                numeric_cols = ["종가", "기관_순매수", "외국인_순매수", "외국인_보유주수"]
                for col in numeric_cols:
                    if col in result.columns:
                        result[col] = (
                            result[col]
                            .astype(str)
                            .str.replace(",", "")
                            .str.replace("+", "")
                        )
                        result[col] = pd.to_numeric(result[col], errors="coerce")

                logger.info(f"투자자별 매매동향 조회: {len(result)}일 ({stock_code})")
                return result

            return pd.DataFrame()

        except Exception as e:
            logger.error(f"투자자별 매매동향 조회 실패 ({stock_code}): {e}")
            return pd.DataFrame()

    # =========================================================================
    # 5. 외국인 보유현황 (네이버 금융)
    # =========================================================================
    def get_foreign_holding(self, stock_code: str) -> Dict:
        """
        네이버 금융에서 외국인 보유현황 조회

        Args:
            stock_code: 종목코드

        Returns:
            딕셔너리: 외국인 지분율, 보유주수 등
        """
        if stock_code.startswith("A"):
            stock_code = stock_code[1:]

        try:
            url = "https://finance.naver.com/item/frgn.nhn"
            params = {"code": stock_code, "page": 1}

            resp = self.session.get(url, params=params, timeout=10)
            resp.raise_for_status()

            tables = pd.read_html(BytesIO(resp.content), encoding="euc-kr")

            # 테이블 6이 외국인 보유 현황
            if len(tables) > 6:
                df = tables[6]

                result = {}
                for _, row in df.iterrows():
                    key = str(row[0]).strip()
                    value = str(row[1]).strip()

                    if "외국인한도주식수" in key:
                        result["외국인한도주식수"] = int(value.replace(",", ""))
                    elif "외국인보유주식수" in key:
                        result["외국인보유주식수"] = int(value.replace(",", ""))
                    elif "외국인소진률" in key or "소진율" in key:
                        result["외국인지분율"] = float(value.replace("%", ""))

                return result

            return {}

        except Exception as e:
            logger.error(f"외국인 보유현황 조회 실패 ({stock_code}): {e}")
            return {}

    # =========================================================================
    # 유틸리티
    # =========================================================================
    def convert_to_krx_code(self, bloomberg_ticker: str) -> str:
        """
        Bloomberg 티커를 KRX 종목코드로 변환

        Args:
            bloomberg_ticker: "005930 KS Equity" or "005930 KS"

        Returns:
            "005930"
        """
        return bloomberg_ticker.split()[0]


# ====================================================================
# 테스트
# ====================================================================
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    crawler = KRXCrawler()

    print("\n" + "=" * 60)
    print("1. 전체 종목 리스트")
    print("=" * 60)
    stocks = crawler.get_stock_list("ALL")
    if not stocks.empty:
        print(f"총 {len(stocks)}개 종목")
        print(stocks[["종목코드", "종목명", "시장구분", "시가총액"]].head(10))

    print("\n" + "=" * 60)
    print("2. 삼성전자 OHLCV")
    print("=" * 60)
    end_date = datetime.now().strftime("%Y%m%d")
    start_date = (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")
    ohlcv = crawler.get_ohlcv("005930", start_date, end_date)
    if not ohlcv.empty:
        print(ohlcv.tail(10))

    print("\n" + "=" * 60)
    print("3. 삼성전자 투자자별 매매동향 (네이버 금융)")
    print("=" * 60)
    investor = crawler.get_investor_trading("005930", pages=2)
    if not investor.empty:
        cols = [c for c in ["일자", "종가", "기관_순매수", "외국인_순매수"] if c in investor.columns]
        print(investor[cols].head(10))

    print("\n" + "=" * 60)
    print("4. 삼성전자 외국인 보유현황")
    print("=" * 60)
    holding = crawler.get_foreign_holding("005930")
    print(holding)

    print("\n" + "=" * 60)
    print("5. 삼성전자 상장일")
    print("=" * 60)
    listing = crawler.get_listing_date("005930")
    print(f"삼성전자 상장일 (데이터 첫 날짜): {listing}")
