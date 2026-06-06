"""
한국투자증권(KIS) Open API 클라이언트 (재설계판).

설계 포인트
- **토큰 파일 캐시**: 24h 유효 토큰을 디스크에 저장·재사용(과발급 제한 회피).
- **유량제한 대응**: 호출 간 최소 간격 + 지수 백오프 재시도.
- **읽기 전용 우선**: 시세/잔고 조회 메서드 중심.
- **주문 안전장치**: 주문 메서드는 `enable_orders=True`일 때만 동작(기본 차단).
  → 개발/백테스트 중 실수로도 실주문이 나가지 않음.
"""
from __future__ import annotations

import json
import time
import datetime as dt
import logging
from pathlib import Path

import requests
import yaml

from . import endpoints as ep

logger = logging.getLogger(__name__)

KST = dt.timezone(dt.timedelta(hours=9))


def load_config(config_dir: str | Path = "config") -> dict:
    """config.yaml(파라미터) + secrets.yaml(비밀) 병합 로드."""
    config_dir = Path(config_dir)
    cfg: dict = {}
    cfg_path = config_dir / "config.yaml"
    sec_path = config_dir / "secrets.yaml"
    if cfg_path.exists():
        with open(cfg_path, encoding="utf-8") as f:
            cfg.update(yaml.safe_load(f) or {})
    if not sec_path.exists():
        raise FileNotFoundError(
            f"{sec_path} 없음. config/secrets.example.yaml 를 복사해 키를 채우세요."
        )
    with open(sec_path, encoding="utf-8") as f:
        cfg["secrets"] = yaml.safe_load(f) or {}
    return cfg


class KISApiError(RuntimeError):
    """KIS API가 실패(rt_cd != 0)를 반환했을 때."""


