"""Breeze API client - wraps ICICIdirect Breeze REST with checksum auth.
Docs: https://api.icicidirect.com/breezeapi/documents/index.html
Auth flow:
  1. GET https://api.icicidirect.com/apiuser/login?api_key=<APPKEY> (browser)
  2. After login, redirect URL contains ?API_Session=<api_session>
  3. customerdetails {SessionToken: api_session, AppKey} -> Success.session_token
  4. All further calls sign: SHA256(timestamp + json_payload + secret_key)
"""
import hashlib
import json
from datetime import datetime, timezone
import httpx

BASE = "https://api.icicidirect.com/breezeapi/api/v1"


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()[:19] + ".000Z"


def dumps_canonical(obj: dict) -> str:
    return json.dumps(obj, separators=(",", ":"))


class BreezeError(Exception):
    pass


class BreezeClient:
    def __init__(self, app_key: str, secret_key: str, session_token: str = ""):
        self.app_key = app_key
        self.secret_key = secret_key
        self.session_token = session_token
        self._http = httpx.Client(timeout=20.0)

    @staticmethod
    def login_url(app_key: str) -> str:
        from urllib.parse import quote
        return "https://api.icicidirect.com/apiuser/login?api_key=" + quote(app_key, safe="")

    def exchange_session(self, api_session: str) -> str:
        url = BASE + "/customerdetails"
        payload = {"SessionToken": api_session, "AppKey": self.app_key}
        body = dumps_canonical(payload)
        r = self._http.request("GET", url, headers={"Content-Type": "application/json"}, content=body.encode())
        data = r.json()
        if r.status_code != 200 or not data.get("Success"):
            raise BreezeError("customerdetails failed: %s %s" % (r.status_code, r.text[:500]))
        self.session_token = data["Success"]["session_token"]
        return self.session_token

    def _signed(self, method: str, path: str, payload: dict):
        if not self.session_token:
            raise BreezeError("no session_token - call exchange_session() first")
        body = dumps_canonical(payload)
        ts = utc_timestamp()
        checksum = hashlib.sha256((ts + body + self.secret_key).encode("utf-8")).hexdigest()
        headers = {
            "Content-Type": "application/json",
            "X-Checksum": "token " + checksum,
            "X-Timestamp": ts,
            "X-AppKey": self.app_key,
            "X-SessionToken": self.session_token,
        }
        url = BASE + path
        r = self._http.request(method, url, headers=headers, content=body.encode())
        try:
            data = r.json()
        except Exception:
            raise BreezeError("Breeze non-JSON %s: %s" % (r.status_code, r.text[:500]))
        if r.status_code != 200 or data.get("Error"):
            raise BreezeError("Breeze %s error %s: %s" % (path, r.status_code, str(data.get("Error"))[:800]))
        return data.get("Success")

    def get_funds(self):
        return self._signed("GET", "/funds", {})

    def get_demat_holdings(self):
        return self._signed("GET", "/dematholdings", {})

    def get_portfolio_holdings(self, exchange_code="NSE", stock_code="", portfolio_type=""):
        return self._signed("GET", "/portfolioholdings", {
            "exchange_code": exchange_code, "stock_code": stock_code, "portfolio_type": portfolio_type})

    def get_positions(self):
        return self._signed("GET", "/portfoliopositions", {})

    def get_option_chain(self, stock_code, exchange_code="NFO", expiry_date="", product_type="options", right="", strike_price=""):
        return self._signed("GET", "/optionchain", {
            "stock_code": stock_code, "exchange_code": exchange_code,
            "expiry_date": expiry_date, "product_type": product_type,
            "right": right, "strike_price": strike_price})

    def get_quotes(self, stock_code, exchange_code="NFO", expiry_date="", product_type="options", right="call", strike_price="0"):
        return self._signed("GET", "/quotes", {
            "stock_code": stock_code, "exchange_code": exchange_code,
            "expiry_date": expiry_date, "product_type": product_type,
            "right": right, "strike_price": strike_price})

    def get_trades(self, from_date, to_date, exchange_code="NSE", product_type="", action="", stock_code=""):
        return self._signed("GET", "/trades", {
            "from_date": from_date, "to_date": to_date, "exchange_code": exchange_code,
            "product_type": product_type, "action": action, "stock_code": stock_code})

    def order_list(self, exchange_code, from_date, to_date):
        return self._signed("GET", "/order", {
            "exchange_code": exchange_code, "from_date": from_date, "to_date": to_date})

    def order_detail(self, exchange_code, order_id):
        return self._signed("GET", "/order", {"exchange_code": exchange_code, "order_id": order_id})

    def place_order(self, stock_code, exchange_code="NFO", product="options",
                    action="buy", order_type="limit", quantity="", price="",
                    validity="day", stoploss="", validity_date="", disclosed_quantity="0",
                    expiry_date="", right="call", strike_price="", user_remark=""):
        if order_type.lower() not in ("limit", "stoploss"):
            raise BreezeError("Breeze forbids market orders via API - use limit/stoploss only")
        if not quantity or not price:
            raise BreezeError("quantity and price are required")
        clean_remark = (user_remark or "").replace(" ", "").replace("_", "")[:20]
        payload = {
            "stock_code": stock_code, "exchange_code": exchange_code, "product": product,
            "action": action, "order_type": order_type, "quantity": str(quantity),
            "price": str(price), "validity": validity, "stoploss": stoploss or "",
            "validity_date": validity_date or "", "disclosed_quantity": str(disclosed_quantity or "0"),
            "expiry_date": expiry_date, "right": right, "strike_price": str(strike_price),
            "user_remark": clean_remark,
        }
        return self._signed("POST", "/order", payload)

    def cancel_order(self, exchange_code, order_id):
        return self._signed("DELETE", "/order", {"exchange_code": exchange_code, "order_id": order_id})

    def modify_order(self, exchange_code, order_id, patch=None):
        body = {"exchange_code": exchange_code, "order_id": order_id}
        for k, v in (patch or {}).items():
            if v not in (None, ""):
                body[k] = v
        return self._signed("PUT", "/order", body)

    def squareoff(self, **kwargs):
        return self._signed("POST", "/squareoff", kwargs)
