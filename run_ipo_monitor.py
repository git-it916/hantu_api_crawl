#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Post IPO Daily Monitoring - RSI & 수급 모니터링
==============================================
1년 이내 IPO 종목들의 RSI 및 투자자별 수급 데이터 수집

실행 방법:
    python run_ipo_monitor.py

데이터 소스:
    - Bloomberg: 가격, RSI, 거래대금
    - 네이버 금융: 외국인/기관 순매수

출력 파일:
    - output/ipo_monitoring_{YYYYMMDD}.xlsx
"""
import sys
import os
import logging
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path

# 프로젝트 경로 추가
sys.path.insert(0, str(Path(__file__).parent))

from post_ipo_daily import Config, KRXCrawler
from post_ipo_daily.utils import setup_logging

logger = logging.getLogger(__name__)


def load_recent_ipos(file_path: str, days: int = 365) -> pd.DataFrame:
    """
    최초상장일.xlsx에서 1년 이내 IPO 종목 로드

    Args:
        file_path: 최초상장일.xlsx 경로
        days: 상장 후 경과일 기준

    Returns:
        필터링된 종목 DataFrame
    """
    import re

    # 파일 읽기
    df = pd.read_excel(file_path, skiprows=5, usecols='F:J')
    df = df.dropna(subset=['code'])

    # initial_ipo를 datetime으로 변환
    df['initial_ipo_dt'] = pd.to_datetime(
        df['initial_ipo'].astype(int).astype(str),
        format='%Y%m%d',
        errors='coerce'
    )

    # 기준일 계산
    cutoff_date = datetime.now() - timedelta(days=days)

    # 필터링
    recent = df[df['initial_ipo_dt'] >= cutoff_date].copy()

    # 일반 주식만 (A + 6자리 숫자)
    def is_regular_stock(code):
        if not isinstance(code, str):
            return False
        return bool(re.match(r'^A\d{6}$', code))

    regular_stocks = recent[recent['code'].apply(is_regular_stock)].copy()
    regular_stocks['days_since_ipo'] = (datetime.now() - regular_stocks['initial_ipo_dt']).dt.days
    regular_stocks = regular_stocks.sort_values('initial_ipo_dt', ascending=False)

    # 블룸버그 티커 추가
    regular_stocks['ticker_ks'] = regular_stocks['code'].str[1:] + ' KS Equity'
    regular_stocks['ticker_kq'] = regular_stocks['code'].str[1:] + ' KQ Equity'
    regular_stocks['krx_code'] = regular_stocks['code'].str[1:]  # A 제거

    return regular_stocks


def fetch_bloomberg_data(tickers: list, start_date: str, end_date: str) -> dict:
    """
    Bloomberg에서 가격 데이터 및 RSI 수집

    Args:
        tickers: Bloomberg 티커 리스트
        start_date: 시작일 (YYYY-MM-DD)
        end_date: 종료일 (YYYY-MM-DD)

    Returns:
        {ticker: DataFrame} 딕셔너리
    """
    from xbbg import blp

    results = {}
    fields = ['PX_LAST', 'PX_VOLUME', 'TURNOVER']

    print(f"\nBloomberg 데이터 수집 중... ({len(tickers)}개 종목)")

    # 벌크 요청
    try:
        df = blp.bdh(
            tickers=tickers,
            flds=fields,
            start_date=start_date,
            end_date=end_date,
        )

        if df.empty:
            print("Bloomberg 데이터 없음")
            return results

        # 종목별로 분리
        for ticker in tickers:
            if ticker in df.columns.get_level_values(0):
                ticker_df = df[ticker].copy()
                if not ticker_df.empty and not ticker_df['PX_LAST'].isna().all():
                    results[ticker] = ticker_df

        print(f"Bloomberg 데이터 수집 완료: {len(results)}개 종목")

    except Exception as e:
        print(f"Bloomberg 오류: {e}")

    return results


def calculate_rsi(prices: pd.Series, period: int = 14) -> pd.Series:
    """
    Wilder's RSI 계산

    Args:
        prices: 종가 시리즈
        period: RSI 기간 (기본 14)

    Returns:
        RSI 시리즈
    """
    delta = prices.diff()

    gain = delta.where(delta > 0, 0.0)
    loss = (-delta).where(delta < 0, 0.0)

    # Wilder's smoothing
    avg_gain = gain.ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/period, min_periods=period, adjust=False).mean()

    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))

    return rsi


def fetch_investor_data(crawler: KRXCrawler, krx_codes: list, max_workers: int = 10) -> dict:
    """
    네이버 금융에서 투자자별 매매동향 수집 (병렬 처리)

    Args:
        crawler: KRXCrawler 인스턴스
        krx_codes: KRX 종목코드 리스트
        max_workers: 병렬 처리 워커 수 (기본 10)

    Returns:
        {code: DataFrame} 딕셔너리
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    import time

    results = {}
    total = len(krx_codes)
    completed = 0

    print(f"\n투자자 수급 데이터 수집 중... ({total}개 종목, 병렬 {max_workers}개)")

    def fetch_single(code):
        """단일 종목 수급 데이터 수집"""
        try:
            # 각 스레드에서 새로운 크롤러 인스턴스 사용 (세션 공유 문제 방지)
            local_crawler = KRXCrawler()
            df = local_crawler.get_investor_trading(code, pages=3)
            time.sleep(0.1)  # Rate limiting
            return code, df
        except Exception as e:
            logger.debug(f"수급 데이터 수집 실패 ({code}): {e}")
            return code, pd.DataFrame()

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(fetch_single, code): code for code in krx_codes}

        for future in as_completed(futures):
            code, df = future.result()
            completed += 1

            if not df.empty:
                results[code] = df

            if completed % 10 == 0 or completed == total:
                print(f"  진행: {completed}/{total}")

    print(f"투자자 수급 데이터 수집 완료: {len(results)}개 종목")
    return results


