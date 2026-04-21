"""
한국투자증권 Open API 클라이언트
- 인증, 시세 조회, 주문, 계좌 조회를 하나의 클래스로 통합
- API 요청 자동 재시도 (지수 백오프)
- 레이트 리미팅 (초당 호출 제한)
"""

import time
import datetime
import requests
import logging

logger = logging.getLogger(__name__)

# ─────────────────── 레이트 리미터 ───────────────────

class RateLimiter:
    """간단한 토큰 버킷 레이트 리미터"""

    def __init__(self, max_calls: int = 4, period: float = 1.0):
        """
        Args:
            max_calls: period 동안 허용되는 최대 호출 수
            period: 측정 기간 (초)
        """
        self.max_calls = max_calls
        self.period = period
        self._timestamps: list[float] = []

    def wait(self):
        """필요 시 대기하여 레이트 제한 준수"""
        now = time.monotonic()
        # 만료된 타임스탬프 제거
        self._timestamps = [t for t in self._timestamps if now - t < self.period]
        if len(self._timestamps) >= self.max_calls:
            sleep_time = self.period - (now - self._timestamps[0])
            if sleep_time > 0:
                time.sleep(sleep_time)
        self._timestamps.append(time.monotonic())


class KoreaInvestClient:
    """한국투자증권 Open API 통합 클라이언트"""

    def __init__(self, config: dict):
        self.app_key = config["APP_KEY"]
        self.app_secret = config["APP_SECRET"]
        self.cano = config["CANO"]
        self.acnt_prdt_cd = config["ACNT_PRDT_CD"]
        self.url_base = config["URL_BASE"]
        self.access_token = ""
        self.token_expired_at = datetime.datetime.min
        self._rate_limiter = RateLimiter(max_calls=4, period=1.0)
        self._stock_name_cache: dict[str, str] = {}  # 종목코드 → 종목명 캐시

    # ─────────────────── 공통: 재시도 + 레이트 리밋 ───────────────────

    def _request_with_retry(self, method: str, url: str, *,
                            headers: dict = None, params: dict = None,
                            json_data: dict = None,
                            max_retries: int = 3) -> requests.Response:
        """API 요청을 재시도 로직과 함께 실행.

        Args:
            method: "GET" 또는 "POST"
            url: 요청 URL
            headers: 요청 헤더
            params: 쿼리 파라미터 (GET)
            json_data: JSON 바디 (POST)
            max_retries: 최대 재시도 횟수

        Returns:
            requests.Response 객체
        """
        last_error = None
        for attempt in range(max_retries):
            try:
                self._rate_limiter.wait()
                if method == "GET":
                    res = requests.get(url, headers=headers, params=params, timeout=10)
                else:
                    res = requests.post(url, headers=headers, json=json_data, timeout=10)
                res.raise_for_status()
                return res
            except (requests.exceptions.ConnectionError,
                    requests.exceptions.Timeout,
                    requests.exceptions.HTTPError) as e:
                last_error = e
                wait_sec = 2 ** attempt  # 1, 2, 4초
                logger.warning(
                    "[API] 요청 실패 (시도 %d/%d), %d초 후 재시도: %s",
                    attempt + 1, max_retries, wait_sec, e
                )
                time.sleep(wait_sec)
        raise last_error

    # ─────────────────── 인증 ───────────────────

    def _ensure_token(self):
        """토큰이 없거나 만료되었으면 자동 갱신"""
        if datetime.datetime.now() >= self.token_expired_at:
            self._get_access_token()

    def _get_access_token(self):
        """OAuth 토큰 발급"""
        url = f"{self.url_base}/oauth2/tokenP"
        body = {
            "grant_type": "client_credentials",
            "appkey": self.app_key,
            "appsecret": self.app_secret,
        }
        res = self._request_with_retry("POST", url, json_data=body)
        data = res.json()
        self.access_token = data["access_token"]
        # 토큰 유효기간: 발급 후 약 24시간이지만 안전하게 12시간으로 설정
        self.token_expired_at = datetime.datetime.now() + datetime.timedelta(hours=12)
        logger.info("토큰 발급 완료 (만료: %s)", self.token_expired_at.strftime("%H:%M:%S"))

    def _hashkey(self, data: dict) -> str:
        """요청 데이터 암호화"""
        url = f"{self.url_base}/uapi/hashkey"
        headers = {
            "content-Type": "application/json",
            "appKey": self.app_key,
            "appSecret": self.app_secret,
        }
        res = self._request_with_retry("POST", url, headers=headers, json_data=data)
        return res.json()["HASH"]

    def _headers(self, tr_id: str) -> dict:
        """공통 헤더 생성"""
        self._ensure_token()
        return {
            "Content-Type": "application/json",
            "authorization": f"Bearer {self.access_token}",
            "appKey": self.app_key,
            "appSecret": self.app_secret,
            "tr_id": tr_id,
            "custtype": "P",
        }

    # ─────────────────── 시세 조회 ───────────────────

    def get_stock_name(self, code: str) -> str:
        """종목명 조회 (캐시 우선, 없으면 API 조회)"""
        if code in self._stock_name_cache:
            return self._stock_name_cache[code]
        try:
            url = f"{self.url_base}/uapi/domestic-stock/v1/quotations/inquire-price"
            headers = self._headers("FHKST01010100")
            params = {"fid_cond_mrkt_div_code": "J", "fid_input_iscd": code}
            res = self._request_with_retry("GET", url, headers=headers, params=params)
            name = res.json()["output"].get("hts_kor_isnm", code)
            self._stock_name_cache[code] = name
            return name
        except Exception:
            return code

    def get_current_price(self, code: str) -> int:
        """현재가 조회"""
        url = f"{self.url_base}/uapi/domestic-stock/v1/quotations/inquire-price"
        headers = self._headers("FHKST01010100")
        params = {"fid_cond_mrkt_div_code": "J", "fid_input_iscd": code}
        res = self._request_with_retry("GET", url, headers=headers, params=params)
        output = res.json()["output"]
        # 종목명 캐시에 자동 저장
        if "hts_kor_isnm" in output and code not in self._stock_name_cache:
            self._stock_name_cache[code] = output["hts_kor_isnm"]
        return int(output["stck_prpr"])

    def _get_realtime_quote(self, code: str) -> dict:
        """실시간 시세 통합 조회 (현재가, 거래량, 시가를 1회 API 호출로)"""
        url = f"{self.url_base}/uapi/domestic-stock/v1/quotations/inquire-price"
        headers = self._headers("FHKST01010100")
        params = {"fid_cond_mrkt_div_code": "J", "fid_input_iscd": code}
        res = self._request_with_retry("GET", url, headers=headers, params=params)
        output = res.json()["output"]
        # 종목명 캐시에 자동 저장
        if "hts_kor_isnm" in output and code not in self._stock_name_cache:
            self._stock_name_cache[code] = output["hts_kor_isnm"]
        return {
            "current_price": int(output["stck_prpr"]),
            "current_volume": int(output["acml_vol"]),
            "today_open": int(output["stck_oprc"]),
            "today_high": int(output["stck_hgpr"]),
            "today_low": int(output["stck_lwpr"]),
        }

    def get_daily_price(self, code: str) -> list[dict]:
        """일봉 데이터 조회 (최근 30일)"""
        url = f"{self.url_base}/uapi/domestic-stock/v1/quotations/inquire-daily-price"
        headers = self._headers("FHKST01010400")
        params = {
            "fid_cond_mrkt_div_code": "J",
            "fid_input_iscd": code,
            "fid_org_adj_prc": "1",
            "fid_period_div_code": "D",
        }
        res = self._request_with_retry("GET", url, headers=headers, params=params)
        return res.json()["output"]

    def get_target_price(self, code: str, k: float = 0.5) -> float:
        """변동성 돌파 전략 목표가 계산
        목표가 = 오늘 시가 + (전일 고가 - 전일 저가) × K
        """
        data = self.get_daily_price(code)
        today_open = int(data[0]["stck_oprc"])      # 오늘 시가
        prev_high = int(data[1]["stck_hgpr"])        # 전일 고가
        prev_low = int(data[1]["stck_lwpr"])          # 전일 저가
        target = today_open + (prev_high - prev_low) * k
        return target

    def get_market_data(self, code: str) -> dict:
        """종목의 시장 데이터를 한 번에 조회 (실시간 + 일봉 결합).

        실시간 데이터(현재가, 거래량, 시가)는 inquire-price API에서,
        과거 데이터(전일 고가/저가/거래량, MA5)는 일봉 API에서 가져옵니다.
        """
        # 1. 실시간 현재가/거래량/시가 (정확한 장중 데이터)
        quote = self._get_realtime_quote(code)

        # 2. 일봉 데이터 (MA5, 전일 정보)
        daily = self.get_daily_price(code)
        prev = daily[1]

        # 5일 이동평균 계산
        ma5_prices = [int(d["stck_clpr"]) for d in daily[:5]]
        ma5 = sum(ma5_prices) / len(ma5_prices) if ma5_prices else 0

        return {
            "today_open": quote["today_open"],
            "current_price": quote["current_price"],
            "current_volume": quote["current_volume"],
            "prev_volume": int(prev["acml_vol"]),
            "prev_high": int(prev["stck_hgpr"]),
            "prev_low": int(prev["stck_lwpr"]),
            "ma5": ma5,
        }

    # ─────────────────── 주문 ───────────────────

    def buy(self, code: str, qty: int) -> bool:
        """시장가 매수 (신규 TR: TTTC0012U)"""
        url = f"{self.url_base}/uapi/domestic-stock/v1/trading/order-cash"
        data = {
            "CANO": self.cano,
            "ACNT_PRDT_CD": self.acnt_prdt_cd,
            "PDNO": code,
            "ORD_DVSN": "01",
            "ORD_QTY": str(qty),
            "ORD_UNPR": "0",
            "ORD_SVR_DVSN_CD": "0",
        }
        headers = self._headers("TTTC0012U")
        headers["hashkey"] = self._hashkey(data)
        res = self._request_with_retry("POST", url, headers=headers, json_data=data)
        result = res.json()
        if result["rt_cd"] == "0":
            logger.info("[매수 성공] %s %d주", code, qty)
            return True
        else:
            logger.warning("[매수 실패] %s: %s", code, result.get("msg1", ""))
            return False

    def sell(self, code: str, qty: int) -> bool:
        """시장가 매도 (신규 TR: TTTC0011U)"""
        url = f"{self.url_base}/uapi/domestic-stock/v1/trading/order-cash"
        data = {
            "CANO": self.cano,
            "ACNT_PRDT_CD": self.acnt_prdt_cd,
            "PDNO": code,
            "ORD_DVSN": "01",
            "ORD_QTY": str(qty),
            "ORD_UNPR": "0",
            "ORD_SVR_DVSN_CD": "0",
        }
        headers = self._headers("TTTC0011U")
        headers["hashkey"] = self._hashkey(data)
        res = self._request_with_retry("POST", url, headers=headers, json_data=data)
        result = res.json()
        if result["rt_cd"] == "0":
            logger.info("[매도 성공] %s %d주", code, qty)
            return True
        else:
            logger.warning("[매도 실패] %s: %s", code, result.get("msg1", ""))
            return False

    # ─────────────────── 계좌 조회 ───────────────────

    def get_balance(self) -> int:
        """주문 가능 현금 잔고 조회"""
        url = f"{self.url_base}/uapi/domestic-stock/v1/trading/inquire-psbl-order"
        headers = self._headers("TTTC8908R")
        params = {
            "CANO": self.cano,
            "ACNT_PRDT_CD": self.acnt_prdt_cd,
            "PDNO": "005930",
            "ORD_UNPR": "65500",
            "ORD_DVSN": "01",
            "CMA_EVLU_AMT_ICLD_YN": "Y",
            "OVRS_ICLD_YN": "Y",
        }
        res = self._request_with_retry("GET", url, headers=headers, params=params)
        return int(res.json()["output"]["ord_psbl_cash"])

    def get_stock_balance(self) -> dict[str, dict]:
        """보유 주식 조회 → {종목코드: {name, qty, buy_price, current_price, profit_rate}}"""
        url = f"{self.url_base}/uapi/domestic-stock/v1/trading/inquire-balance"
        headers = self._headers("TTTC8434R")
        params = {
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
        }
        res = self._request_with_retry("GET", url, headers=headers, params=params)

        result = {}
        for stock in res.json()["output1"]:
            qty = int(stock["hldg_qty"])
            if qty > 0:
                result[stock["pdno"]] = {
                    "name": stock["prdt_name"],
                    "qty": qty,
                    "buy_price": int(float(stock.get("pchs_avg_pric", 0))),
                    "current_price": int(float(stock.get("prpr", 0))),
                    "profit_rate": float(stock.get("evlu_pfls_rt", 0)),
                }
        return result

    def get_total_evaluation(self) -> dict:
        """총 평가 정보"""
        url = f"{self.url_base}/uapi/domestic-stock/v1/trading/inquire-balance"
        headers = self._headers("TTTC8434R")
        params = {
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
        }
        res = self._request_with_retry("GET", url, headers=headers, params=params)
        ev = res.json()["output2"][0]
        return {
            "stock_eval": int(ev.get("scts_evlu_amt", 0)),
            "profit_loss": int(ev.get("evlu_pfls_smtl_amt", 0)),
            "total_eval": int(ev.get("tot_evlu_amt", 0)),
        }

    def get_daily_orders(self) -> list[dict]:
        """당일 체결 내역 조회 (실제 체결가, 수수료, 세금 포함)

        Returns:
            [{code, name, side, qty, price, amount, fee, tax, time}, ...]
        """
        url = f"{self.url_base}/uapi/domestic-stock/v1/trading/inquire-daily-ccld"
        today = datetime.datetime.now().strftime("%Y%m%d")
        headers = self._headers("TTTC0081R")
        params = {
            "CANO": self.cano,
            "ACNT_PRDT_CD": self.acnt_prdt_cd,
            "INQR_STRT_DT": today,
            "INQR_END_DT": today,
            "SLL_BUY_DVSN_CD": "00",  # 전체
            "INQR_DVSN": "00",        # 역순
            "PDNO": "",
            "CCLD_DVSN": "01",        # 체결만
            "ORD_GNO_BRNO": "",
            "ODNO": "",
            "INQR_DVSN_3": "00",      # 전체
            "INQR_DVSN_1": "",
            "CTX_AREA_FK100": "",
            "CTX_AREA_NK100": "",
        }
        try:
            res = self._request_with_retry("GET", url, headers=headers, params=params)
            result = []
            for item in res.json().get("output1", []):
                qty = int(item.get("tot_ccld_qty", 0))
                if qty <= 0:
                    continue
                code = item.get("pdno", "")
                name = item.get("prdt_name", code)
                # 종목명 캐시 저장
                if name and code not in self._stock_name_cache:
                    self._stock_name_cache[code] = name
                result.append({
                    "code": code,
                    "name": name,
                    "side": "매수" if item.get("sll_buy_dvsn_cd") == "02" else "매도",
                    "qty": qty,
                    "price": int(float(item.get("avg_prvs", 0))),   # 평균 체결가
                    "amount": int(float(item.get("tot_ccld_amt", 0))),  # 총 체결금액
                    "time": item.get("ord_tmd", ""),
                })
            return result
        except Exception as e:
            logger.error("[API] 체결 내역 조회 실패: %s", e)
            return []

    # ── v4.2 신규 API ──

    def get_asking_price(self, code: str) -> dict:
        """호가 잔량 조회 (매수/매도 호가 및 잔량)

        Returns:
            {bid1_price, bid1_qty, ask1_price, ask1_qty,
             total_bid_qty, total_ask_qty, spread_rate, bid_ask_ratio}
        """
        url = f"{self.url_base}/uapi/domestic-stock/v1/quotations/inquire-asking-price-exp-ccn"
        headers = self._headers("FHKST01010200")
        params = {
            "FID_COND_MRKT_DIV_CODE": "J",
            "FID_INPUT_ISCD": code,
        }
        try:
            res = self._request_with_retry("GET", url, headers=headers, params=params)
            data = res.json().get("output1", {})

            bid1 = int(data.get("bidp1", 0))   # 매수 1호가
            ask1 = int(data.get("askp1", 0))   # 매도 1호가
            bid1_qty = int(data.get("bidp_rsqn1", 0))
            ask1_qty = int(data.get("askp_rsqn1", 0))
            total_bid = int(data.get("total_bidp_rsqn", 0))
            total_ask = int(data.get("total_askp_rsqn", 0))

            spread_rate = (ask1 - bid1) / bid1 if bid1 > 0 else 999
            bid_ask_ratio = total_bid / total_ask if total_ask > 0 else 0

            return {
                "bid1_price": bid1, "bid1_qty": bid1_qty,
                "ask1_price": ask1, "ask1_qty": ask1_qty,
                "total_bid_qty": total_bid, "total_ask_qty": total_ask,
                "spread_rate": round(spread_rate, 4),
                "bid_ask_ratio": round(bid_ask_ratio, 2),
            }
        except Exception as e:
            logger.error("[API] 호가 조회 실패 %s: %s", code, e)
            return {}

    def get_buyable_qty(self, code: str, price: int) -> int:
        """매수가능수량 조회 (매수 전 사전 검증용)

        Returns:
            미수 없는 매수가능수량 (0이면 매수 불가)
        """
        url = f"{self.url_base}/uapi/domestic-stock/v1/trading/inquire-psbl-order"
        headers = self._headers("TTTC8908R")
        params = {
            "CANO": self.cano,
            "ACNT_PRDT_CD": self.acnt_prdt_cd,
            "PDNO": code,
            "ORD_UNPR": str(price),
            "ORD_DVSN": "01",              # 시장가
            "CMA_EVLU_AMT_ICLD_YN": "N",
            "OVRS_ICLD_YN": "N",
        }
        try:
            res = self._request_with_retry("GET", url, headers=headers, params=params)
            data = res.json().get("output", {})
            qty = int(data.get("nrcvb_buy_qty", 0))  # 미수없는 매수수량
            return qty
        except Exception as e:
            logger.warning("[API] 매수가능수량 조회 실패 %s: %s", code, e)
            return -1  # -1이면 조회 실패 → 기존 로직 fallback

    def get_realized_pnl(self) -> dict:
        """당일 실현 손익 조회 (수수료/세금 차감 후)

        Returns:
            {realized_pnl, total_fee, total_tax, sell_amount, buy_amount}
        """
        url = f"{self.url_base}/uapi/domestic-stock/v1/trading/inquire-balance-rlz-pl"
        headers = self._headers("TTTC8494R")
        params = {
            "CANO": self.cano,
            "ACNT_PRDT_CD": self.acnt_prdt_cd,
            "AFHR_FLPR_YN": "N",
            "OFL_YN": "",
            "INQR_DVSN": "00",
            "UNPR_DVSN": "01",
            "FUND_STTL_ICLD_YN": "N",
            "FNCG_AMT_AUTO_RDPT_YN": "N",
            "PRCS_DVSN": "00",
            "COST_ICLD_YN": "Y",
            "CTX_AREA_FK100": "",
            "CTX_AREA_NK100": "",
        }
        try:
            res = self._request_with_retry("GET", url, headers=headers, params=params)
            items = res.json().get("output1", [])
            realized_pnl = 0
            total_fee = 0
            total_tax = 0
            sell_amount = 0
            buy_amount = 0
            for item in items:
                qty = int(item.get("bfdy_sll_qty", 0))
                if qty <= 0:
                    continue
                realized_pnl += int(item.get("rlzt_pfls", 0))
                sell_amount += int(float(item.get("sll_amt", 0)))
                buy_amount += int(float(item.get("pchs_amt", 0)))
            # output2 합계
            summary = res.json().get("output2", [{}])
            if summary:
                s = summary[0] if isinstance(summary, list) else summary
                realized_pnl = int(s.get("rlzt_pfls_smtl_amt", realized_pnl))
            return {
                "realized_pnl": realized_pnl,
                "sell_amount": sell_amount,
                "buy_amount": buy_amount,
            }
        except Exception as e:
            logger.warning("[API] 실현 손익 조회 실패: %s", e)
            return {}

    def get_kospi_index(self) -> dict:
        """KOSPI 지수 현재가 조회

        Returns:
            {index, change, change_rate, volume}
        """
        url = f"{self.url_base}/uapi/domestic-stock/v1/quotations/inquire-index-price"
        headers = self._headers("FHPUP02100000")
        params = {
            "FID_COND_MRKT_DIV_CODE": "U",
            "FID_INPUT_ISCD": "0001",  # KOSPI
        }
        try:
            res = self._request_with_retry("GET", url, headers=headers, params=params)
            data = res.json().get("output", {})
            return {
                "index": float(data.get("bstp_nmix_prpr", 0)),
                "change": float(data.get("bstp_nmix_prdy_vrss", 0)),
                "change_rate": float(data.get("bstp_nmix_prdy_ctrt", 0)),
                "volume": int(data.get("acml_vol", 0)),
            }
        except Exception as e:
            logger.warning("[API] KOSPI 지수 조회 실패: %s", e)
            return {}
