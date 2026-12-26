import "./styles.css";

type Session = { authenticated: true; email: string };
const root = document.querySelector<HTMLDivElement>("#app");
if (!root) throw new Error("Missing application root");

const svg = (body: string) => '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + body + "</svg>";
const icons: Record<string,string> = {
  grid:svg('<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>'),
  pulse:svg('<path d="M3 12h4l3-8 4 16 3-8h4"/>'),
  layers:svg('<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/>'),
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
          <a class="nav-link" href="#market">${icons.pulse}Market scope</a>
          <a class="nav-link" href="#strategies">${icons.layers}Strategies</a>
          <a class="nav-link" href="#risk">${icons.shield}Risk boundary</a>
          <a class="nav-link" href="#research">${icons.chart}Research</a>
          <a class="nav-link" href="#journal">${icons.clock}Event journal</a>
        </nav>
        <div class="side-bottom"><div class="private-card">${icons.lock}<span><b>Single-owner access</b><small>Identity verified</small></span><i></i></div><div class="owner"><span>O</span><div><b>Workspace owner</b><small>${safe(email)}</small></div></div></div>
      </aside>
      <main class="content" id="overview">
        <header class="topbar"><div class="crumb">PRIVATE ENVIRONMENT <i>/</i> <b>OVERVIEW</b></div><div class="top-right"><span class="verified">${icons.lock} PASSWORD VERIFIED</span><time id="clock">--:--:--</time><button class="exit" id="logout" type="button" aria-label="Sign out" title="Sign out">${icons.exit}</button></div></header>
        <section class="hero"><div class="hero-text"><div class="eyebrow"><i></i> AUTONOMOUS SYSTEMS / PRIVATE INSTANCE</div><h1>Observe the market.<br><em>Control the edge.</em></h1><p>A private command environment for research, risk boundaries and future execution.</p></div><div class="orbit-art" aria-hidden="true"><div class="orbit o1"></div><div class="orbit o2"></div><div class="orbit o3"></div><div class="core"><i></i></div><b class="sat s1"></b><b class="sat s2"></b><b class="sat s3"></b><span>SIGNAL FIELD / STANDBY</span></div></section>
        <section class="system-strip"><div><small>ACCESS LAYER</small><b><i class="green"></i> VERIFIED</b><span>Signed password session</span></div><div><small>TRADING ENGINE</small><b><i class="dim"></i> NOT CONNECTED</b><span>Research core isolated</span></div><div><small>MARKET FEED</small><b><i class="dim"></i> NO LIVE FEED</b><span>No exchange data simulated</span></div><div><small>GATEWAY API</small><b><i class="${gateway?"green":"amber"}"></i> ${gateway?"RESPONDING":"UNAVAILABLE"}</b><span>Private gateway health check</span></div></section>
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
    p.forEach((v,i)=>{ctx!.beginPath();ctx!.arc(v.x,v.y,nodes[i].size,0,Math.PI*2);ctx!.fillStyle=i%4===0?"rgba(119,183,255,.55)":"rgba(75,224,173,.34)";ctx!.fill();for(let j=i+1;j<p.length;j++){const dx=v.x-p[j].x,dy=v.y-p[j].y,d=Math.hypot(dx,dy);if(d<100){ctx!.beginPath();ctx!.moveTo(v.x,v.y);ctx!.lineTo(p[j].x,p[j].y);ctx!.strokeStyle="rgba(119,183,255,"+(.07*(1-d/100))+")";ctx!.lineWidth=.6;ctx!.stroke()}}});
    if(!reduced&&!document.hidden)frame=requestAnimationFrame(draw)};
  draw();document.addEventListener("visibilitychange",()=>{if(document.hidden)cancelAnimationFrame(frame);else if(!reduced)frame=requestAnimationFrame(draw)});
}
function renderLogin(message = "") {
  root!.innerHTML = `
    <main class="auth-stage">
      <div class="auth-gridlines" aria-hidden="true"></div>
      <header class="auth-topline">
        <div class="auth-wordmark"><span class="auth-symbol">AT<span></span></span><span>autonomous-trading-bot</span></div>
        <div class="auth-environment"><i></i> PRIVATE NODE <b>/</b> LOCAL AUTHORITY</div>
        <div class="auth-build">ACCESS GATE <span>01</span></div>
      </header>
      <section class="auth-layout">
        <div class="auth-visual">
          <div class="auth-visual-head"><span>NETWORK TOPOLOGY</span><span>STATIC / ENCRYPTED</span></div>
          <div class="auth-visual-field" aria-hidden="true">
            <svg viewBox="0 0 720 470" preserveAspectRatio="xMidYMid meet">
              <defs>
                <linearGradient id="flow-a" x1="0" x2="1"><stop stop-color="#6b9dbd" stop-opacity="0"/><stop offset=".48" stop-color="#78b8cf" stop-opacity=".8"/><stop offset="1" stop-color="#78b8cf" stop-opacity="0"/></linearGradient>
                <radialGradient id="node-glow"><stop stop-color="#78c9c0" stop-opacity=".8"/><stop offset="1" stop-color="#78c9c0" stop-opacity="0"/></radialGradient>
              </defs>
              <g class="auth-contours" fill="none" stroke="#7199aa" stroke-opacity=".22">
                <path d="M-20 312 C110 255 170 340 280 250 S470 170 740 205"/>
                <path d="M-20 340 C110 283 170 368 280 278 S470 198 740 233"/>
                <path d="M-20 284 C110 227 170 312 280 222 S470 142 740 177"/>
                <path d="M-20 170 C130 225 180 130 300 190 S520 300 740 115"/>
                <path d="M-20 198 C130 253 180 158 300 218 S520 328 740 143"/>
                <ellipse cx="355" cy="228" rx="255" ry="104" transform="rotate(-17 355 228)"/>
                <ellipse cx="355" cy="228" rx="195" ry="145" transform="rotate(32 355 228)"/>
                <ellipse cx="355" cy="228" rx="120" ry="190" transform="rotate(68 355 228)"/>
              </g>
              <g fill="none" stroke="url(#flow-a)" stroke-width="1.5" stroke-dasharray="3 9">
                <path class="auth-flow" d="M40 355 C160 285 220 310 330 225 S540 150 680 95"/>
                <path class="auth-flow auth-flow-two" d="M35 105 C165 185 215 145 340 220 S520 330 690 365"/>
              </g>
              <g fill="#78c9c0"><circle cx="158" cy="293" r="3"/><circle cx="514" cy="155" r="3"/><circle cx="602" cy="325" r="2"/></g>
              <circle cx="355" cy="228" r="68" fill="url(#node-glow)" opacity=".18"/>
              <circle cx="355" cy="228" r="26" fill="#0b141b" stroke="#8ab7bd" stroke-opacity=".55"/>
              <circle cx="355" cy="228" r="4" fill="#a2e2d4"/>
              <circle cx="355" cy="228" r="40" fill="none" stroke="#8ab7bd" stroke-opacity=".24" stroke-dasharray="2 7"/>
              <g fill="#8da8b4" font-family="monospace" font-size="9" letter-spacing="2"><text x="390" y="215">CORE / 00</text><text x="390" y="230" opacity=".55">NO EXECUTION</text><text x="72" y="392" opacity=".55">SIGNAL PATH // DORMANT</text><text x="505" y="70" opacity=".55">PRIVATE ROUTE</text></g>
            </svg>
            <div class="auth-coordinate auth-coordinate-a">51°30'26.4"N<br>00°07'39.0"W</div>
            <div class="auth-coordinate auth-coordinate-b">NODE STATUS<br><b>SEALED</b></div>
          </div>
          <div class="auth-visual-foot"><span>01 — PRIVATE COMPUTE BOUNDARY</span><span>NO EXTERNAL STREAMS</span></div>
          <div class="auth-principle"><div class="auth-principle-index">SYSTEM NOTE / 001</div><p>Research before execution.<br><em>Every action remains bounded.</em></p></div>
        </div>
        <div class="auth-access">
          <div class="auth-access-meta"><span>IDENTITY CONTROL</span><span>01 / 01</span></div>
          <div class="auth-access-body">
            <div class="auth-status"><i></i> AUTHENTICATION REQUIRED</div>
            <h1>Workspace<br><em>access</em></h1>
            <p class="auth-description">This instance is restricted to its owner. Authenticate to open the private environment.</p>
            <form id="login-form" class="auth-form">
              <label for="workspace-password">ACCESS CREDENTIAL</label>
              <div class="auth-input-wrap"><span>KEY</span><input id="workspace-password" name="password" type="password" autocomplete="current-password" maxlength="512" required autofocus placeholder="Enter workspace password"><button class="auth-reveal" type="button" id="toggle-password" aria-label="Show password">◎</button></div>
              <p id="login-error" class="auth-error" role="alert">${safe(message)}</p>
              <button type="submit" id="login-submit" class="auth-submit"><span>VERIFY CREDENTIAL</span><b>↗</b></button>
            </form>
            <div class="auth-session-note"><span class="auth-lock">◇</span><span>Session is signed and stored in a secure, HttpOnly cookie. The credential is never stored in the browser.</span></div>
          </div>
          <div class="auth-access-foot"><span>AUTH SERVICE <b>AVAILABLE ON REQUEST</b></span><span>EXECUTION <b>DISABLED</b></span></div>
        </div>
      </section>
      <footer class="auth-bottom"><span>autonomous-trading-bot <i>·</i> PRIVATE INSTANCE</span><span>ACCESS LAYER / PASSWORD AUTHENTICATION</span><span>© 2026</span></footer>
    </main>`;
  const form=document.querySelector<HTMLFormElement>("#login-form");
  const input=document.querySelector<HTMLInputElement>("#workspace-password");
  const button=document.querySelector<HTMLButtonElement>("#login-submit");
  const error=document.querySelector<HTMLElement>("#login-error");
  document.querySelector<HTMLButtonElement>("#toggle-password")?.addEventListener("click",()=>{
    if(!input)return;const reveal=input.type==="password";input.type=reveal?"text":"password";
    document.querySelector<HTMLButtonElement>("#toggle-password")!.setAttribute("aria-label",reveal?"Hide password":"Show password");
  });
  form?.addEventListener("submit",async event=>{
    event.preventDefault();
    if(!input||!button||!error)return;
    button.disabled=true;button.querySelector("span")!.textContent="VERIFYING CREDENTIAL…";error.textContent="";
    try{
      const response=await fetch("/api/auth/login",{method:"POST",credentials:"same-origin",cache:"no-store",headers:{"Content-Type":"application/json","Accept":"application/json"},body:JSON.stringify({password:input.value})});
      const result=await response.json() as {error?:string;retry_after?:number};
      if(response.ok){input.value="";await boot();return}
      if(response.status===429)error.textContent="Rate limit reached. Try again in "+Math.max(1,Math.ceil((result.retry_after??900)/60))+" minute(s).";
      else if(response.status===503)error.textContent="Authentication service is not configured. Contact the workspace owner.";
      else error.textContent="Credential rejected. Check the password and try again.";
    }catch{error.textContent="Authentication service is unreachable. Retry in a moment."}
    finally{button.disabled=false;button.querySelector("span")!.textContent="VERIFY CREDENTIAL";input.focus()}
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