"""
로깅 설정
- 콘솔 + 일별 파일 로깅
- 매매 기록 CSV 저장
- 학습 데이터 JSON 기록 (매매 시점의 모든 지표를 기록하여 향후 분석/최적화에 활용)
"""
import os
import csv
import json
import logging
import datetime


def setup_logger(log_dir: str = "logs") -> logging.Logger:
    """로거 설정: 콘솔 + 파일 동시 출력"""
    os.makedirs(log_dir, exist_ok=True)

    today = datetime.date.today().strftime("%Y-%m-%d")
    log_file = os.path.join(log_dir, f"{today}.log")

    # 루트 로거 설정
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    # 기존 핸들러 제거 (중복 방지)
    root_logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # 콘솔 핸들러
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    root_logger.addHandler(console)

    # 파일 핸들러
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    return root_logger


class TradeRecorder:
    """매매 기록 CSV 저장"""

    def __init__(self, record_dir: str = "records"):
        os.makedirs(record_dir, exist_ok=True)
        today = datetime.date.today().strftime("%Y-%m-%d")
        self.filepath = os.path.join(record_dir, f"{today}.csv")
        self._init_file()

    def _init_file(self):
        """CSV 파일 초기화 (헤더 작성)"""
        if not os.path.exists(self.filepath):
            with open(self.filepath, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "시각", "종목코드", "종목명", "구분",
                    "수량", "가격", "사유",
                ])

    def record(self, code: str, name: str, action: str,
               qty: int, price: int, reason: str = ""):
        """매매 기록 추가"""
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(self.filepath, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([now, code, name, action, qty, price, reason])


class TradeAnalytics:
    """학습 데이터 JSON 기록기.

    매수/매도 시점의 모든 시장 지표를 기록하여,
    향후 파라미터 최적화/전략 개선에 활용합니다.

    기록 항목:
    - 매수: 매수 시점 지표 (목표가, 현재가, 거래량, MA5, 돌파강도 등)
    - 매도: 매도 사유, 보유 시간, 손익률
    - 일일 요약: 승률, 평균 수익, 최대 낙폭 등
    """

    def __init__(self, data_dir: str = "analytics"):
        os.makedirs(data_dir, exist_ok=True)
        today = datetime.date.today().strftime("%Y-%m-%d")
        self.filepath = os.path.join(data_dir, f"{today}.jsonl")
        self._buy_records: dict[str, dict] = {}  # code → 매수 시점 데이터

    def record_buy(self, code: str, name: str, qty: int, price: int,
                   details: dict, reason: str):
        """매수 시점 데이터 기록"""
        now = datetime.datetime.now()
        record = {
            "event": "buy",
            "timestamp": now.isoformat(),
            "code": code,
            "name": name,
            "qty": qty,
            "price": price,
            "reason": reason,
            "details": {
                "target": details.get("target", 0),
                "breakout_strength": details.get("breakout_strength", 0),
                "volume_ratio": details.get("volume_ratio", 0),
                "ma5": details.get("ma5", 0),
                "rise_from_open": details.get("rise_from_open", 0),
                "today_open": details.get("today_open", 0),
                "prev_high": details.get("prev_high", 0),
                "prev_low": details.get("prev_low", 0),
            },
            "market_time": now.strftime("%H:%M:%S"),
        }
        self._buy_records[code] = record
        self._append(record)

    def record_sell(self, code: str, name: str, qty: int, price: int,
                    reason: str, profit_rate: float = 0.0):
        """매도 시점 데이터 기록"""
        now = datetime.datetime.now()
        buy_data = self._buy_records.pop(code, {})

        # 보유 시간 계산
        hold_minutes = 0
        if buy_data and "timestamp" in buy_data:
            try:
                buy_time = datetime.datetime.fromisoformat(buy_data["timestamp"])
                hold_minutes = (now - buy_time).total_seconds() / 60
            except Exception:
                pass

        record = {
            "event": "sell",
            "timestamp": now.isoformat(),
            "code": code,
            "name": name,
            "qty": qty,
            "price": price,
            "reason": reason,
            "profit_rate": profit_rate,
            "hold_minutes": round(hold_minutes, 1),
            "buy_price": buy_data.get("price", 0),
            "buy_details": buy_data.get("details", {}),
            "market_time": now.strftime("%H:%M:%S"),
        }
        self._append(record)
        return record

    def record_filter_reject(self, code: str, name: str, reason: str,
                              details: dict):
        """필터 거부 데이터 기록 (목표가 미달은 제외)"""
        now = datetime.datetime.now()
        record = {
            "event": "filter_reject",
            "timestamp": now.isoformat(),
            "code": code,
            "name": name,
            "reason": reason,
            "details": {k: v for k, v in details.items()
                        if isinstance(v, (int, float, str))},
            "market_time": now.strftime("%H:%M:%S"),
        }
        self._append(record)

    def record_daily_summary(self, total_eval: int, initial_total: int,
                             buy_count: int, sell_count: int,
                             today_trades: list):
        """일일 요약 기록"""
        day_pnl = total_eval - initial_total
        day_pnl_pct = day_pnl / initial_total * 100 if initial_total > 0 else 0

        # 승/패 계산
        wins = 0
        losses = 0
        for t in today_trades:
            if t["action"] == "매도" and t.get("profit_rate") is not None:
                if t["profit_rate"] >= 0:
                    wins += 1
                else:
                    losses += 1

        record = {
            "event": "daily_summary",
            "timestamp": datetime.datetime.now().isoformat(),
            "date": datetime.date.today().isoformat(),
            "total_eval": total_eval,
            "initial_total": initial_total,
            "day_pnl": day_pnl,
            "day_pnl_pct": round(day_pnl_pct, 4),
            "buy_count": buy_count,
            "sell_count": sell_count,
            "wins": wins,
            "losses": losses,
            "win_rate": round(wins / (wins + losses) * 100, 1) if (wins + losses) > 0 else 0,
        }
        self._append(record)

    def record_session_config(self, config: dict):
        """세션 시작 시 전체 설정값 기록 (디버깅 + 파라미터 최적화용)"""
        # 민감 정보 제외
        safe_keys = [
            "VOLATILITY_K", "MIN_BREAKOUT_RATIO", "VOLUME_FILTER_RATIO",
            "MAX_BUY_FROM_OPEN", "BUY_START_MINUTE", "BUY_CUTOFF_HOUR",
            "STOP_LOSS", "TAKE_PROFIT", "TRAILING_STOP", "TRAILING_MIN_PEAK",
            "MAX_DAILY_LOSS", "VOLATILITY_STOP_FACTOR", "TARGET_BUY_COUNT",
            "SCAN_INTERVAL", "STATUS_REPORT_INTERVAL", "MARKET_DATA_TTL",
        ]
        safe_config = {k: config.get(k) for k in safe_keys if config.get(k) is not None}
        safe_config["symbol_count"] = len(config.get("SYMBOL_LIST", []))
        record = {
            "event": "session_config",
            "timestamp": datetime.datetime.now().isoformat(),
            "config": safe_config,
        }
        self._append(record)

    def record_portfolio_snapshot(self, holdings: dict,
                                  peak_profits: dict = None,
                                  vol_stops: dict = None):
        """보유 종목 스냅샷 기록 (30분마다 호출)

        Args:
            holdings: {code: {name, qty, buy_price, current_price, profit_rate}}
            peak_profits: {code: peak_profit_rate}
            vol_stops: {code: volatility_stop_price}
        """
        now = datetime.datetime.now()
        snapshot = []
        for code, info in holdings.items():
            entry = {
                "code": code,
                "name": info.get("name", code),
                "qty": info.get("qty", 0),
                "buy_price": info.get("buy_price", 0),
                "current_price": info.get("current_price", 0),
                "profit_rate": info.get("profit_rate", 0),
            }
            if peak_profits and code in peak_profits:
                entry["peak_profit"] = round(peak_profits[code] * 100, 2)
            if vol_stops and code in vol_stops:
                entry["vol_stop_price"] = vol_stops[code]
            snapshot.append(entry)
        record = {
            "event": "portfolio_snapshot",
            "timestamp": now.isoformat(),
            "market_time": now.strftime("%H:%M:%S"),
            "holdings": snapshot,
            "holding_count": len(snapshot),
        }
        self._append(record)

    def record_buy_fail(self, code: str, name: str, reason: str,
                        cash: int, price: int, qty: int,
                        fail_count: int):
        """매수 실패 상세 기록"""
        record = {
            "event": "buy_fail",
            "timestamp": datetime.datetime.now().isoformat(),
            "code": code,
            "name": name,
            "reason": reason,
            "available_cash": cash,
            "attempted_price": price,
            "attempted_qty": qty,
            "fail_count": fail_count,
            "market_time": datetime.datetime.now().strftime("%H:%M:%S"),
        }
        self._append(record)

    def record_eod_decision(self, code: str, name: str, action: str,
                            profit_rate: float, reason: str):
        """장마감 매도/이월 판단 기록"""
        record = {
            "event": "eod_decision",
            "timestamp": datetime.datetime.now().isoformat(),
            "code": code,
            "name": name,
            "action": action,  # "sell" or "hold"
            "profit_rate": round(profit_rate * 100, 2),
            "reason": reason,
            "market_time": datetime.datetime.now().strftime("%H:%M:%S"),
        }
        self._append(record)

    def record_market_context(self, kospi: dict):
        """v4.2: KOSPI 지수 등 시장 컨텍스트 기록"""
        record = {
            "event": "market_context",
            "timestamp": datetime.datetime.now().isoformat(),
            "kospi_index": kospi.get("index", 0),
            "kospi_change": kospi.get("change", 0),
            "kospi_change_rate": kospi.get("change_rate", 0),
            "kospi_volume": kospi.get("volume", 0),
        }
        self._append(record)

    def _append(self, record: dict):
        """JSONL 파일에 한 줄 추가"""
        # 매수 기록 추적 (매도 시 손익률 계산용)
        if record.get("event") == "buy":
            code = record.get("code", "")
            if code:
                self._buy_records[code] = {
                    "price": record.get("price", 0),
                    "qty": record.get("qty", 0),
                }
        try:
            with open(self.filepath, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception as e:
            logging.getLogger(__name__).error(
                "[학습 데이터] 기록 실패: %s", e
            )

