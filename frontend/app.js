// Breeze Options frontend - talks ONLY to our Python backend, never to Breeze directly.
// Set backend URL below or via ?api=https://api.yourdomain.com
(function () {
  var qs = new URLSearchParams(location.search);
  var apiBase = qs.get("api") || localStorage.getItem("breeze_api_base") || "http://localhost:8000";
  var mockMode = qs.get("mock") !== "0" && localStorage.getItem("breeze_mock") !== "0";

  function el(id) { return document.getElementById(id); }
  function setApi(v) { apiBase = v.replace(/\/$/, ""); localStorage.setItem("breeze_api_base", apiBase); el("apiBaseEl").value = apiBase; }
  async function api(path, opts) {
    opts = opts || {};
    opts.headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    var r = await fetch(apiBase + path, opts);
    var t = await r.text();
    var j = null;
    try { j = JSON.parse(t); } catch (e) { j = { raw: t }; }
    if (!r.ok) throw new Error((j && j.detail) || t.slice(0, 400));
    return j;
  }

  // Mock chain for preview without keys
  function mockChain() {
    var spot = 24850, rows = [], strikes = [];
    for (var i = -8; i <= 8; i++) strikes.push(Math.round((spot + i * 50) / 50) * 50);
    strikes.forEach(function (k, idx) {
      var dist = Math.abs(k - spot);
      var call = Math.max(5, 220 - dist * 1.1 + (idx % 3) * 4);
      var put = Math.max(5, 200 - dist * 0.9 + (idx % 4) * 3);
      rows.push({ strike_price: k, call_ltp: call.toFixed(2), put_ltp: put.toFixed(2),
        call_oi: String(120000 + idx * 15000), put_oi: String(100000 + (16 - idx) * 14000),
        call_bid: (call - 1.2).toFixed(2), call_ask: (call + 1.2).toFixed(2),
        put_bid: (put - 1.2).toFixed(2), put_ask: (put + 1.2).toFixed(2) });
    });
    return rows;
  }

  function renderChain(rows) {
    var html = "<table><tr><th>Call LTP</th><th>Call OI</th><th>Strike</th><th>Put OI</th><th>Put LTP</th><th>Trade</th></tr>";
    rows.forEach(function (r) {
      var s = r.strike_price;
      html += "<tr><td class='call'>" + r.call_ltp + "</td><td>" + r.call_oi + "</td><td><b>" + s + "</b></td><td>" +
        r.put_oi + "</td><td class='put'>" + r.put_ltp + "</td>" +
        "<td><button data-s='" + s + "' data-r='call' data-p='" + r.call_ask + "'>Buy C</button> " +
        "<button data-s='" + s + "' data-r='put' data-p='" + r.put_ask + "'>Buy P</button></td></tr>";
    });
    el("chainEl").innerHTML = html + "</table>";
    el("chainEl").querySelectorAll("button").forEach(function (b) {
      b.onclick = function () {
        el("strikeInput").value = b.getAttribute("data-s");
        el("rightInput").value = b.getAttribute("data-r");
        el("priceInput").value = b.getAttribute("data-p");
        el("orderMsgEl").textContent = "Ticket prefilled: " + b.getAttribute("data-r").toUpperCase() + " " + b.getAttribute("data-s");
        window.scrollTo(0, el("ticketCard").offsetTop);
      };
    });
  }

  async function loadChain() {
    var symbol = el("symbolInput").value.trim() || "NIFTY";
    var expiry = el("expiryInput").value.trim();
    if (!expiry) { el("chainMsgEl").textContent = "Enter expiry like 2025-03-06T06:00:00.000Z"; return; }
    el("chainMsgEl").textContent = "Loading...";
    try {
      if (mockMode) { renderChain(mockChain()); el("chainMsgEl").textContent = "Mock chain (set ?mock=0 + backend URL for live)"; return; }
      var j = await api("/api/option-chain", { method: "POST", body: JSON.stringify({ stock_code: symbol, expiry_date: expiry }) });
      var rows = (j.data || []).map(function (o) {
        return { strike_price: o.strike_price, call_ltp: o.right === "Call" ? o.ltp : "-", put_ltp: o.right === "Put" ? o.ltp : "-",
          call_oi: o.open_interest || "-", put_oi: o.open_interest || "-", call_ask: o.best_offer_price || o.ltp, put_ask: o.best_offer_price || o.ltp };
      });
      // Group by strike: Breeze returns flat list of call+put rows
      var byStrike = {};
      (j.data || []).forEach(function (o) {
        var k = String(o.strike_price);
        byStrike[k] = byStrike[k] || { strike_price: o.strike_price };
        if (String(o.right).toLowerCase() === "call") { byStrike[k].call_ltp = o.ltp; byStrike[k].call_oi = o.open_interest; byStrike[k].call_bid = o.best_bid_price; byStrike[k].call_ask = o.best_offer_price; }
        else { byStrike[k].put_ltp = o.ltp; byStrike[k].put_oi = o.open_interest; byStrike[k].put_bid = o.best_bid_price; byStrike[k].put_ask = o.best_offer_price; }
      });
      var list = Object.values(byStrike).sort(function (a, b) { return a.strike_price - b.strike_price; });
      renderChain(list.length ? list : rows);
      el("chainMsgEl").textContent = "Loaded " + list.length + " strikes" + (j.cached ? " (cached)" : "");
    } catch (e) { el("chainMsgEl").textContent = "Error: " + e.message; }
  }

  async function placeOrder() {
    var body = { stock_code: el("symbolInput").value.trim() || "NIFTY", action: el("actionInput").value,
      order_type: "limit", quantity: el("qtyInput").value.trim(), price: el("priceInput").value.trim(),
      expiry_date: el("expiryInput").value.trim(), right: el("rightInput").value, strike_price: el("strikeInput").value.trim() };
    if (!body.quantity || !body.price) { el("orderMsgEl").textContent = "Quantity + limit price required (market orders blocked)."; return; }
    el("orderMsgEl").textContent = "Placing...";
    try {
      if (mockMode) { el("orderMsgEl").textContent = "MOCK order (not sent): BUY " + body.quantity + " x " + body.stock_code + " " + body.strike_price + body.right + " @ " + body.price; return; }
      var j = await api("/api/orders", { method: "POST", body: JSON.stringify(body) });
      el("orderMsgEl").textContent = "Placed: " + JSON.stringify(j.data).slice(0, 300);
    } catch (e) { el("orderMsgEl").textContent = "Error: " + e.message; }
  }

  function init() {
    if (!el("loadChainBtn") || el("loadChainBtn").dataset.wired) return;
    el("loadChainBtn").dataset.wired = "1";
    el("apiBaseEl").value = apiBase;
    el("mockChk").checked = mockMode;
    el("saveApiBtn").onclick = function () { setApi(el("apiBaseEl").value); location.reload(); };
    el("mockChk").onchange = function () { localStorage.setItem("breeze_mock", el("mockChk").checked ? "1" : "0"); location.reload(); };
    el("loadChainBtn").onclick = loadChain;
    el("placeBtn").onclick = placeOrder;
    el("loginBtn").onclick = async function () {
      try {
        if (mockMode) { el("loginMsgEl").textContent = "Mock mode: skip login, chain works offline."; return; }
        var j = await api("/api/login-url");
        window.open(j.login_url, "_blank");
        el("loginMsgEl").textContent = "Login opened. After login copy API_Session from redirect URL into the box below.";
      } catch (e) { el("loginMsgEl").textContent = "Error: " + e.message; }
    };
    el("exchangeBtn").onclick = async function () {
      try {
        var j = await api("/api/session/exchange", { method: "POST", body: JSON.stringify({ api_session: el("sessionInput").value.trim() }) });
        el("loginMsgEl").textContent = "Session OK. Save token to backend .env: " + String(j.session_token).slice(0, 12) + "...";
      } catch (e) { el("loginMsgEl").textContent = "Error: " + e.message; }
    };
    el("fundsBtn").onclick = async function () {
      try {
        if (mockMode) { el("fundsEl").textContent = "Mock funds: available Rs 1,25,000 | blocked Rs 18,400"; return; }
        var j = await api("/api/funds");
        el("fundsEl").textContent = JSON.stringify(j.data).slice(0, 600);
      } catch (e) { el("fundsEl").textContent = "Error: " + e.message; }
    };
    if (mockMode) renderChain(mockChain());
  }
  if (document.readyState === "loading") window.addEventListener("DOMContentLoaded", init);
  init();
})();
