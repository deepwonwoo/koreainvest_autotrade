#!/usr/bin/env python3
"""
KIS 자동매매 시스템 — 통합 엔트리.

사용법:
  python main.py status     # 계좌·레짐·오늘 목표만 출력(주문 0)
  python main.py plan       # 오늘 목표 배분 계산만(주문 0)
  python main.py dryrun     # 종이거래(가짜체결, 실주문 0) 1회 점검
  python main.py backtest [START]   # 백테스트 + 리포트
  python main.py collect    # 레짐 입력 데이터 수집(AI/Cowork용 snapshot)
  python main.py decide --exposure 0.7 --level 2 --reason "..."  # AI가 오늘 노출 기록
  python main.py live  --i-understand-real-orders   # 실주문(명시 플래그 필수)

설계: 하루 한 번 실행 → 1회 점검·체결 후 종료(멱등·재시작가능).
"""
import sys
import argparse
import logging

from src.kis.client import load_config
from src.utils.logger import setup_logger

logger = logging.getLogger("main")


def cmd_status(cfg):
    from src.kis.client import KISClient
    from src.engine import planner
    client = KISClient(cfg["secrets"], enable_orders=False)
    cash = client.get_cash()
    summ = client.get_balance_summary()
    hold = client.get_holdings()
    print(f"\n[계좌] 주문가능현금 {cash:,}원 | 총평가 {summ['total_eval']:,}원 | "
          f"평가손익 {summ['pnl']:,}원")
    if hold:
        for c, h in hold.items():
            print(f"  보유 {h['name']}({c}) {h['qty']}주 수익률 {h['pnl_rate']}%")
    else:
        print("  보유 종목 없음")
    plan = planner.plan_today(client, cfg)
    print(f"\n[오늘 계획] mode={plan['mode']} 레짐={plan['regime_level']} "
          f"노출={plan['exposure']*100:.0f}%")
    print(f"  사유: {plan['reason']}")
    print(f"  목표: {plan['targets'] or '현금 보유'}\n")


def cmd_plan(cfg):
    from src.kis.client import KISClient
    from src.engine import planner
    client = KISClient(cfg["secrets"], enable_orders=False)
    import json
    print(json.dumps(planner.plan_today(client, cfg), ensure_ascii=False, indent=2))


def cmd_dryrun(cfg):
    from src.engine.trader import run_once
    snap = run_once(cfg, live=False, enable_orders=False)
    logger.info("드라이런 완료. 평가액 %s원", f"{snap['equity']:,.0f}")


def cmd_live(cfg, armed: bool):
    if not armed:
        print("\n⛔ 실주문은 안전을 위해 명시 플래그가 필요합니다:")
        print("   python main.py live --i-understand-real-orders\n")
        print("   (먼저 dryrun 으로 충분히 검증하세요.)")
        sys.exit(2)
    from src.engine.trader import run_once
    logger.warning("⚠️ LIVE 모드 — 실제 주문이 발생합니다.")
    snap = run_once(cfg, live=True, enable_orders=True)
    logger.info("LIVE 완료. 평가액 %s원", f"{snap['equity']:,.0f}")


def cmd_backtest(cfg, start):
    import runpy
    sys.argv = ["run_backtest.py"] + ([start] if start else [])
    runpy.run_path("scripts/run_backtest.py", run_name="__main__")


def cmd_collect(cfg):
    from src.engine.collect import collect_market
    snap = collect_market(cfg)
    logger.info("market_snapshot.json 저장: 레짐 %s", snap.get("regime_level"))


def cmd_decide(args):
    from src.agent import schema
    if args.exposure is None:
        print("사용법: python main.py decide --exposure 0.0~1.0 [--level 0~3] [--reason '...']")
        sys.exit(2)
    d = schema.write_decision(max_exposure=args.exposure,
                              regime_level=args.level if args.level is not None else 1,
                              reason=args.reason or "", source="cowork")
    print(f"✅ decision.json 작성: 노출 {d['max_exposure']*100:.0f}% 레짐 {d['regime_level']} "
          f"(엔진은 룰 노출보다 낮을 때만 반영 = 위험 낮추기 전용)")


def main():
    ap = argparse.ArgumentParser(description="KIS 자동매매")
    ap.add_argument("mode", choices=["status", "plan", "dryrun", "live", "backtest",
                                     "collect", "decide"])
    ap.add_argument("start", nargs="?", help="backtest 시작일 YYYYMMDD")
    ap.add_argument("--i-understand-real-orders", action="store_true",
                    help="live 모드에서 실주문 활성화")
    ap.add_argument("--exposure", type=float, help="decide: 목표 노출 0.0~1.0")
    ap.add_argument("--level", type=int, help="decide: 위험도 0~3")
    ap.add_argument("--reason", type=str, help="decide: 판단 근거")
    args = ap.parse_args()

    setup_logger()
    cfg = load_config("config")

    if args.mode == "status":
        cmd_status(cfg)
    elif args.mode == "plan":
        cmd_plan(cfg)
    elif args.mode == "dryrun":
        cmd_dryrun(cfg)
    elif args.mode == "live":
        cmd_live(cfg, args.i_understand_real_orders)
    elif args.mode == "backtest":
        cmd_backtest(cfg, args.start)
    elif args.mode == "collect":
        cmd_collect(cfg)
    elif args.mode == "decide":
        cmd_decide(args)


if __name__ == "__main__":
    main()
