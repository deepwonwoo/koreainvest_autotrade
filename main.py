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
    print(f"\n[오늘 계획] 레짐={plan['regime_level']} 노출={plan['exposure']*100:.0f}%")
    print(f"  사유: {plan['reason']}")
    print(f"  후보(점수순): {plan['ranked'][:5] or '현금 보유'}\n")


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
    from src.engine.trader import run_once, safe_run
    from src.notify.discord import Notifier
    logger.warning("⚠️ LIVE 모드 — 실제 주문이 발생합니다.")
    notifier = Notifier(cfg["secrets"].get("DISCORD_WEBHOOK_URL", ""))
    snap = safe_run(lambda: run_once(cfg, live=True, enable_orders=True), notifier, "LIVE")
    if snap:
        logger.info("LIVE 완료. 평가액 %s원", f"{snap['equity']:,.0f}")


def cmd_guard(cfg, armed: bool):
    """장중 매도전용 가드(손절·트레일링·서킷). 플래그 없으면 PAPER 점검."""
    from src.engine.trader import run_guard, safe_run
    from src.notify.discord import Notifier
    if armed:
        logger.warning("⚠️ GUARD-LIVE — 손절 조건 시 실제 매도가 발생합니다.")
    notifier = Notifier(cfg["secrets"].get("DISCORD_WEBHOOK_URL", ""))
    snap = safe_run(lambda: run_guard(cfg, live=armed, enable_orders=armed),
                    notifier, "GUARD-LIVE" if armed else "GUARD")
    if snap:
        logger.info("가드 완료. 평가액 %s원 주문 %d건", f"{snap['equity']:,.0f}", len(snap["trades"]))


def cmd_paper_run(cfg, sleeve_name=None, run_all=False):
    """모의 슬리브 실행 — 실주문 절대 없음(PaperBroker). --all 또는 --sleeve NAME."""
    from src.engine import sleeve as sleeve_mod
    from src.engine.trader import safe_run
    from src.notify.discord import Notifier
    sleeves = sleeve_mod.load_sleeves(cfg)
    if not sleeves:
        print("paper_sleeves 설정이 없습니다 (config.yaml).")
        return
    if not run_all:
        if sleeve_name is None:
            sleeve_name = sleeves[0]["name"]
        sleeves = [s for s in sleeves if s["name"] == sleeve_name]
        if not sleeves:
            print(f"슬리브 '{sleeve_name}' 없음. 사용가능: {[s['name'] for s in sleeve_mod.load_sleeves(cfg)]}")
            sys.exit(2)
    notifier = Notifier(cfg.get("secrets", {}).get("DISCORD_WEBHOOK_URL", ""))
    for s in sleeves:
        snap = safe_run(lambda s=s: sleeve_mod.run_sleeve(cfg, s), notifier, f"PAPER:{s['name']}")
        if snap:
            logger.info("[paper-run] %s 평가액 %s원", s["name"], f"{snap['equity']:,.0f}")


def cmd_compare(cfg):
    from src.engine import compare as compare_mod
    print("\n" + compare_mod.build_compare(cfg) + "\n")


def cmd_daily_report(cfg):
    from src.engine.daily_report import write_daily_report
    from src.notify.discord import Notifier
    text, path = write_daily_report(cfg)
    print("\n" + text + "\n")
    logger.info("일일 리포트 저장: %s", path)
    Notifier(cfg.get("secrets", {}).get("DISCORD_WEBHOOK_URL", "")).send(text[:1900])


def cmd_ai_score(cfg):
    from src.engine import ai_score
    print("\n" + ai_score.build_ai_score() + "\n")


def cmd_backtest(cfg, start):
    import runpy
    sys.argv = ["run_backtest.py"] + ([start] if start else [])
    runpy.run_path("scripts/run_backtest.py", run_name="__main__")


def cmd_review(cfg):
    from src.engine.review import build_report
    print("\n" + build_report() + "\n")


def cmd_brief(cfg):
    from src.engine.review import build_brief
    print("\n" + build_brief() + "\n")


