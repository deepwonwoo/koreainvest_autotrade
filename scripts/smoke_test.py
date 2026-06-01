"""
KIS API 읽기 전용 스모크 테스트.
- 토큰 발급/캐시, 현재가, 기간별 일봉, 지수, 잔고/현금 조회만 수행.
- **주문은 절대 호출하지 않음** (enable_orders=False 기본).
실행: python scripts/smoke_test.py
"""
import sys
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.kis.client import KISClient, load_config  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def main():
    cfg = load_config("config")
    client = KISClient(cfg["secrets"], enable_orders=False)  # 주문 차단 확인
    print(f"\n환경: {'실전' if client.is_real else '모의'} | URL={client.url_base}\n")

    print("── 1) 토큰 ──")
    client._ensure_token()
    print(f"   OK 토큰 길이={len(client._access_token)} 만료={client._token_expires_at:%m-%d %H:%M}")

    print("\n── 2) 현재가 (삼성전자 005930) ──")
    p = client.get_current_price("005930")
    print(f"   {p['name']} 현재가={p['price']:,} 등락={p['change_rate']}% "
          f"거래대금={p['value']:,} 시총={p['market_cap']:,}억")

    print("\n── 3) 기간별 일봉 (삼성전자, 최근 윈도우) ──")
    rows = client.get_daily_chart("005930", "20250101", "20260531")
    print(f"   받은 봉 개수={len(rows)}")
    if rows:
        print(f"   최초={rows[0]['date']} 종가={rows[0]['close']:,} | "
              f"최근={rows[-1]['date']} 종가={rows[-1]['close']:,}")

    print("\n── 3b) KODEX200 ETF 일봉 (레짐 프록시 검증) ──")
    etf = client.get_daily_chart("069500", "20250101", "20260531")
    print(f"   받은 봉 개수={len(etf)}  최근={etf[-1]['date'] if etf else 'N/A'}")

    print("\n── 4) 코스피 지수 (0001) ──")
    try:
        idx = client.get_index_price("0001")
        print(f"   코스피={idx['value']:,} 등락={idx['change_rate']}%")
    except Exception as e:  # noqa: BLE001
        print(f"   [지수 API 실패 → ETF로 대체 예정] {e}")

    print("\n── 5) 계좌 (읽기 전용) ──")
    try:
        cash = client.get_cash()
        print(f"   주문가능현금={cash:,}원")
        summ = client.get_balance_summary()
        print(f"   총평가={summ['total_eval']:,} 예수금={summ['cash']:,} 평가손익={summ['pnl']:,}")
        hold = client.get_holdings()
        if hold:
            for c, h in hold.items():
                print(f"   보유: {h['name']}({c}) {h['qty']}주 수익률 {h['pnl_rate']}%")
        else:
            print("   보유 종목 없음")
    except Exception as e:  # noqa: BLE001
        print(f"   [계좌 조회 실패] {e}")

    print("\n── 6) 주문 차단 확인 ──")
    try:
        client.buy("005930", 1, 1000)
        print("   !!! 위험: 주문이 차단되지 않음 !!!")
    except PermissionError as e:
        print(f"   OK 주문 차단됨: {e}")

    print("\n✅ 스모크 테스트 완료 (읽기 전용)\n")


if __name__ == "__main__":
    main()
