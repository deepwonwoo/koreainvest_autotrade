"""
KIS Open API 엔드포인트 · TR_ID 상수 모음.

실전(real)과 모의(vts)의 TR_ID가 다른 경우가 있어, URL_BASE로 환경을 판별해
적절한 TR_ID를 고른다. 정확한 값은 KIS 포털에서 대조한다.
  - 포털: https://apiportal.koreainvestment.com
  - GitHub: https://github.com/koreainvestment/open-trading-api
"""

# 시장 구분 코드
MRKT_STOCK = "J"   # 주식/ETF
MRKT_INDEX = "U"   # 업종/지수

# ── 경로(Path) ──
PATH_TOKEN = "/oauth2/tokenP"
PATH_HASHKEY = "/uapi/hashkey"
PATH_PRICE = "/uapi/domestic-stock/v1/quotations/inquire-price"
PATH_DAILY_CHART = "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice"
PATH_ASKING_PRICE = "/uapi/domestic-stock/v1/quotations/inquire-asking-price-exp-ccn"
PATH_INVESTOR = "/uapi/domestic-stock/v1/quotations/inquire-investor"
PATH_INDEX_PRICE = "/uapi/domestic-stock/v1/quotations/inquire-index-price"
PATH_INDEX_DAILY = "/uapi/domestic-stock/v1/quotations/inquire-index-daily-price"
PATH_BALANCE = "/uapi/domestic-stock/v1/trading/inquire-balance"
PATH_PSBL_ORDER = "/uapi/domestic-stock/v1/trading/inquire-psbl-order"
PATH_ORDER_CASH = "/uapi/domestic-stock/v1/trading/order-cash"
PATH_ORDER_RVSECNCL = "/uapi/domestic-stock/v1/trading/order-rvsecncl"

# ── 시세(조회) TR_ID : 실전/모의 동일 ──
TR_PRICE = "FHKST01010100"          # 주식현재가 시세
TR_DAILY_CHART = "FHKST03010100"    # 국내주식 기간별시세(일/주/월/년)
TR_ASKING_PRICE = "FHKST01010200"   # 호가/예상체결
TR_INVESTOR = "FHKST01010900"       # 주식현재가 투자자(외국인·기관 일자별 매매동향)
TR_INDEX_PRICE = "FHPUP02100000"    # 국내업종 현재지수
TR_INDEX_DAILY = "FHPUP02120000"    # 국내업종 일자별지수


def tr_balance(is_real: bool) -> str:
    """주식 잔고조회"""
    return "TTTC8434R" if is_real else "VTTC8434R"


def tr_psbl_order(is_real: bool) -> str:
    """매수가능조회"""
    return "TTTC8908R" if is_real else "VTTC8908R"


def tr_buy(is_real: bool) -> str:
    """현금 매수 주문"""
    return "TTTC0802U" if is_real else "VTTC0802U"


def tr_sell(is_real: bool) -> str:
    """현금 매도 주문"""
    return "TTTC0801U" if is_real else "VTTC0801U"