def cmd_collect(cfg, intraday=False):
    from src.engine.collect import collect_market
    snap = collect_market(cfg, intraday=intraday)
    logger.info("market_snapshot.json 저장: 레짐 %s%s", snap.get("regime_level"),
                " (intraday)" if intraday else "")


def cmd_decide(args):
    import json
    from src.agent import schema
    from src.engine.ailog import log_decision_checkpoint
    if args.exposure is None:
        print("사용법: python main.py decide --exposure 0.0~1.0 [--level 0~3] [--reason '...'] "
              "[--vetoes 005930,000270] [--tilts '{\"005930\":1.3}'] [--news '...'] "
              "[--intent defensive|full] [--checkpoint intraday-11h]")
        sys.exit(2)
    tilts = json.loads(args.tilts) if args.tilts else {}
    vetoes = args.vetoes.split(",") if args.vetoes else []
    d = schema.write_decision(target_exposure=args.exposure,
                              regime_level=args.level if args.level is not None else 1,
                              tilts=tilts, vetoes=vetoes,
                              reason=args.reason or "", news_summary=args.news or "",
                              intent=getattr(args, "intent", None) or "full",
                              checkpoint=getattr(args, "checkpoint", None) or "")
    log_decision_checkpoint(d)   # 매 체크포인트 판단 로그(§6-2)
    print(f"✅ decision.json: 노출 {d['target_exposure']*100:.0f}% 레짐 {d['regime_level']} "
          f"틸트{len(d['tilts'])} veto{len(d['vetoes'])} intent={d['intent']} "
          f"ck={d['checkpoint'] or '-'} (엔진은 레짐 천장·하향만 반영, AI 직접주문 없음)")


def main():
    ap = argparse.ArgumentParser(description="KIS 자동매매")
    ap.add_argument("mode", choices=["status", "plan", "dryrun", "live", "guard",
                                     "backtest", "collect", "decide", "review", "brief",
                                     "paper-run", "compare", "daily-report", "ai-score"])
    ap.add_argument("start", nargs="?", help="backtest 시작일 YYYYMMDD")
    ap.add_argument("--i-understand-real-orders", action="store_true",
                    help="live 모드에서 실주문 활성화")
    ap.add_argument("--exposure", type=float, help="decide: 목표 노출 0.0~1.0")
    ap.add_argument("--level", type=int, help="decide: 위험도 0~3")
    ap.add_argument("--reason", type=str, help="decide: 판단 근거")
    ap.add_argument("--tilts", type=str, help='decide: 종목 틸트 JSON 예 {"005930":1.3}')
    ap.add_argument("--vetoes", type=str, help="decide: 제외 종목 코드 쉼표구분")
    ap.add_argument("--news", type=str, help="decide: 뉴스/시황 요약")
    ap.add_argument("--sleeve", type=str, help="paper-run: 실행할 슬리브 이름")
    ap.add_argument("--all", action="store_true", help="paper-run: 모든 슬리브 실행")
    ap.add_argument("--intent", type=str, help="decide: defensive|full (실돈은 방어전용 권장)")
    ap.add_argument("--checkpoint", type=str, help="decide: 체크포인트 id 예 intraday-11h")
    ap.add_argument("--intraday", action="store_true", help="collect: 장중 경량 방어 스냅샷")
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
    elif args.mode == "guard":
        cmd_guard(cfg, args.i_understand_real_orders)
    elif args.mode == "backtest":
        cmd_backtest(cfg, args.start)
    elif args.mode == "collect":
        cmd_collect(cfg, intraday=args.intraday)
    elif args.mode == "review":
        cmd_review(cfg)
    elif args.mode == "brief":
        cmd_brief(cfg)
    elif args.mode == "decide":
        cmd_decide(args)
    elif args.mode == "paper-run":
        cmd_paper_run(cfg, sleeve_name=args.sleeve, run_all=args.all)
    elif args.mode == "compare":
        cmd_compare(cfg)
    elif args.mode == "daily-report":
        cmd_daily_report(cfg)
    elif args.mode == "ai-score":
        cmd_ai_score(cfg)


if __name__ == "__main__":
    main()