def create_summary_df(
    stock_info: pd.DataFrame,
    price_data: dict,
    investor_data: dict,
) -> pd.DataFrame:
    """
    종목별 요약 데이터프레임 생성

    Args:
        stock_info: 종목 정보 DataFrame
        price_data: Bloomberg 가격 데이터
        investor_data: 투자자 수급 데이터

    Returns:
        요약 DataFrame
    """
    rows = []

    for _, stock in stock_info.iterrows():
        code = stock['code']
        krx_code = stock['krx_code']
        ticker_ks = stock['ticker_ks']
        ticker_kq = stock['ticker_kq']

        row = {
            'code': code,
            'name': stock['name'],
            'listing_date': stock['initial_ipo_dt'].strftime('%Y-%m-%d'),
            'days_since_ipo': stock['days_since_ipo'],
        }

        # Bloomberg 데이터
        ticker = ticker_ks if ticker_ks in price_data else ticker_kq
        if ticker in price_data:
            df = price_data[ticker]

            # 최신 가격
            row['price'] = df['PX_LAST'].iloc[-1] if 'PX_LAST' in df.columns else None

            # RSI 계산
            if 'PX_LAST' in df.columns:
                rsi = calculate_rsi(df['PX_LAST'])
                row['rsi_14'] = round(rsi.iloc[-1], 2) if not rsi.empty else None

            # 거래대금 (백만원)
            if 'TURNOVER' in df.columns:
                row['turnover'] = round(df['TURNOVER'].iloc[-1] / 1_000_000, 0) if pd.notna(df['TURNOVER'].iloc[-1]) else None
        else:
            row['price'] = None
            row['rsi_14'] = None
            row['turnover'] = None

        # 투자자 수급 데이터
        if krx_code in investor_data:
            inv_df = investor_data[krx_code]

            # 최근 데이터
            if not inv_df.empty:
                latest = inv_df.iloc[-1] if len(inv_df) > 0 else None

                if latest is not None:
                    row['foreign_net'] = latest.get('외국인_순매수', None)
                    row['inst_net'] = latest.get('기관_순매수', None)

                # 5일 누적
                if len(inv_df) >= 5:
                    recent_5 = inv_df.tail(5)
                    row['foreign_5d'] = recent_5['외국인_순매수'].sum() if '외국인_순매수' in recent_5.columns else None
                    row['inst_5d'] = recent_5['기관_순매수'].sum() if '기관_순매수' in recent_5.columns else None
                else:
                    row['foreign_5d'] = None
                    row['inst_5d'] = None
        else:
            row['foreign_net'] = None
            row['inst_net'] = None
            row['foreign_5d'] = None
            row['inst_5d'] = None

        rows.append(row)

    result = pd.DataFrame(rows)

    # 컬럼 순서 정리
    columns = [
        'code', 'name', 'listing_date', 'days_since_ipo',
        'price', 'rsi_14', 'turnover',
        'foreign_net', 'inst_net', 'foreign_5d', 'inst_5d'
    ]
    result = result[[c for c in columns if c in result.columns]]

    return result


