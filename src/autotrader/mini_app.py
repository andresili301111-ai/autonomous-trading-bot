"""Hand-authored, single-screen Telegram Mini App."""
MINI_APP_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="color-scheme" content="dark">
<title>Autonomous Trading Bot</title>
<script src="https://telegram.org/js/telegram-web-app.js?65"></script>
<style>
:root{color-scheme:dark;--bg:#090b0e;--panel:#11151a;--line:#252c34;--muted:#87919d;--text:#e7edf3;--green:#73d6a0;--red:#ed8585}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 -apple-system,BlinkMacSystemFont,"SF Pro Text",Inter,Arial,sans-serif;letter-spacing:.01em}
main{width:min(100%,520px);margin:0 auto;padding:calc(18px + env(safe-area-inset-top)) 18px calc(22px + env(safe-area-inset-bottom))}
header{display:flex;align-items:center;justify-content:space-between;padding:4px 0 18px;border-bottom:1px solid var(--line)}
.brand{font-size:13px;font-weight:650;letter-spacing:.12em}
.state{display:flex;align-items:center;gap:7px;color:var(--muted);font-size:12px}
.dot{width:7px;height:7px;border-radius:50%;background:var(--green);box-shadow:0 0 10px #73d6a055}
h1{font-size:21px;font-weight:560;letter-spacing:-.035em;margin:22px 0 5px}
.sub{color:var(--muted);font-size:12px;margin:0 0 22px}
.controls{display:grid;grid-template-columns:1fr 112px auto;gap:8px;margin-bottom:14px}
input,select,button{height:42px;border:1px solid var(--line);border-radius:8px;background:#101419;color:var(--text);font:inherit;padding:0 11px;min-width:0}
button{cursor:pointer;background:#dce5eb;color:#101419;border-color:#dce5eb;font-weight:650;padding:0 14px}
button:disabled{opacity:.55}
.quote{padding:18px 0 20px;border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
.label{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.1em}
.price{font-size:34px;letter-spacing:-.055em;font-variant-numeric:tabular-nums;margin:5px 0 2px}
.meta{color:var(--muted);font-size:12px;display:flex;gap:12px;flex-wrap:wrap}
.section{display:flex;justify-content:space-between;align-items:center;padding:17px 0 10px}
.section strong{font-size:13px;font-weight:600}
.section span{font-size:11px;color:var(--muted)}
.rows{border-top:1px solid var(--line)}
.row{display:flex;justify-content:space-between;padding:12px 0;border-bottom:1px solid var(--line);font-size:13px}
.row span:last-child{color:var(--muted);font-variant-numeric:tabular-nums}
button.quiet{height:30px;padding:0 10px;background:transparent;color:var(--muted);border:1px solid var(--line);font-size:11px;font-weight:550}
.notice{color:var(--muted);font-size:11px;line-height:1.55;padding-top:16px}
#error{color:var(--red);font-size:12px;min-height:18px;padding-top:9px}
@media(max-width:360px){.controls{grid-template-columns:1fr 96px}.controls button{grid-column:1/-1}}
</style>
</head>
<body>
<main>
<header><div class="brand">AUTONOMOUS / TRADING</div><div class="state"><i class="dot"></i><span id="connection">CONNECTING</span></div></header>
<h1>Market monitor</h1>
<p class="sub">Live public exchange data · owner access only</p>
<div class="controls">
<input id="symbol" value="BTCUSDT" aria-label="Trading pair" autocapitalize="characters" spellcheck="false">
<select id="exchange" aria-label="Exchange">
<option value="mexc" selected>MEXC</option><option value="kraken">Kraken</option><option value="coinbase">Coinbase</option><option value="kucoin">KuCoin</option><option value="bitstamp">Bitstamp</option><option value="gemini">Gemini</option><option value="cryptocom">Crypto.com</option><option value="gateio">Gate.io</option><option value="bitfinex">Bitfinex</option><option value="okx">OKX</option>
</select>
<button id="refresh">Refresh</button>
</div>
<section class="quote">
<div class="label" id="pair">MEXC / BTCUSDT</div>
<div class="price" id="price">—</div>
<div class="meta"><span id="candle">Waiting for market data</span><span id="updated">—</span></div>
</section>
<div class="section"><strong>System</strong><span id="server-time">—</span></div>
<div class="rows">
<div class="row"><span>Service</span><span id="service">Checking</span></div>
<div class="row"><span>Public feeds</span><span id="feeds">—</span></div>
<div class="row"><span>OKX account</span><span id="account">Not checked</span><button class="quiet" id="account-refresh" type="button">Load</button></div>
<div class="row"><span>Live orders</span><span>Not implemented</span></div>
</div>
<div id="error" role="status"></div>
<p class="notice">Prices are fetched directly from the selected exchange's public API. No account is connected and this screen does not place orders. A missing feed is shown as unavailable; values are never filled with estimates.</p>
</main>
<script>
(() => {
 const tg=window.Telegram?.WebApp;
 const initData=tg?.initData||"";
 const $=id=>document.getElementById(id);
 tg?.ready();tg?.expand();
 const headers={"Authorization":"tma "+initData};
 const money=v=>{const n=Number(v);return Number.isFinite(n)?n.toLocaleString("en-US",{maximumFractionDigits:8}):"—"};
 async function get(url){
   const response=await fetch(url,{headers,cache:"no-store"});
   const data=await response.json();
   if(!response.ok)throw new Error(data.error||("HTTP "+response.status));
   return data;
 }
 async function refresh(){
   $("refresh").disabled=true;$("error").textContent="";
   try{
     if(!initData)throw new Error("Open this page from your private Telegram bot.");
     const symbol=$("symbol").value.trim().toUpperCase();
     const exchange=$("exchange").value;
     const [overview,market]=await Promise.all([
       get("/api/overview"),
       get("/api/market-data?exchange="+encodeURIComponent(exchange)+"&symbol="+encodeURIComponent(symbol)+"&interval=1m&limit=3")
     ]);
     const latest=market.candles[market.candles.length-1];
     $("connection").textContent="CONNECTED";
     $("pair").textContent=exchange.toUpperCase()+" / "+market.symbol;
     $("price").textContent=money(latest.close);
     $("candle").textContent="1m close · "+new Date(latest.timestamp).toLocaleTimeString();
     $("updated").textContent="Received "+new Date(market.data_timestamp).toLocaleTimeString();
     $("service").textContent="Online";
     $("feeds").textContent=String(overview.market_data_exchanges.length);
     $("server-time").textContent=new Date(overview.server_time).toLocaleTimeString();
     $("account").textContent=overview.exchange_accounts==="not_configured"?"Not configured":"Checking";
     try{
       const account=await get("/api/account/okx");
       $("account").textContent="Connected · "+account.balances.length+" assets · "+account.positions.length+" positions";
     }catch(accountError){
       $("account").textContent=overview.exchange_accounts==="not_configured"?"Not configured":"Unavailable";
     }
   }catch(error){
     $("connection").textContent="UNAVAILABLE";
     $("error").textContent=error.message;
   }finally{$("refresh").disabled=false;}
 }
 async function loadAccount(){
   const button=$("account-refresh");
   button.disabled=true;
   $("error").textContent="";
   try{
     if(!initData)throw new Error("Open this page from your private Telegram bot.");
     const account=await get("/api/account/okx");
     const rows=account.balances||[];
     const equity=rows.length&&rows[0].totalEq?money(rows[0].totalEq):"equity unavailable";
     $("account").textContent=equity+" · "+(account.positions||[]).length+" positions";
   }catch(error){
     $("account").textContent=error.message.includes("not_configured")?"Not configured":"Unavailable";
     $("error").textContent=error.message;
   }finally{button.disabled=false;}
 }
 $("account-refresh").addEventListener("click",loadAccount);
 $("refresh").addEventListener("click",refresh);
 $("exchange").addEventListener("change",()=>{
   const symbol=$("symbol");
   if(["BTCUSDT","XBTUSD","BTC-USD","BTC-USDT","BTCUSD"].includes(symbol.value)){
     const defaults={
       mexc:"BTCUSDT",kraken:"XBTUSD",coinbase:"BTC-USD",
       kucoin:"BTC-USDT",bitstamp:"BTCUSD",gemini:"BTCUSD",
       cryptocom:"BTC-USDT",gateio:"BTC_USDT",bitfinex:"BTCUSD",okx:"BTC-USDT"
     };
     symbol.value=defaults[$("exchange").value];
   }
   refresh();
 });
 refresh();
 setInterval(refresh,30000);
})();
</script>
</body>
</html>"""
