import sys, datetime as dt, logging
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.kis.client import KISClient, load_config
from src.data.history import build_price_panel
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
cfg = load_config("config")
start = sys.argv[1] if len(sys.argv) > 1 else "20180101"
end = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y%m%d")
codes = [u["code"] for u in cfg["universe"]]
client = KISClient(cfg["secrets"], enable_orders=False)
build_price_panel(client, codes, start, end)
print("FETCH DONE")
