import "./styles.css";

type Session = { authenticated: true; email: string };
const root = document.querySelector<HTMLDivElement>("#app");
if (!root) throw new Error("Missing application root");

const svg = (body: string) => '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + body + "</svg>";
const icons: Record<string,string> = {
  grid:svg('<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>'),
  pulse:svg('<path d="M3 12h4l3-8 4 16 3-8h4"/>'),
  layers:svg('<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/>'),
  bot:svg('<rect x="4" y="7" width="16" height="13" rx="3"/><path d="M12 3v4M8 12h.01M16 12h.01M9 16h6"/>'),
  agents:svg('<circle cx="12" cy="6" r="3"/><circle cx="5" cy="18" r="3"/><circle cx="19" cy="18" r="3"/><path d="m10.5 8.5-4 7M13.5 8.5l4 7M8 18h8"/>'),
  execution:svg('<path d="M4 7h16M4 12h10M4 17h16"/><path d="m16 10 3 2-3 2"/>'),
  plug:svg('<path d="M9 7V3M15 7V3M7 11h10M12 11v10"/><path d="M7 7h10v4a5 5 0 0 1-10 0V7Z"/>'),
  monitor:svg('<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4M6 11h3l2-3 2 6 2-3h3"/>'),
  shield:svg('<path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11Z"/><path d="m9 12 2 2 4-4"/>'),
  chart:svg('<path d="M3 3v18h18"/><path d="m7 14 4-4 3 3 6-7"/>'),
  clock:svg('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
  lock:svg('<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 1 1 8 0v3"/>'),
  exit:svg('<path d="M14 3h7v7M10 14 21 3"/><path d="M19 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h6"/>')
};
const safe = (value:string) => value.replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c] ?? c));

