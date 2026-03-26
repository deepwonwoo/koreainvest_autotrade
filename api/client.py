"""
한국투자증권 Open API 클라이언트
- 인증, 시세 조회, 주문, 계좌 조회를 하나의 클래스로 통합
"""
import json
import time
import datetime
import requests
import logging

logger = logging.getLogger(__name__)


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
        res = requests.post(url, json=body)
        res.raise_for_status()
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
        res = requests.post(url, headers=headers, json=data)
        res.raise_for_status()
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

    def get_current_price(self, code: str) -> int:
        """현재가 조회"""
        url = f"{self.url_base}/uapi/domestic-stock/v1/quotations/inquire-price"
        headers = self._headers("FHKST01010100")
        params = {"fid_cond_mrkt_div_code": "J", "fid_input_iscd": code}
        res = requests.get(url, headers=headers, params=params)
        res.raise_for_status()
        return int(res.json()["output"]["stck_prpr"])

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
        res = requests.get(url, headers=headers, params=params)
        res.raise_for_status()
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

    # ─────────────────── 주문 ───────────────────

    def buy(self, code: str, qty: int) -> bool:
        """시장가 매수"""
        url = f"{self.url_base}/uapi/domestic-stock/v1/trading/order-cash"
        data = {
            "CANO": self.cano,
            "ACNT_PRDT_CD": self.acnt_prdt_cd,
            "PDNO": code,
            "ORD_DVSN": "01",
            "ORD_QTY": str(qty),
            "ORD_UNPR": "0",
        }
        headers = self._headers("TTTC0802U")
        headers["hashkey"] = self._hashkey(data)
        res = requests.post(url, headers=headers, json=data)
        res.raise_for_status()
        result = res.json()
        if result["rt_cd"] == "0":
            logger.info("[매수 성공] %s %d주", code, qty)
            return True
        else:
            logger.warning("[매수 실패] %s: %s", code, result.get("msg1", ""))
            return False

    def sell(self, code: str, qty: int) -> bool:
        """시장가 매도"""
        url = f"{self.url_base}/uapi/domestic-stock/v1/trading/order-cash"
        data = {
            "CANO": self.cano,
            "ACNT_PRDT_CD": self.acnt_prdt_cd,
            "PDNO": code,
            "ORD_DVSN": "01",
            "ORD_QTY": str(qty),
            "ORD_UNPR": "0",
        }
        headers = self._headers("TTTC0801U")
        headers["hashkey"] = self._hashkey(data)
        res = requests.post(url, headers=headers, json=data)
        res.raise_for_status()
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
        res = requests.get(url, headers=headers, params=params)
        res.raise_for_status()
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
        res = requests.get(url, headers=headers, params=params)
        res.raise_for_status()

        result = {}
        for stock in res.json()["output1"]:
            qty = int(stock["hldg_qty"])
            if qty > 0:
                result[stock["pdno"]] = {
                    "name": stock["prdt_name"],
                    "qty": qty,
                    "buy_price": int(stock.get("pchs_avg_pric", 0)),
                    "current_price": int(stock.get("prpr", 0)),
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
        res = requests.get(url, headers=headers, params=params)
        res.raise_for_status()
        ev = res.json()["output2"][0]
        return {
            "stock_eval": int(ev.get("scts_evlu_amt", 0)),
            "profit_loss": int(ev.get("evlu_pfls_smtl_amt", 0)),
            "total_eval": int(ev.get("tot_evlu_amt", 0)),
        }
