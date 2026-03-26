"""
Flask 기반 실시간 웹 대시보드
"""
import os
import datetime
import yaml
from flask import Flask, render_template, jsonify
# Flask 앱이 부모 폴더의 API 모듈을 읽을 수 있도록 경로 추가
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from api.client import KoreaInvestClient

app = Flask(__name__)

# 전역 클라이언트 캐시
_client = None

def get_client():
    global _client
    if _client is None:
        try:
            config_path = os.path.join(os.path.dirname(__file__), '..', 'config.yaml')
            with open(config_path, encoding='UTF-8') as f:
                config = yaml.safe_load(f)
            _client = KoreaInvestClient(config)
        except Exception as e:
            app.logger.error("API Client 로드 실패: %s", e)
    return _client

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/status')
def get_status():
    """현재 계좌 및 프로그램 상태 반환"""
    client = get_client()
    if not client:
        return jsonify({"error": "API 설정 오류 (config.yaml 확인 요망)"}), 500
        
    try:
        # 내 계좌 잔고 및 주식 정보 조회
        ev = client.get_total_evaluation()
        cash = client.get_balance()
        stocks = client.get_stock_balance()
        
        # 목록 형태로 변환
        stock_list = []
        for code, info in stocks.items():
            stock_list.append({
                "code": code,
                "name": info["name"],
                "qty": info["qty"],
                "buy_price": info["buy_price"],
                "current_price": info["current_price"],
                "profit_rate": round(info["profit_rate"], 2)
            })
            
        data = {
            "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "total_eval": ev["total_eval"],
            "stock_eval": ev["stock_eval"],
            "profit_loss": ev["profit_loss"],
            "cash": cash,
            "stocks": stock_list
        }
        return jsonify(data)
    except Exception as e:
        app.logger.error("상태 조회 실패: %s", e)
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    # 대시보드 서버 실행 (포트 5000)
    app.run(host='0.0.0.0', port=5000, debug=False)