function render(email:string, gateway:boolean) {
  root!.innerHTML = `
    <canvas class="cosmos" aria-hidden="true"></canvas><div class="grain"></div>
    <div class="frame">
      <aside class="sidebar">
        <a class="brand" href="#overview"><span class="mark">A<span></span></span><span><b>AUTONOMOUS</b><small>TRADING SYSTEMS</small></span></a>
        <div class="side-label">PRIVATE WORKSPACE</div>
        <nav class="nav">
          <a class="nav-link active" href="#overview">${icons.grid}Overview</a>
          <a class="nav-link" href="#bots">${icons.bot}Bot fleet</a>
          <a class="nav-link" href="#agents">${icons.agents}Agent control</a>
          <a class="nav-link" href="#market">${icons.pulse}Market scope</a>
          <a class="nav-link" href="#strategies">${icons.layers}Strategies</a>
          <a class="nav-link" href="#execution">${icons.execution}Execution</a>
          <a class="nav-link" href="#risk">${icons.shield}Risk boundary</a>
          <a class="nav-link" href="#research">${icons.chart}Research</a>
          <a class="nav-link" href="#integrations">${icons.plug}Integrations</a>
          <a class="nav-link" href="#monitor">${icons.monitor}System monitor</a>
          <a class="nav-link" href="#journal">${icons.clock}Event journal</a>
        </nav>
        <div class="side-bottom"><div class="private-card">${icons.lock}<span><b>Single-owner access</b><small>Identity verified</small></span><i></i></div><div class="owner"><span>O</span><div><b>Workspace owner</b><small>${safe(email)}</small></div></div></div>
      </aside>
      <main class="content" id="overview">
        <header class="topbar"><div class="crumb">PRIVATE ENVIRONMENT <i>/</i> <b>OVERVIEW</b></div><div class="top-right"><span class="verified">${icons.lock} PASSWORD VERIFIED</span><time id="clock">--:--:--</time><button class="exit" id="logout" type="button" aria-label="Sign out" title="Sign out">${icons.exit}</button></div></header>
        <section class="hero"><div class="hero-text"><div class="eyebrow"><i></i> AUTONOMOUS SYSTEMS / PRIVATE INSTANCE</div><h1>Observe the market.<br><em>Control the edge.</em></h1><p>A private command environment for research, risk boundaries and future execution.</p></div><div class="orbit-art" aria-hidden="true"><div class="orbit o1"></div><div class="orbit o2"></div><div class="orbit o3"></div><div class="core"><i></i></div><b class="sat s1"></b><b class="sat s2"></b><b class="sat s3"></b><span>SIGNAL FIELD / STANDBY</span></div></section>
        <section class="system-strip"><div><small>ACCESS LAYER</small><b><i class="green"></i> VERIFIED</b><span>Signed password session</span></div><div><small>TRADING ENGINE</small><b><i class="dim"></i> NOT CONNECTED</b><span>Research core isolated</span></div><div><small>MARKET FEED</small><b><i class="dim"></i> NO LIVE FEED</b><span>No exchange data simulated</span></div><div><small>GATEWAY API</small><b><i class="${gateway?"green":"amber"}"></i> ${gateway?"RESPONDING":"UNAVAILABLE"}</b><span>Private gateway health check</span></div></section>
        <section class="section-title" id="bots"><div><small>02 / BOT OPERATIONS</small><h2>Bot fleet <span>— runtime registry not connected</span></h2></div><label>NO ACTIVE PROCESSES</label></section>
        <section class="ops-grid">
          <article class="panel"><header><div><small>BOT REGISTRY</small><h3>Managed strategies</h3></div><label>EMPTY</label></header><div class="empty">${icons.bot}<b>No trading bots registered</b><p>Import, versioning, isolated runtime and lifecycle controls will appear after the bot manager API is integrated.</p></div></article>
          <article class="panel" id="agents"><header><div><small>03 / AUTONOMOUS CONTROL</small><h3>Agent orchestration</h3></div><label>NOT CONFIGURED</label></header><div class="agent-roles"><div><span>01</span><b>Market analyst</b><small>NOT CONFIGURED</small></div><div><span>02</span><b>Strategy validator</b><small>NOT CONFIGURED</small></div><div><span>03</span><b>Execution supervisor</b><small>NOT CONFIGURED</small></div></div><p class="panel-note">Agent roles are reserved interface slots. No AI process is running and no autonomous decisions are being generated.</p></article>
        </section>
        <section class="section-title" id="execution"><div><small>04 / ORDER LIFECYCLE</small><h2>Execution operations <span>— disabled</span></h2></div><label>LIVE ROUTING UNAVAILABLE</label></section>
        <section class="ops-grid">
          <article class="panel"><header><div><small>ORDER MANAGER</small><h3>Order lifecycle</h3></div><label>DISABLED</label></header><div class="empty">${icons.execution}<b>No order service connected</b><p>Submissions, acknowledgements, partial fills, rejects and reconciliation will be shown only when backed by a verified execution service.</p></div></article>
          <article class="panel" id="integrations"><header><div><small>05 / CONNECTIVITY</small><h3>Exchange integrations</h3></div><label>NO PROVIDERS</label></header><div class="integration-list"><div><span>Binance</span><b>NOT CONNECTED</b></div><div><span>Bybit</span><b>NOT CONNECTED</b></div><div><span>OKX</span><b>NOT CONNECTED</b></div><div><span>Kraken</span><b>NOT CONNECTED</b></div><div><span>CCXT adapter</span><b>NOT CONFIGURED</b></div></div><p class="panel-note">Credentials remain server-side. This view does not request or expose exchange secrets.</p></article>
        </section>
        <section class="ops-grid monitor-grid" id="monitor">
          <article class="panel"><header><div><small>06 / INFRASTRUCTURE</small><h3>System monitor</h3></div><label>METRICS UNAVAILABLE</label></header><div class="integration-list"><div><span>CPU / memory</span><b>NO AGENT</b></div><div><span>Process health</span><b>NO AGENT</b></div><div><span>API latency</span><b>NO TELEMETRY</b></div><div><span>WebSocket state</span><b>NOT CONNECTED</b></div></div></article>
          <article class="panel"><header><div><small>07 / CONTROL PLANE</small><h3>System recovery</h3></div><label>READ ONLY</label></header><div class="empty">${icons.monitor}<b>Diagnostics are not connected</b><p>Service restarts and recovery actions will remain unavailable until authenticated server-side controls and audit logging exist.</p></div></article>
        </section>
        <section class="section-title" id="market"><div><small>01 / SYSTEM TELEMETRY</small><h2>Live state <span>— awaiting integration</span></h2></div><label>EMPTY BY DESIGN · NO MOCK VALUES</label></section>
        <section class="metrics"><article class="metric"><div>Portfolio equity <i>${icons.chart}</i></div><strong>—</strong><small>Account connection required</small><footer>ACCOUNT VALUE <b>NOT AVAILABLE</b></footer></article><article class="metric"><div>Daily P&amp;L <i>${icons.pulse}</i></div><strong>—</strong><small>No account performance loaded</small><footer>SESSION RESULT <b>NOT AVAILABLE</b></footer></article><article class="metric"><div>Open positions <i>${icons.layers}</i></div><strong>—</strong><small>Position service not connected</small><footer>EXPOSURE <b>NOT AVAILABLE</b></footer></article><article class="metric accent"><div>Risk utilization <i>${icons.shield}</i></div><strong>—</strong><small>Risk engine not connected</small><footer>INDEPENDENT GUARD <b>NOT VERIFIED</b></footer></article></section>
        <section class="main-grid"><article class="panel chart" id="research"><header><div><small>02 / RESEARCH FIELD</small><h3>Market structure</h3></div><label>AWAITING DATA</label></header><div class="plot"><div class="plot-grid"></div><b>NO MARKET STREAM</b><footer><span>STREAM DISCONNECTED</span><span>TIME SERIES WILL APPEAR HERE</span></footer></div><div class="legend"><span><i></i> PRICE SERIES <b>NO DATA</b></span><span><i></i> SIGNAL LAYER <b>NO DATA</b></span></div></article>
          <article class="panel" id="risk"><header><div><small>03 / CAPITAL PROTECTION</small><h3>Risk boundary</h3></div><label class="isolated">◈ ISOLATED</label></header><div class="risk-body"><div class="risk-ring"><div><b>—</b><small>UNVERIFIED</small></div></div><div><b>Independent control plane</b><p>Risk limits will be enforced by the backend, never by browser state.</p></div></div><div class="risk-list"><div><span>Pre-trade validation</span><b>NOT CONNECTED</b></div><div><span>Daily loss boundary</span><b>NOT CONFIGURED</b></div><div><span>Emergency stop</span><b>NOT CONNECTED</b></div></div></article></section>
        <section class="lower-grid"><article class="panel" id="strategies"><header><div><small>04 / MODEL CONTROL</small><h3>Strategy registry</h3></div><label>EMPTY</label></header><div class="empty">${icons.layers}<b>No strategies connected</b><p>Strategy versions and approval history will appear when the backend registry is integrated.</p></div></article><article class="panel" id="journal"><header><div><small>05 / TRACEABILITY</small><h3>Event journal</h3></div><label>NO EVENTS</label></header><div class="empty">${icons.clock}<b>Waiting for signed system events</b><p>No synthetic trades, alerts or execution records are generated here.</p></div></article></section>
        <footer class="page-foot"><span>ATB / PRIVATE INSTANCE</span><span>RESEARCH FIRST · RISK ISOLATED · EXECUTION DISABLED</span><span>BUILD 0.1.0</span></footer>
      </main>
    </div>`;
  const clock=document.querySelector<HTMLElement>("#clock");
  const tick=()=>{if(clock)clock.textContent=new Intl.DateTimeFormat(undefined,{hour:"2-digit",minute:"2-digit",second:"2-digit"}).format(new Date())};tick();window.setInterval(tick,1000);
  document.querySelectorAll<HTMLAnchorElement>(".nav-link").forEach(a=>a.addEventListener("click",()=>{document.querySelectorAll(".nav-link").forEach(n=>n.classList.remove("active"));a.classList.add("active")}));
  document.querySelector<HTMLButtonElement>("#logout")?.addEventListener("click", async () => {
    try { await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" }); } finally { renderLogin(); }
  });
  animateCosmos();
}
function animateCosmos(){
  const canvas=document.querySelector<HTMLCanvasElement>(".cosmos"),ctx=canvas?.getContext("2d");if(!canvas||!ctx)return;
  const reduced=matchMedia("(prefers-reduced-motion: reduce)").matches;
  const nodes=Array.from({length:64},(_,i)=>({x:(i*7919%997)/997,y:(i*3571%991)/991,phase:i*.73,size:i%9===0?1.7:.8}));
  let w=0,h=0,frame=0;
  const resize=()=>{const d=Math.min(devicePixelRatio||1,1.5);w=canvas.clientWidth;h=canvas.clientHeight;canvas.width=w*d;canvas.height=h*d;ctx!.setTransform(d,0,0,d,0,0)};resize();addEventListener("resize",resize,{passive:true});
  const draw=()=>{ctx!.clearRect(0,0,w,h);const t=reduced?0:performance.now();const p=nodes.map(n=>({x:n.x*w+Math.sin(t*.00012+n.phase)*13,y:(n.y*h+(reduced?0:t*.000015*(n.phase%7+1)*25))%h}));
    p.forEach((v,i)=>{ctx!.beginPath();ctx!.arc(v.x,v.y,nodes[i].size,0,Math.PI*2);ctx!.fillStyle=i%4===0?"rgba(214,182,107,.62)":"rgba(171,132,65,.32)";ctx!.fill();for(let j=i+1;j<p.length;j++){const dx=v.x-p[j].x,dy=v.y-p[j].y,d=Math.hypot(dx,dy);if(d<100){ctx!.beginPath();ctx!.moveTo(v.x,v.y);ctx!.lineTo(p[j].x,p[j].y);ctx!.strokeStyle="rgba(214,182,107,"+(.09*(1-d/100))+")";ctx!.lineWidth=.6;ctx!.stroke()}}});
    if(!reduced&&!document.hidden)frame=requestAnimationFrame(draw)};
  draw();document.addEventListener("visibilitychange",()=>{if(document.hidden)cancelAnimationFrame(frame);else if(!reduced)frame=requestAnimationFrame(draw)});
}
function renderLogin(message = "") {
  root!.innerHTML = `
    <main class="auth-shell">
      <div class="auth-layout">
        <section class="auth-context" aria-label="System information">
          <div class="auth-wordmark"><span class="auth-wordmark-line"></span><span>autonomous-trading-bot</span><span class="auth-wordmark-version">PRIVATE DEPLOYMENT</span></div>
          <div class="auth-context-main">
            <div class="auth-index"><span>ACCESS CONTROL</span><span>01 — 01</span></div>
            <h1>Research infrastructure.<br><em>Under your control.</em></h1>
            <p class="auth-description">A private environment for systematic market research, strategy validation and controlled development.</p>
            <div class="auth-visual" aria-hidden="true">
              <div class="auth-visual-grid"></div>
              <svg viewBox="0 0 640 230" preserveAspectRatio="none">
                <defs><linearGradient id="authLine" x1="0" x2="1"><stop offset="0" stop-color="#c5a15b" stop-opacity="0"/><stop offset=".48" stop-color="#4be0ad" stop-opacity=".85"/><stop offset="1" stop-color="#e0c47f" stop-opacity=".15"/></linearGradient><linearGradient id="authFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4be0ad" stop-opacity=".16"/><stop offset="1" stop-color="#4be0ad" stop-opacity="0"/></linearGradient></defs>
                <path class="auth-area" d="M0 184 L42 176 78 181 116 142 154 151 190 118 226 132 266 91 302 108 341 72 377 93 415 54 451 68 488 39 526 57 562 22 602 37 640 13 V230 H0Z"/>
                <path class="auth-line" d="M0 184 L42 176 78 181 116 142 154 151 190 118 226 132 266 91 302 108 341 72 377 93 415 54 451 68 488 39 526 57 562 22 602 37 640 13"/>
                <path class="auth-line-secondary" d="M0 207 L65 201 118 210 172 183 224 192 278 165 330 177 386 143 438 159 493 126 548 140 598 111 640 119"/>
                <circle cx="488" cy="39" r="3" class="auth-point"/><circle cx="562" cy="22" r="2" class="auth-point auth-point-secondary"/>
              </svg>
              <div class="auth-visual-caption"><span>MARKET SIGNAL / SIMULATION LAYER</span><span>AWAITING AUTHORIZATION</span></div>
            </div>
          </div>
          <div class="auth-context-footer"><span>RESEARCH FIRST</span><span>EXECUTION DISABLED</span><span>NO SYNTHETIC MARKET DATA</span></div>
        </section>
        <section class="auth-panel" aria-labelledby="auth-title">
          <div class="auth-panel-top"><span class="auth-panel-label">SECURE WORKSPACE</span><span class="auth-status"><i></i> PASSWORD REQUIRED</span></div>
          <div class="auth-form-wrap">
            <div class="auth-lock" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"><path d="M7 10V7a5 5 0 0 1 10 0v3" /><rect x="4" y="10" width="16" height="11" rx="2"/><path d="M12 14v3"/></svg></div>
            <div class="auth-eyebrow">IDENTITY VERIFICATION</div>
            <h2 id="auth-title">Sign in</h2>
            <p class="auth-copy">Enter the password assigned to this workspace.</p>
            <form id="login-form" class="auth-form" novalidate>
              <label for="workspace-password">WORKSPACE PASSWORD</label>
              <div class="auth-input-wrap">
                <input id="workspace-password" name="password" type="password" autocomplete="current-password" maxlength="512" required autofocus aria-describedby="login-error">
                <button class="auth-reveal" id="password-visibility" type="button" aria-label="Show password" aria-pressed="false"><svg viewBox="0 0 24 24" fill="none"><path d="M2.5 12s3.4-6 9.5-6 9.5 6 9.5 6-3.4 6-9.5 6-9.5-6-9.5-6Z"/><circle cx="12" cy="12" r="2.5"/></svg></button>
              </div>
              <p id="login-error" class="auth-error" role="alert" aria-live="polite">${safe(message)}</p>
              <button type="submit" id="login-submit">Continue <span aria-hidden="true">→</span></button>
            </form>
            <div class="auth-session-note"><span class="auth-session-icon">⌁</span><span>Successful authentication creates a signed, HttpOnly session.</span></div>
          </div>
          <div class="auth-panel-footer"><span>ACCESS IS RESTRICTED</span><span>ATB / 0.1.0</span></div>
        </section>
      </div>
    </main>`;
  const form=document.querySelector<HTMLFormElement>("#login-form");
  const input=document.querySelector<HTMLInputElement>("#workspace-password");
  const button=document.querySelector<HTMLButtonElement>("#login-submit");
  const error=document.querySelector<HTMLElement>("#login-error");
  const visibility=document.querySelector<HTMLButtonElement>("#password-visibility");
  visibility?.addEventListener("click",()=>{
    if(!input||!visibility)return;
    const reveal=input.type==="password";
    input.type=reveal?"text":"password";
    visibility.setAttribute("aria-label",reveal?"Hide password":"Show password");
    visibility.setAttribute("aria-pressed",String(reveal));
    input.focus();
  });
  form?.addEventListener("submit",async event=>{
    event.preventDefault();
    if(!input||!button||!error)return;
    if(!input.value){error.textContent="Enter your workspace password to continue.";input.focus();return}
    button.disabled=true;button.textContent="Verifying…";error.textContent="";
    try{
      const response=await fetch("/api/auth/login",{method:"POST",credentials:"same-origin",cache:"no-store",headers:{"Content-Type":"application/json","Accept":"application/json"},body:JSON.stringify({password:input.value})});
      const result=await response.json() as {error?:string;retry_after?:number};
      if(response.ok){input.value="";await boot();return}
      if(response.status===429)error.textContent="Too many attempts. Try again in "+Math.max(1,Math.ceil((result.retry_after??900)/60))+" minute(s).";
      else if(response.status===503)error.textContent="Authentication is not configured on this gateway. Contact the workspace owner.";
      else error.textContent="Password not accepted. Check it and try again.";
    }catch{error.textContent="The authentication gateway is unavailable. Try again shortly."}
    finally{button.disabled=false;button.innerHTML='Continue <span aria-hidden="true">→</span>';input.focus()}
  });
  input?.focus();
}
async function boot(){
  try{
    const response=await fetch("/api/session",{credentials:"same-origin",cache:"no-store",headers:{Accept:"application/json"}});
    if(response.status===401){renderLogin();return}
    if(response.status===503){renderLogin("Authentication is not configured on this gateway.");return}
    if(!response.ok)throw new Error("Gateway unavailable");
    const session=await response.json() as Session;if(!session.authenticated||!session.email)throw new Error("Invalid session");
    let health=false;try{health=(await fetch("/api/health",{credentials:"same-origin",cache:"no-store"})).ok}catch{/* gateway status remains unavailable */}
    render(session.email,health);
  }catch{root!.innerHTML='<main class="denied"><span class="mark">A</span><h1>Private gateway unavailable</h1><p>Access remains closed until the authenticated gateway is reachable. No demo mode is available.</p></main>'}
}
if("serviceWorker"in navigator)addEventListener("load",()=>{void navigator.serviceWorker.register("/sw.js",{scope:"/"}).catch(()=>undefined)});
void boot();