def main():
    """메인 실행 함수"""
    print("=" * 60)
    print("       Post IPO Daily Monitoring")
    print("       RSI & 수급 모니터링")
    print("=" * 60)

    # 설정
    config = Config()
    config.ensure_directories()

    # 경로 설정
    base_dir = Path(__file__).parent.parent  # ssh_project
    ipo_file = base_dir / "최초상장일.xlsx"
    output_dir = Path(__file__).parent / "output"
    output_dir.mkdir(exist_ok=True)

    # 1. 1년 이내 IPO 종목 로드
    print("\n[Step 1] 1년 이내 IPO 종목 로드")
    print("-" * 40)

    if not ipo_file.exists():
        print(f"파일 없음: {ipo_file}")
        sys.exit(1)

    stock_info = load_recent_ipos(str(ipo_file), days=365)
    print(f"대상 종목: {len(stock_info)}개")

    # 2. Bloomberg 데이터 수집
    print("\n[Step 2] Bloomberg 데이터 수집")
    print("-" * 40)

    # 먼저 KS로 시도
    tickers_ks = stock_info['ticker_ks'].tolist()
    end_date = datetime.now().strftime('%Y-%m-%d')
    start_date = (datetime.now() - timedelta(days=60)).strftime('%Y-%m-%d')

    price_data = fetch_bloomberg_data(tickers_ks, start_date, end_date)

    # 실패한 종목은 KQ로 재시도
    failed_ks = [t for t in tickers_ks if t not in price_data]
    if failed_ks:
        tickers_kq = [t.replace(' KS ', ' KQ ') for t in failed_ks]
        print(f"\nKOSDAQ 티커로 재시도: {len(tickers_kq)}개")
        price_data_kq = fetch_bloomberg_data(tickers_kq, start_date, end_date)
        price_data.update(price_data_kq)

    print(f"총 가격 데이터: {len(price_data)}개 종목")

    # 3. 투자자 수급 데이터 수집
    print("\n[Step 3] 투자자 수급 데이터 수집 (네이버 금융)")
    print("-" * 40)

    crawler = KRXCrawler()
    krx_codes = stock_info['krx_code'].tolist()
    investor_data = fetch_investor_data(crawler, krx_codes)

    # 4. 요약 데이터 생성
    print("\n[Step 4] 요약 데이터 생성")
    print("-" * 40)

    summary_df = create_summary_df(stock_info, price_data, investor_data)

    # RSI 기준 정렬 (낮은 순)
    summary_df = summary_df.sort_values('rsi_14', ascending=True, na_position='last')

    print(f"요약 데이터: {len(summary_df)}개 종목")

    # 5. 결과 저장
    print("\n[Step 5] 결과 저장")
    print("-" * 40)

    today = datetime.now().strftime('%Y%m%d')

    # RSI 필터링용
    oversold = summary_df[summary_df['rsi_14'] < 30].copy()
    overbought = summary_df[summary_df['rsi_14'] > 70].copy()

    # CSV 저장
    output_file = output_dir / f"ipo_monitoring_{today}.csv"
    summary_df.to_csv(output_file, index=False, encoding='utf-8-sig')
    print(f"저장 완료: {output_file}")

    # 6. 요약 출력
    print("\n" + "=" * 60)
    print("                    결과 요약")
    print("=" * 60)

    print(f"\n총 종목 수: {len(summary_df)}개")
    print(f"가격 데이터 수집: {len(price_data)}개")
    print(f"수급 데이터 수집: {len(investor_data)}개")

    if not oversold.empty:
        print(f"\nRSI 과매도 (< 30): {len(oversold)}개")
        for _, row in oversold.head(5).iterrows():
            print(f"  {row['name']}: RSI {row['rsi_14']}")

    if not overbought.empty:
        print(f"\nRSI 과매수 (> 70): {len(overbought)}개")
        for _, row in overbought.head(5).iterrows():
            print(f"  {row['name']}: RSI {row['rsi_14']}")

    print(f"\n출력 파일: {output_file}")
    print("=" * 60)


if __name__ == "__main__":
    main()