class KISClient:
    def __init__(
        self,
        secrets: dict,
        *,
        cache_dir: str | Path = "data/cache",
        call_sleep: float = 0.25,
        enable_orders: bool = False,
    ):
        self.app_key = secrets["APP_KEY"]
        self.app_secret = secrets["APP_SECRET"]
        self.cano = secrets.get("CANO", "")
        self.acnt_prdt_cd = secrets.get("ACNT_PRDT_CD", "01")
        self.url_base = secrets["URL_BASE"].rstrip("/")
        self.is_real = "openapivts" not in self.url_base  # 실전 여부
        self.enable_orders = enable_orders

        self.call_sleep = call_sleep
        self._last_call = 0.0
        self._session = requests.Session()

        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        # 앱키 앞 8자로 캐시 파일 구분(실전/모의 혼용 방지)
        self._token_file = self.cache_dir / f"token_{self.app_key[:8]}.json"
        self._access_token = ""
        self._token_expires_at = dt.datetime(1970, 1, 1, tzinfo=KST)  # 과거 sentinel
        self._load_cached_token()

    # ─────────────────── 인증/토큰 ───────────────────

    def _load_cached_token(self) -> None:
        if not self._token_file.exists():
            return
        try:
            data = json.loads(self._token_file.read_text())
            exp = dt.datetime.fromisoformat(data["expires_at"])
            if dt.datetime.now(KST) < exp - dt.timedelta(minutes=10):
                self._access_token = data["access_token"]
                self._token_expires_at = exp
                logger.info("캐시 토큰 재사용 (만료 %s)", exp.strftime("%m-%d %H:%M"))
        except Exception as e:  # noqa: BLE001
            logger.warning("토큰 캐시 로드 실패(무시): %s", e)

    def _ensure_token(self) -> None:
        if dt.datetime.now(KST) >= self._token_expires_at - dt.timedelta(minutes=10):
            self._issue_token()

    def _issue_token(self) -> None:
        url = self.url_base + ep.PATH_TOKEN
        body = {
            "grant_type": "client_credentials",
            "appkey": self.app_key,
            "appsecret": self.app_secret,
        }
        res = self._session.post(url, json=body, timeout=10)
        res.raise_for_status()
        data = res.json()
        self._access_token = data["access_token"]
        # 응답의 만료시각 우선, 없으면 expires_in(보통 86400s) 사용
        expires_in = int(data.get("expires_in", 86400))
        self._token_expires_at = dt.datetime.now(KST) + dt.timedelta(seconds=expires_in)
        self._token_file.write_text(json.dumps({
            "access_token": self._access_token,
            "expires_at": self._token_expires_at.isoformat(),
        }))
        logger.info("신규 토큰 발급 (만료 %s)", self._token_expires_at.strftime("%m-%d %H:%M"))

    def _hashkey(self, body: dict) -> str:
        url = self.url_base + ep.PATH_HASHKEY
        headers = {
            "content-type": "application/json",
            "appkey": self.app_key,
            "appsecret": self.app_secret,
        }
        res = self._session.post(url, headers=headers, json=body, timeout=10)
        res.raise_for_status()
        return res.json()["HASH"]

    def _headers(self, tr_id: str, extra: dict | None = None) -> dict:
        self._ensure_token()
        h = {
            "content-type": "application/json; charset=utf-8",
            "authorization": f"Bearer {self._access_token}",
            "appkey": self.app_key,
            "appsecret": self.app_secret,
            "tr_id": tr_id,
            "custtype": "P",
        }
        if extra:
            h.update(extra)
        return h

    # ─────────────────── 공통 요청(백오프) ───────────────────

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_call
        if elapsed < self.call_sleep:
            time.sleep(self.call_sleep - elapsed)
        self._last_call = time.monotonic()

    def _request(self, method: str, path: str, tr_id: str, *,
                 params: dict | None = None, body: dict | None = None,
                 hashkey: bool = False, max_retries: int = 6) -> dict:
        url = self.url_base + path
        last_err: Exception | None = None
        for attempt in range(max_retries):
            self._throttle()
            try:
                extra = {"hashkey": self._hashkey(body)} if (hashkey and body) else None
                headers = self._headers(tr_id, extra)
                if method == "GET":
                    res = self._session.get(url, headers=headers, params=params, timeout=10)
                else:
                    res = self._session.post(url, headers=headers, json=body, timeout=10)

                if res.status_code in (429, 500, 502, 503):
                    raise requests.HTTPError(f"HTTP {res.status_code}")
                res.raise_for_status()
                data = res.json()

                rt_cd = data.get("rt_cd")
                if rt_cd is not None and rt_cd != "0":
                    msg = data.get("msg1", "")
                    msg_cd = data.get("msg_cd", "")
                    # 유량 초과는 잠시 후 재시도
                    if "초당" in msg or msg_cd in ("EGW00201", "EGW00133"):
                        raise requests.HTTPError(f"rate-limit: {msg}")
                    raise KISApiError(f"[{msg_cd}] {msg}")
                return data
            except KISApiError:
                raise  # 비즈니스 오류는 즉시 전파
            except Exception as e:  # noqa: BLE001
                last_err = e
                wait = min(0.5 * (2 ** attempt), 8.0)  # 상한 8초(과긴 대기 방지)
                logger.warning("요청 실패(%s) 재시도 %d/%d, %.1fs 대기: %s",
                               path.split("/")[-1], attempt + 1, max_retries, wait, e)
                time.sleep(wait)
        raise RuntimeError(f"요청 실패(재시도 소진): {path}: {last_err}")

    def _get(self, path, tr_id, params=None):
        return self._request("GET", path, tr_id, params=params)

    # ─────────────────── 시세 조회 (읽기 전용) ───────────────────

    def get_current_price(self, code: str) -> dict:
        """현재가 + 당일 OHLC 등 핵심 시세."""
        data = self._get(ep.PATH_PRICE, ep.TR_PRICE,
                         {"fid_cond_mrkt_div_code": ep.MRKT_STOCK, "fid_input_iscd": code})
        o = data["output"]
        return {
            "code": code,
            "name": o.get("bstp_kor_isnm", ""),
            "price": int(o["stck_prpr"]),
            "open": int(o.get("stck_oprc", 0)),
            "high": int(o.get("stck_hgpr", 0)),
            "low": int(o.get("stck_lwpr", 0)),
            "change_rate": float(o.get("prdy_ctrt", 0)),
            "volume": int(o.get("acml_vol", 0)),
            "value": int(o.get("acml_tr_pbmn", 0)),  # 누적 거래대금
            "market_cap": int(o.get("hts_avls", 0)),
        }

    def get_daily_chart(self, code: str, start: str, end: str,
                        adjusted: bool = True, market: str = ep.MRKT_STOCK) -> list[dict]:
        """기간별 일봉 한 윈도우 조회(최신→과거, 한 번에 ~100건).
        start/end: 'YYYYMMDD'. 반환은 날짜 오름차순 OHLCV.
        여러 해 수집은 data.history 에서 윈도우를 이동하며 호출.
        """
        data = self._get(ep.PATH_DAILY_CHART, ep.TR_DAILY_CHART, {
            "fid_cond_mrkt_div_code": market,
            "fid_input_iscd": code,
            "fid_input_date_1": start,
            "fid_input_date_2": end,
            "fid_period_div_code": "D",
            "fid_org_adj_prc": "0" if adjusted else "1",  # 0=수정주가, 1=원주가
        })
        rows = data.get("output2") or []
        out = []
        for r in rows:
            if not r.get("stck_bsop_date"):
                continue
            out.append({
                "date": r["stck_bsop_date"],
                "open": int(r["stck_oprc"]),
                "high": int(r["stck_hgpr"]),
                "low": int(r["stck_lwpr"]),
                "close": int(r["stck_clpr"]),
                "volume": int(r.get("acml_vol", 0)),
            })
        out.sort(key=lambda x: x["date"])
        return out

    def get_investor_trend(self, code: str) -> list[dict]:
        """종목 일자별 투자자(외국인·기관) 매매동향. 최근일 우선 rows(best-effort)."""
        data = self._get(ep.PATH_INVESTOR, ep.TR_INVESTOR,
                         {"fid_cond_mrkt_div_code": ep.MRKT_STOCK, "fid_input_iscd": code})
        return data.get("output") or []

    def get_index_price(self, code: str = "0001") -> dict:
        """국내 업종/지수 현재가. 0001=코스피, 1001=코스닥."""
        data = self._get(ep.PATH_INDEX_PRICE, ep.TR_INDEX_PRICE,
                         {"fid_cond_mrkt_div_code": ep.MRKT_INDEX, "fid_input_iscd": code})
        o = data["output"]
        return {
            "code": code,
            "value": float(o["bstp_nmix_prpr"]),
            "change_rate": float(o.get("bstp_nmix_prdy_ctrt", 0)),
        }

    def get_index_daily(self, code: str, start: str, end: str) -> list[dict]:
        """업종/지수 일자별. (일부 환경 미지원 가능 → 실패 시 ETF 일봉으로 대체)"""
        data = self._get(ep.PATH_INDEX_DAILY, ep.TR_INDEX_DAILY, {
            "fid_cond_mrkt_div_code": ep.MRKT_INDEX,
            "fid_input_iscd": code,
            "fid_input_date_1": start,
            "fid_input_date_2": end,
            "fid_period_div_code": "D",
        })
        rows = data.get("output2") or []
        out = []
        for r in rows:
            if not r.get("stck_bsop_date"):
                continue
            out.append({
                "date": r["stck_bsop_date"],
                "close": float(r["bstp_nmix_prpr"]),
            })
        out.sort(key=lambda x: x["date"])
        return out

    # ─────────────────── 계좌 조회 (읽기 전용) ───────────────────

    def get_cash(self) -> int:
        """주문 가능 현금(원). 005930 기준 조회는 KIS 명세상 임의 종목이어도 cash는 동일."""
        data = self._get(ep.PATH_PSBL_ORDER, ep.tr_psbl_order(self.is_real), {
            "CANO": self.cano,
            "ACNT_PRDT_CD": self.acnt_prdt_cd,
            "PDNO": "005930",
            "ORD_UNPR": "0",
            "ORD_DVSN": "01",
            "CMA_EVLU_AMT_ICLD_YN": "N",
            "OVRS_ICLD_YN": "N",
        })
        return int(data["output"]["ord_psbl_cash"])

    def get_holdings(self) -> dict[str, dict]:
        """보유 종목 {code: {name, qty, avg_price, cur_price, pnl_rate}}."""
        data = self._balance_raw()
        result = {}
        for s in data.get("output1", []):
            qty = int(s.get("hldg_qty", 0))
            if qty > 0:
                result[s["pdno"]] = {
                    "name": s.get("prdt_name", ""),
                    "qty": qty,
                    "avg_price": float(s.get("pchs_avg_pric", 0)),
                    "cur_price": int(s.get("prpr", 0)),
                    "pnl_rate": float(s.get("evlu_pfls_rt", 0)),
                    "eval_amount": int(s.get("evlu_amt", 0)),
                }
        return result

    def get_balance_summary(self) -> dict:
        """총 평가 요약."""
        data = self._balance_raw()
        o2 = (data.get("output2") or [{}])[0]
        return {
            "total_eval": int(o2.get("tot_evlu_amt", 0)),       # 총평가금액
            "stock_eval": int(o2.get("scts_evlu_amt", 0)),      # 주식평가금액
            "cash": int(o2.get("dnca_tot_amt", 0)),             # 예수금
            "pnl": int(o2.get("evlu_pfls_smtl_amt", 0)),        # 평가손익합계
            "purchase_amount": int(o2.get("pchs_amt_smtl_amt", 0)),
        }

    def _balance_raw(self) -> dict:
        return self._get(ep.PATH_BALANCE, ep.tr_balance(self.is_real), {
            "CANO": self.cano,
            "ACNT_PRDT_CD": self.acnt_prdt_cd,
            "AFHR_FLPR_YN": "N",
            "OFL_YN": "",
            "INQR_DVSN": "02",
            "UNPR_DVSN": "01",
            "FUND_STTL_ICLD_YN": "N",
            "FNCG_AMT_AUTO_RDPT_YN": "N",
            "PRCS_DVSN": "01",
            "CTX_AREA_FK100": "",
            "CTX_AREA_NK100": "",
        })

    # ─────────────────── 주문 (안전장치: 기본 차단) ───────────────────

    def _order_cash(self, code: str, qty: int, price: int, side: str,
                    order_type: str) -> dict:
        if not self.enable_orders:
            raise PermissionError(
                "주문이 비활성화됨(enable_orders=False). 실거래 단계에서만 활성화하세요."
            )
        ord_dvsn = "00" if order_type == "limit" else "01"  # 00 지정가 / 01 시장가
        tr_id = ep.tr_buy(self.is_real) if side == "buy" else ep.tr_sell(self.is_real)
        body = {
            "CANO": self.cano,
            "ACNT_PRDT_CD": self.acnt_prdt_cd,
            "PDNO": code,
            "ORD_DVSN": ord_dvsn,
            "ORD_QTY": str(qty),
            "ORD_UNPR": str(price if order_type == "limit" else 0),
        }
        data = self._request("POST", ep.PATH_ORDER_CASH, tr_id, body=body, hashkey=True)
        logger.info("[주문성공] %s %s %d주 @%s", side, code, qty, price)
        return data

    def buy(self, code: str, qty: int, price: int = 0, order_type: str = "limit") -> dict:
        return self._order_cash(code, qty, price, "buy", order_type)

    def sell(self, code: str, qty: int, price: int = 0, order_type: str = "limit") -> dict:
        return self._order_cash(code, qty, price, "sell", order_type)
