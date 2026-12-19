"""FastAPI backend - keeps Breeze secret_key server-side.
Frontend (Cloudflare Pages) talks ONLY to this API, never to Breeze directly.
Run: uvicorn app.main:app --host 0.0.0.0 --port 8000
Env (see .env.example): BREEZE_APP_KEY, BREEZE_SECRET_KEY, BREEZE_SESSION_TOKEN, FRONTEND_ORIGIN
"""
import os
import time
from typing import Any, Dict, Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
from breeze_client import BreezeClient, BreezeError

load_dotenv()

APP_KEY = os.getenv("BREEZE_APP_KEY", "")
SECRET_KEY = os.getenv("BREEZE_SECRET_KEY", "")
SESSION_TOKEN = os.getenv("BREEZE_SESSION_TOKEN", "")
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "*")
CACHE_TTL = int(os.getenv("CACHE_TTL_SEC", "20"))

app = FastAPI(title="Breeze Options Backend", version="1.0.0")

if FRONTEND_ORIGIN == "*":
    origins = ["*"]
else:
    origins = [o.strip() for o in FRONTEND_ORIGIN.split(",")]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_client: Optional[BreezeClient] = None
_cache: Dict[str, Any] = {}


def client() -> BreezeClient:
    global _client
    if not APP_KEY or not SECRET_KEY:
        raise HTTPException(500, "Server missing BREEZE_APP_KEY / BREEZE_SECRET_KEY env")
    if _client is None:
        tok = SESSION_TOKEN or os.getenv("BREEZE_SESSION_TOKEN", "")
        _client = BreezeClient(APP_KEY, SECRET_KEY, tok)
    else:
        env_tok = os.getenv("BREEZE_SESSION_TOKEN", "")
        if env_tok and env_tok != _client.session_token:
            _client.session_token = env_tok
    return _client


def cached(key: str, fn):
    now = time.time()
    hit = _cache.get(key)
    if hit and hit[0] > now:
        return {"data": hit[1], "cached": True}
    val = fn()
    _cache[key] = (now + CACHE_TTL, val)
    return {"data": val, "cached": False}


@app.get("/health")
def health():
    has_session = False
    try:
        c = client()
        has_session = bool(c.session_token)
    except Exception:
        pass
    return {
        "ok": True,
        "has_session": has_session,
        "login_url": BreezeClient.login_url(APP_KEY) if APP_KEY else None,
    }


class ExchangeIn(BaseModel):
    api_session: str


@app.get("/api/login-url")
def login_url():
    if not APP_KEY:
        raise HTTPException(500, "BREEZE_APP_KEY not set")
    return {"login_url": BreezeClient.login_url(APP_KEY)}


@app.post("/api/session/exchange")
def exchange(inp: ExchangeIn):
    try:
        tok = client().exchange_session(inp.api_session.strip())
        os.environ["BREEZE_SESSION_TOKEN"] = tok
        global SESSION_TOKEN
        SESSION_TOKEN = tok
        return {
            "session_token": tok,
            "note": "Save as BREEZE_SESSION_TOKEN in .env. Session expires daily - re-login each trading day.",
        }
    except BreezeError as e:
        raise HTTPException(502, str(e))


@app.get("/api/funds")
def funds():
    try:
        return cached("funds", lambda: client().get_funds())
    except BreezeError as e:
        raise HTTPException(502, str(e))


@app.get("/api/positions")
def positions():
    try:
        return {"data": client().get_positions()}
    except BreezeError as e:
        raise HTTPException(502, str(e))


@app.get("/api/holdings")
def holdings():
    try:
        return {"data": client().get_portfolio_holdings()}
    except BreezeError as e:
        raise HTTPException(502, str(e))


class ChainIn(BaseModel):
    stock_code: str = "NIFTY"
    exchange_code: str = "NFO"
    expiry_date: str
    product_type: str = "options"


@app.post("/api/option-chain")
def option_chain(inp: ChainIn):
    try:
        key = "chain:%s:%s:%s" % (inp.stock_code, inp.expiry_date, inp.product_type)
        return cached(key, lambda: client().get_option_chain(
            inp.stock_code, inp.exchange_code, inp.expiry_date, inp.product_type))
    except BreezeError as e:
        raise HTTPException(502, str(e))


class QuoteIn(BaseModel):
    stock_code: str
    exchange_code: str = "NFO"
    expiry_date: str = ""
    product_type: str = "options"
    right: str = "call"
    strike_price: str = "0"


@app.post("/api/quotes")
def quotes(inp: QuoteIn):
    try:
        return {"data": client().get_quotes(**inp.model_dump())}
    except BreezeError as e:
        raise HTTPException(502, str(e))


class OrderIn(BaseModel):
    stock_code: str
    exchange_code: str = "NFO"
    product: str = "options"
    action: str = "buy"
    order_type: str = "limit"
    quantity: str = ""
    price: str = ""
    validity: str = "day"
    stoploss: str = ""
    expiry_date: str = ""
    right: str = "call"
    strike_price: str = ""
    disclosed_quantity: str = "0"
    user_remark: str = ""


@app.post("/api/orders")
def place(inp: OrderIn):
    if inp.order_type.lower() not in ("limit", "stoploss"):
        raise HTTPException(400, "Market orders are blocked by Breeze/SEBI - use limit or stoploss")
    try:
        return {"data": client().place_order(**inp.model_dump())}
    except BreezeError as e:
        raise HTTPException(502, str(e))


@app.get("/api/orders")
def list_orders(exchange_code: str = "NFO", from_date: str = "", to_date: str = ""):
    try:
        return {"data": client().order_list(exchange_code, from_date, to_date)}
    except BreezeError as e:
        raise HTTPException(502, str(e))


@app.delete("/api/orders")
def cancel(exchange_code: str = "NFO", order_id: str = ""):
    try:
        return {"data": client().cancel_order(exchange_code, order_id)}
    except BreezeError as e:
        raise HTTPException(502, str(e))


class SquareIn(BaseModel):
    exchange_code: str = "NFO"
    stock_code: str = ""
    quantity: str = ""
    price: str = ""
    action: str = "sell"
    product: str = "options"
    expiry_date: str = ""
    right: str = "call"
    strike_price: str = ""
    validity: str = "day"
    order_type: str = "limit"


@app.post("/api/squareoff")
def squareoff(inp: SquareIn):
    try:
        return {"data": client().squareoff(**inp.model_dump())}
    except BreezeError as e:
        raise HTTPException(502, str(e))


@app.get("/api/trades")
def trades(from_date: str, to_date: str, exchange_code: str = "NSE"):
    try:
        return {"data": client().get_trades(from_date, to_date, exchange_code)}
    except BreezeError as e:
        raise HTTPException(502, str(e))
