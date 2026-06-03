from src.data.flows import summarize_flows


def test_summarize_flows_sums_recent():
    rows = [
        {"stck_bsop_date": "20260604", "frgn_ntby_qty": "1000", "orgn_ntby_qty": "-200"},
        {"stck_bsop_date": "20260603", "frgn_ntby_qty": "500", "orgn_ntby_qty": "300"},
        {"stck_bsop_date": "20260602", "frgn_ntby_qty": "-100", "orgn_ntby_qty": "100"},
    ]
    s = summarize_flows(rows, days=2)
    assert s["foreign_net"] == 1500          # 최근 2일 외국인 합 (1000+500)
    assert s["inst_net"] == 100              # 최근 2일 기관 합 (-200+300)
    assert s["foreign_trend"] == "buy"


def test_summarize_flows_empty():
    assert summarize_flows([], days=5) == {"foreign_net": 0, "inst_net": 0, "foreign_trend": "flat"}
