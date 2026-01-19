#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Post IPO Screening - RSI + 수급 스크리닝
=========================================
RSI 과매도 구간 + 외국인/기관 순매수 종목 필터링

실행 방법:
    python screen_ipo.py

입력 파일:
    - output/ipo_monitoring_{날짜}.csv: RSI 데이터
    - orderflow.xlsx: 외국인/기관 수급 데이터

출력 파일:
    - output/screened_{날짜}.csv: 스크리닝 결과
"""
import pandas as pd
from datetime import datetime
from pathlib import Path


def load_rsi_data(output_dir: Path) -> pd.DataFrame:
    """
    최신 RSI 모니터링 데이터 로드
    """
    # 최신 파일 찾기
    csv_files = list(output_dir.glob("ipo_monitoring_*.csv"))
    if not csv_files:
        raise FileNotFoundError("ipo_monitoring CSV 파일이 없습니다.")

    latest_file = max(csv_files, key=lambda x: x.stat().st_mtime)
    print(f"RSI 데이터 로드: {latest_file.name}")

    df = pd.read_csv(latest_file)
    return df


def load_orderflow_data(file_path: Path) -> pd.DataFrame:
    """
    수급 데이터 로드 (orderflow.xlsx)

    예상 컬럼:
    - code: 종목코드
    - foreign_net: 외국인 순매수
    - inst_net: 기관 순매수
    """
    print(f"수급 데이터 로드: {file_path.name}")
    df = pd.read_excel(file_path)
    return df


def screen_stocks(
    rsi_df: pd.DataFrame,
    orderflow_df: pd.DataFrame,
    rsi_threshold: float = 30.0,
    foreign_threshold: float = 0,
    inst_threshold: float = 0,
) -> pd.DataFrame:
    """
    스크리닝 조건:
    1. RSI < rsi_threshold (과매도)
    2. 외국인 순매수 > foreign_threshold
    3. 기관 순매수 > inst_threshold

    Args:
        rsi_df: RSI 데이터
        orderflow_df: 수급 데이터
        rsi_threshold: RSI 과매도 기준 (기본 30)
        foreign_threshold: 외국인 순매수 기준 (기본 0, 순매수 상태)
        inst_threshold: 기관 순매수 기준 (기본 0, 순매수 상태)

    Returns:
        스크리닝된 종목 DataFrame
    """
    # 1. RSI 과매도 필터
    oversold = rsi_df[rsi_df['rsi_14'] < rsi_threshold].copy()
    print(f"\n[Step 1] RSI < {rsi_threshold} 과매도 종목: {len(oversold)}개")

    if oversold.empty:
        print("과매도 종목이 없습니다.")
        return pd.DataFrame()

    # 2. 수급 데이터 병합
    # orderflow의 code 컬럼 형식에 맞게 조정 필요
    # 예: A005930 -> 005930 또는 그 반대

    # code 컬럼 정규화 (A 제거)
    if 'code' in orderflow_df.columns:
        orderflow_df['code_clean'] = orderflow_df['code'].astype(str).str.replace('A', '', regex=False)

    if 'code' in oversold.columns:
        oversold['code_clean'] = oversold['code'].astype(str).str.replace('A', '', regex=False)

    # 병합
    merged = oversold.merge(
        orderflow_df,
        left_on='code_clean',
        right_on='code_clean',
        how='left',
        suffixes=('', '_flow')
    )

    print(f"[Step 2] 수급 데이터 병합 완료: {len(merged)}개")

    # 3. 외국인 순매수 필터
    # orderflow.xlsx의 실제 컬럼명에 맞게 조정 필요
    foreign_col = None
    inst_col = None

    # 가능한 컬럼명 탐색
    for col in merged.columns:
        if '외국인' in col and '순매' in col:
            foreign_col = col
        elif '기관' in col and '순매' in col:
            inst_col = col

    # 컬럼이 없으면 기본 컬럼명 시도
    if foreign_col is None:
        foreign_col = 'foreign_net_flow' if 'foreign_net_flow' in merged.columns else 'foreign_net'
    if inst_col is None:
        inst_col = 'inst_net_flow' if 'inst_net_flow' in merged.columns else 'inst_net'

    print(f"  외국인 컬럼: {foreign_col}")
    print(f"  기관 컬럼: {inst_col}")

    # 필터링
    conditions = []

    if foreign_col in merged.columns:
        merged[foreign_col] = pd.to_numeric(merged[foreign_col], errors='coerce')
        conditions.append(merged[foreign_col] > foreign_threshold)

    if inst_col in merged.columns:
        merged[inst_col] = pd.to_numeric(merged[inst_col], errors='coerce')
        conditions.append(merged[inst_col] > inst_threshold)

    if not conditions:
        print("수급 데이터 컬럼을 찾을 수 없습니다.")
        return merged

    # 외국인 OR 기관 순매수 (둘 중 하나라도 만족)
    final_condition = conditions[0]
    for cond in conditions[1:]:
        final_condition = final_condition | cond

    screened = merged[final_condition].copy()

    print(f"[Step 3] 외국인/기관 순매수 필터: {len(screened)}개")

    # 4. 정렬 (RSI 낮은 순)
    screened = screened.sort_values('rsi_14', ascending=True)

    return screened


def main():
    """메인 실행 함수"""
    print("=" * 60)
    print("       Post IPO Screening")
    print("       RSI 과매도 + 외국인/기관 순매수")
    print("=" * 60)

    # 경로 설정
    base_dir = Path(__file__).parent
    output_dir = base_dir / "output"
    orderflow_file = base_dir / "orderflow.xlsx"

    # 1. 데이터 로드
    print("\n[데이터 로드]")
    print("-" * 40)

    try:
        rsi_df = load_rsi_data(output_dir)
        print(f"  RSI 데이터: {len(rsi_df)}개 종목")
    except FileNotFoundError as e:
        print(f"오류: {e}")
        print("먼저 run_ipo_monitor.py를 실행하세요.")
        return

    if not orderflow_file.exists():
        print(f"\n오류: {orderflow_file} 파일이 없습니다.")
        print("orderflow.xlsx 파일을 프로젝트 폴더에 배치하세요.")
        return

    orderflow_df = load_orderflow_data(orderflow_file)
    print(f"  수급 데이터: {len(orderflow_df)}개 종목")
    print(f"  컬럼: {list(orderflow_df.columns)}")

    # 2. 스크리닝
    print("\n[스크리닝]")
    print("-" * 40)

    screened = screen_stocks(
        rsi_df=rsi_df,
        orderflow_df=orderflow_df,
        rsi_threshold=30.0,      # RSI 30 이하
        foreign_threshold=0,      # 외국인 순매수 > 0
        inst_threshold=0,         # 기관 순매수 > 0
    )

    # 3. 결과 저장
    print("\n[결과]")
    print("-" * 40)

    if screened.empty:
        print("스크리닝 조건을 만족하는 종목이 없습니다.")
        return

    # 주요 컬럼만 선택
    display_cols = ['code', 'name', 'listing_date', 'days_since_ipo',
                    'price', 'rsi_14', 'turnover']

    # 수급 관련 컬럼 추가
    for col in screened.columns:
        if '외국인' in col or '기관' in col or 'foreign' in col or 'inst' in col:
            if col not in display_cols:
                display_cols.append(col)

    # 존재하는 컬럼만 선택
    display_cols = [c for c in display_cols if c in screened.columns]
    result = screened[display_cols]

    # CSV 저장
    today = datetime.now().strftime('%Y%m%d')
    output_file = output_dir / f"screened_{today}.csv"
    result.to_csv(output_file, index=False, encoding='utf-8-sig')

    print(f"\n스크리닝 결과: {len(result)}개 종목")
    print(f"저장 완료: {output_file}")

    # 결과 미리보기
    print("\n[스크리닝 종목]")
    print("=" * 60)
    for _, row in result.iterrows():
        print(f"  {row.get('name', 'N/A'):12s} | RSI: {row.get('rsi_14', 'N/A'):5.1f} | 상장 {row.get('days_since_ipo', 'N/A')}일")
    print("=" * 60)


if __name__ == "__main__":
    main()
