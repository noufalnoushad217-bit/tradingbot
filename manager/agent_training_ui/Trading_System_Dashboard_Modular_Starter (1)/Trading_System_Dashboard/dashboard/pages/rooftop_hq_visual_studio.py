"""
NOUFAL TRADING SYSTEM — IMAGE-MAPPED VISUAL HQ STUDIO TEMPLATE
==============================================================
Renders the Pink-Cap Baby CEO & Populated Analysts Isometric HQ
(/static/hq/hq_main.jpg, /static/hq/hq_two_babies.jpg, /static/hq/hq_ceo_speaking.jpg)
with live canvas animations:
  - Animated candlestick/sparkline charts & glowing metrics on workstation monitors
  - Blinking server room LEDs (back-left glass rack bay)
  - Pulsing amber/emerald data-flow particles along floor conduits to the CEO booth
  - Live soundwave equalizer bars in the central CEO booth
  - Animated glowing report-delivery comet when clicking any workstation/engine
  - Two-Baby & Close-Up Speaking Pink-Cap Baby CEO Studio with Malayalam voice/text Q&A
"""

from __future__ import annotations


def render_hq_visual_studio_page() -> str:
    return r"""<!DOCTYPE html>
<html lang="ml">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>NOUFAL AI TRADING &amp; RESEARCH LAB HQ</title>
  <style>
    :root {
      --bg-dark: #090a0d;
      --panel-bg: rgba(16, 18, 24, 0.93);
      --amber: #f59e0b;
      --amber-glow: rgba(245, 158, 11, 0.5);
      --green: #10b981;
      --text-main: #f3f4f6;
      --text-muted: #9ca3af;
      --border-amber: rgba(245, 158, 11, 0.42);
    }

    * { box-sizing: border-box; margin: 0; padding: 0; }
    html, body {
      width: 100vw;
      height: 100vh;
      overflow: hidden;
      background: var(--bg-dark);
      color: var(--text-main);
      font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
      user-select: none;
    }

    .top-bar {
      position: fixed;
      top: 0; left: 0; right: 0;
      height: 44px;
      background: rgba(12, 14, 19, 0.95);
      border-bottom: 1px solid var(--border-amber);
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 0 14px;
      z-index: 50;
      backdrop-filter: blur(8px);
    }

    .top-left, .top-right { display: flex; align-items: center; gap: 10px; }

    .btn-home {
      background: linear-gradient(135deg, #1f242d, #14171f);
      border: 1px solid var(--border-amber);
      color: #fbbf24;
      padding: 5px 12px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 700;
      cursor: pointer;
      text-decoration: none;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      transition: 0.2s;
    }
    .btn-home:hover { background: rgba(245, 158, 11, 0.2); box-shadow: 0 0 12px var(--amber-glow); }

    .status-strip {
      font-size: 12px;
      font-weight: 600;
      letter-spacing: 0.35px;
      color: #e5e7eb;
    }
    .badge-demo { color: #fbbf24; font-weight: 700; }
    .badge-live { color: #34d399; font-weight: 700; }
    .badge-pnl { color: #10b981; font-weight: 700; }

    .btn-view-toggle {
      background: linear-gradient(135deg, rgba(245, 158, 11, 0.24), rgba(217, 119, 6, 0.16));
      border: 1px solid var(--amber);
      color: #fde68a;
      padding: 5px 12px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 700;
      cursor: pointer;
      transition: 0.2s;
    }
    .btn-view-toggle:hover { background: rgba(245, 158, 11, 0.35); box-shadow: 0 0 14px var(--amber-glow); }

    .stage-wrapper {
      position: fixed;
      top: 44px; left: 0; right: 0; bottom: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      background: #090a0d;
    }

    .scene-container {
      position: relative;
      width: 100%;
      height: 100%;
      max-width: calc((100vh - 44px) * (16 / 9));
      max-height: calc(100vw * (9 / 16));
      aspect-ratio: 16 / 9;
      box-shadow: 0 0 50px rgba(0,0,0,0.9);
      background: radial-gradient(circle at 50% 48%, rgba(245,158,11,0.14), #090a0d 70%);
      overflow: hidden;
    }

    .scene-bg {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }

    .overlay-canvas {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      pointer-events: none;
      z-index: 10;
    }

    .overlay-layer {
      position: absolute;
      inset: 0;
      pointer-events: none;
      z-index: 12;
    }

    /* Server Room Blinking LEDs (Back-Left Glass Server Rack Bay) */
    .server-led {
      position: absolute;
      width: 4px;
      height: 4px;
      border-radius: 50%;
      background: #10b981;
      box-shadow: 0 0 7px #10b981, 0 0 12px rgba(16,185,129,0.7);
      animation: blinkLed 1.3s infinite alternate;
    }
    .server-led.amber {
      background: #f59e0b;
      box-shadow: 0 0 7px #f59e0b, 0 0 12px rgba(245,158,11,0.7);
      animation-duration: 0.85s;
    }
    @keyframes blinkLed {
      0% { opacity: 0.2; transform: scale(0.8); }
      100% { opacity: 1; transform: scale(1.25); }
    }

    /* Central CEO Baby Speaking Aura & Mini Booth Equalizer */
    .ceo-aura {
      position: absolute;
      left: 40.5%; top: 31%;
      width: 19%; height: 35%;
      border-radius: 18px;
      border: 1.5px solid rgba(245, 158, 11, 0.28);
      box-shadow: 0 0 22px rgba(245, 158, 11, 0.18), inset 0 0 18px rgba(245, 158, 11, 0.10);
      transition: 0.3s;
    }
    .ceo-aura.speaking {
      border-color: #fbbf24;
      box-shadow: 0 0 42px rgba(245, 158, 11, 0.78), inset 0 0 28px rgba(245, 158, 11, 0.42);
      animation: pulseCeo 0.65s infinite alternate;
    }
    @keyframes pulseCeo {
      0% { transform: scale(0.99); }
      100% { transform: scale(1.025); }
    }

    .booth-eq {
      position: absolute;
      left: 46.5%; top: 37.5%;
      width: 7%; height: 5%;
      display: flex;
      align-items: flex-end;
      justify-content: center;
      gap: 2px;
      opacity: 0.82;
    }
    .booth-eq span {
      width: 2.5px;
      height: 5px;
      border-radius: 2px;
      background: linear-gradient(to top, #f59e0b, #fde68a);
      box-shadow: 0 0 6px #f59e0b;
      animation: boothWave 0.9s infinite alternate ease-in-out;
    }
    .booth-eq.speaking span {
      animation-duration: 0.28s;
      background: linear-gradient(to top, #f59e0b, #ffffff);
    }
    .booth-eq span:nth-child(2) { animation-delay: 0.12s; }
    .booth-eq span:nth-child(3) { animation-delay: 0.24s; }
    .booth-eq span:nth-child(4) { animation-delay: 0.36s; }
    .booth-eq span:nth-child(5) { animation-delay: 0.18s; }
    .booth-eq span:nth-child(6) { animation-delay: 0.08s; }
    .booth-eq span:nth-child(7) { animation-delay: 0.28s; }
    @keyframes boothWave {
      0% { height: 4px; opacity: 0.55; }
      100% { height: 18px; opacity: 1; }
    }

    /* Live Floating Engine Metric Pills */
    .eng-pill {
      position: absolute;
      background: rgba(10, 12, 17, 0.84);
      border: 1px solid rgba(245, 158, 11, 0.45);
      border-radius: 5px;
      padding: 2px 6px;
      font-size: 9.5px;
      font-weight: 700;
      color: #fde68a;
      white-space: nowrap;
      box-shadow: 0 0 10px rgba(0,0,0,0.65);
      pointer-events: none;
    }
    .eng-pill b { color: #34d399; }

    /* Click Hotspots */
    .hotspot {
      position: absolute;
      cursor: pointer;
      border-radius: 8px;
      border: 1px solid transparent;
      transition: all 0.2s ease;
      z-index: 18;
    }
    .hotspot:hover {
      border-color: rgba(251, 191, 36, 0.85);
      background: rgba(245, 158, 11, 0.13);
      box-shadow: 0 0 18px rgba(245, 158, 11, 0.4);
    }
    .hotspot-tip {
      position: absolute;
      bottom: 104%;
      left: 50%;
      transform: translateX(-50%);
      background: rgba(12, 14, 19, 0.96);
      border: 1px solid var(--amber);
      color: #fde68a;
      font-size: 11px;
      font-weight: 700;
      padding: 3px 8px;
      border-radius: 5px;
      white-space: nowrap;
      opacity: 0;
      pointer-events: none;
      transition: 0.15s;
      box-shadow: 0 4px 14px rgba(0,0,0,0.7);
    }
    .hotspot:hover .hotspot-tip { opacity: 1; }

    /* Report Drawer */
    .report-drawer {
      position: fixed;
      top: 56px;
      right: 14px;
      width: 365px;
      max-width: calc(100vw - 28px);
      background: var(--panel-bg);
      border: 1px solid var(--border-amber);
      border-radius: 10px;
      padding: 14px;
      z-index: 45;
      box-shadow: 0 12px 32px rgba(0,0,0,0.8);
      backdrop-filter: blur(10px);
      display: none;
    }
    .report-drawer.active { display: block; animation: slideIn 0.22s ease; }
    @keyframes slideIn {
      from { opacity: 0; transform: translateY(-8px); }
      to { opacity: 1; transform: translateY(0); }
    }
    .drawer-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 1px solid rgba(255,255,255,0.1);
      padding-bottom: 8px;
      margin-bottom: 10px;
    }
    .drawer-title { font-size: 13px; font-weight: 700; color: #fbbf24; }
    .drawer-close { background: none; border: none; color: #9ca3af; font-size: 16px; cursor: pointer; }
    .drawer-body { font-size: 12.5px; line-height: 1.55; color: #e5e7eb; }
    .drawer-metrics { margin-top: 8px; display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
    .drawer-kv { background: rgba(0,0,0,0.48); border: 1px solid rgba(245,158,11,0.25); border-radius: 6px; padding: 5px 7px; font-size: 11px; }
    .drawer-kv span { display: block; font-size: 9.5px; color: #9ca3af; }
    .drawer-kv strong { color: #fde68a; }

    /* Two-Baby & Speaking Close-Up Studio Modal */
    .studio-modal {
      position: fixed;
      inset: 44px 0 0 0;
      background: rgba(8, 10, 14, 0.96);
      z-index: 40;
      display: none;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      padding: 12px;
    }
    .studio-modal.active { display: flex; }

    .studio-frame {
      position: relative;
      width: 100%;
      max-width: 980px;
      aspect-ratio: 16 / 9;
      border: 1px solid var(--border-amber);
      border-radius: 12px;
      overflow: hidden;
      box-shadow: 0 0 42px rgba(245, 158, 11, 0.28);
      background: #0d1016;
    }
    .studio-frame img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      transition: transform 0.25s ease;
    }
    .studio-frame.talking img { animation: subtleTalk 0.42s infinite alternate ease-in-out; }
    @keyframes subtleTalk {
      0% { transform: scale(1.0) translateY(0px); }
      100% { transform: scale(1.016) translateY(-2px); }
    }

    .eq-bars {
      position: absolute;
      bottom: 82px;
      left: 50%;
      transform: translateX(-50%);
      display: flex;
      align-items: flex-end;
      gap: 4px;
      height: 34px;
      padding: 4px 14px;
      background: rgba(10, 12, 16, 0.78);
      border: 1px solid var(--border-amber);
      border-radius: 20px;
    }
    .eq-bar { width: 4px; height: 6px; background: #fbbf24; border-radius: 2px; transition: height 0.1s; }
    .studio-frame.talking .eq-bar { animation: eqBounce 0.32s infinite alternate; }
    .eq-bar:nth-child(2) { animation-delay: 0.07s; }
    .eq-bar:nth-child(3) { animation-delay: 0.14s; }
    .eq-bar:nth-child(4) { animation-delay: 0.21s; }
    .eq-bar:nth-child(5) { animation-delay: 0.11s; }
    .eq-bar:nth-child(6) { animation-delay: 0.19s; }
    .eq-bar:nth-child(7) { animation-delay: 0.05s; }
    @keyframes eqBounce { 0% { height: 6px; } 100% { height: 26px; } }

    .voice-bar {
      position: absolute;
      bottom: 14px;
      left: 14px;
      right: 14px;
      background: rgba(12, 14, 19, 0.93);
      border: 1px solid var(--border-amber);
      border-radius: 10px;
      padding: 8px 12px;
      display: flex;
      align-items: center;
      gap: 8px;
      backdrop-filter: blur(8px);
    }
    .voice-bar input {
      flex: 1;
      background: rgba(255,255,255,0.06);
      border: 1px solid rgba(255,255,255,0.16);
      border-radius: 6px;
      padding: 8px 10px;
      color: #fff;
      font-size: 13px;
      outline: none;
    }
    .voice-bar input:focus { border-color: var(--amber); }

    .btn-mic, .btn-ask, .btn-studio-switch {
      padding: 7px 12px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 700;
      cursor: pointer;
      border: 1px solid var(--amber);
    }
    .btn-mic { background: rgba(239, 68, 68, 0.18); border-color: #ef4444; color: #fca5a5; }
    .btn-mic.listening { background: #ef4444; color: #fff; }
    .btn-ask { background: linear-gradient(135deg, #f59e0b, #d97706); color: #111827; }
    .btn-studio-switch { background: rgba(255,255,255,0.09); color: #fde68a; }

    .ceo-reply-box {
      position: absolute;
      top: 14px;
      left: 14px;
      right: 14px;
      background: rgba(12, 14, 19, 0.9);
      border: 1px solid var(--border-amber);
      border-radius: 8px;
      padding: 10px 14px;
      font-size: 13px;
      color: #fef3c7;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
    }
  </style>
</head>
<body>

  <header class="top-bar">
    <div class="top-left">
      <a href="/" class="btn-home">🏠 MAIN HOME</a>
      <a href="/command-deck" class="btn-home">◈ Deck</a>
      <div class="status-strip" id="topStatusStrip">
        NOUFAL AI TRADING &amp; RESEARCH LAB HQ •
        <span class="badge-demo">DEMO_ONLY=True</span> •
        <span class="badge-live" id="liveSvcBadge">5/5 SERVICES LIVE</span> •
        <span class="badge-pnl" id="livePnl">7d P&amp;L: Loading...</span>
      </div>
    </div>
    <div class="top-right">
      <button class="btn-view-toggle" onclick="openStudio('two_babies')">🎙️ Ask &amp; Speak • Baby CEO Studio</button>
    </div>
  </header>

  <main class="stage-wrapper">
    <div class="scene-container" id="hqScene">
      <img src="/static/hq/hq_main.jpg?v=2" alt="NOUFAL Pink-Cap Baby CEO HQ" class="scene-bg" />

      <!-- Live Canvas Layer: Animated Monitor Candlesticks, Conduit Data-Flow & Report Delivery -->
      <canvas id="liveHqCanvas" class="overlay-canvas"></canvas>

      <div class="overlay-layer">
        <!-- Server Room Blinking LEDs (Back-Left Glass Rack Bay) -->
        <div class="server-led" style="left: 28.8%; top: 30.2%;"></div>
        <div class="server-led amber" style="left: 29.7%; top: 32.8%;"></div>
        <div class="server-led" style="left: 28.9%; top: 35.5%;"></div>
        <div class="server-led amber" style="left: 30.1%; top: 38.2%;"></div>
        <div class="server-led" style="left: 29.2%; top: 41.0%;"></div>
        <div class="server-led amber" style="left: 33.4%; top: 28.8%;"></div>
        <div class="server-led" style="left: 34.4%; top: 31.8%;"></div>
        <div class="server-led amber" style="left: 33.6%; top: 34.8%;"></div>
        <div class="server-led" style="left: 34.6%; top: 38.0%;"></div>
        <div class="server-led amber" style="left: 33.8%; top: 41.2%;"></div>

        <!-- Central CEO Baby Booth Aura + Live Soundwaves -->
        <div class="ceo-aura" id="ceoAura"></div>
        <div class="booth-eq" id="boothEq">
          <span></span><span></span><span></span><span></span><span></span><span></span><span></span>
        </div>

        <!-- Subtle Glowing Live Engine Badges -->
        <div class="eng-pill" style="left: 20.5%; top: 49.0%;">📡 TG_SIGNAL <b id="pillTg">LIVE</b></div>
        <div class="eng-pill" style="left: 35.5%; top: 61.5%;">📊 SR_SHIFT <b id="pillSr">LIVE</b></div>
        <div class="eng-pill" style="left: 54.5%; top: 61.5%;">📈 EMA_PULL12 <b id="pillEma">LIVE</b></div>
        <div class="eng-pill" style="left: 69.5%; top: 49.0%;">🧠 AMD_SMC <b id="pillAmd">LIVE</b></div>
      </div>

      <!-- 1. Central Pink-Cap Baby CEO Booth -->
      <div class="hotspot" style="left: 39%; top: 29%; width: 22%; height: 39%;" onclick="openStudio('speaking')">
        <span class="hotspot-tip">🎙️ Baby CEO AI — Ask &amp; Speak (മലയാളം Studio)</span>
      </div>

      <!-- 2. Four Active Trading Engines (Populated Analyst Desks) -->
      <div class="hotspot" style="left: 19.5%; top: 51%; width: 12%; height: 18%;" onclick="triggerModuleReport('engine', 'TG_SIGNAL', 'TG_SIGNAL (270004)', 25.5, 59)">
        <span class="hotspot-tip">📡 TG_SIGNAL (270004) — Click for Live Report</span>
      </div>
      <div class="hotspot" style="left: 34%; top: 63%; width: 13%; height: 18%;" onclick="triggerModuleReport('engine', 'SR_SHIFT', 'SR_SHIFT (270002)', 40.5, 71)">
        <span class="hotspot-tip">📊 SR_SHIFT (270002) — Click for Live Report</span>
      </div>
      <div class="hotspot" style="left: 53%; top: 63%; width: 13%; height: 18%;" onclick="triggerModuleReport('engine', 'EMA_PULL12', 'EMA_PULL12 (270003)', 59.5, 71)">
        <span class="hotspot-tip">📈 EMA_PULL12 (270003) — Click for Live Report</span>
      </div>
      <div class="hotspot" style="left: 68.5%; top: 51%; width: 12%; height: 18%;" onclick="triggerModuleReport('engine', 'AMD_SMC', 'AMD_SMC (270001)', 74.5, 59)">
        <span class="hotspot-tip">🧠 AMD_SMC (270001) — Click for Live Report</span>
      </div>

      <!-- 3. Left Wall Research Analysts (01-03 + 07) -->
      <div class="hotspot" style="left: 6%; top: 43%; width: 9%; height: 15%;" onclick="triggerModuleReport('module', 'News Impact', '01. News Impact & USD-Gold', 10.5, 50)">
        <span class="hotspot-tip">01. News Impact &amp; USD-Gold</span>
      </div>
      <div class="hotspot" style="left: 13%; top: 38%; width: 8.5%; height: 14%;" onclick="triggerModuleReport('module', 'News Impact', '02. Sentiment Engine', 17, 45)">
        <span class="hotspot-tip">02. Sentiment Engine</span>
      </div>
      <div class="hotspot" style="left: 20%; top: 33%; width: 8%; height: 14%;" onclick="triggerModuleReport('module', 'Market Structure', '03. Market Regime', 24, 40)">
        <span class="hotspot-tip">03. Market Regime</span>
      </div>
      <div class="hotspot" style="left: 11%; top: 55%; width: 8%; height: 12%;" onclick="triggerModuleReport('module', 'AMD Research', '07. AMD Cycle Analyst', 15, 61)">
        <span class="hotspot-tip">07. AMD Cycle Analyst</span>
      </div>

      <!-- 4. Back-Top Wall Research Analysts (04-06, 08-11) -->
      <div class="hotspot" style="left: 38.5%; top: 20%; width: 7.5%; height: 12%;" onclick="triggerModuleReport('module', 'Liquidity Map', '04. Liquidity & Order Flow', 42, 26)">
        <span class="hotspot-tip">04. Liquidity &amp; Order Flow</span>
      </div>
      <div class="hotspot" style="left: 44.5%; top: 17%; width: 7.5%; height: 12%;" onclick="triggerModuleReport('module', 'S/R Zones', '05. Structure & S/R Zones', 48, 23)">
        <span class="hotspot-tip">05. Structure &amp; S/R Zones</span>
      </div>
      <div class="hotspot" style="left: 50.5%; top: 17%; width: 7.5%; height: 12%;" onclick="triggerModuleReport('module', 'Volatility Regime', '06. Volatility Predictor', 54, 23)">
        <span class="hotspot-tip">06. Volatility Predictor</span>
      </div>
      <div class="hotspot" style="left: 56%; top: 21%; width: 7.5%; height: 12%;" onclick="triggerModuleReport('module', 'SMC Research', '08. SMC Structure Analyst', 59.5, 27)">
        <span class="hotspot-tip">08. SMC Structure Analyst</span>
      </div>
      <div class="hotspot" style="left: 62%; top: 25%; width: 8%; height: 13%;" onclick="triggerModuleReport('module', 'Session Timing', '09. Macro Calendar & Session', 66, 31)">
        <span class="hotspot-tip">09. Macro Calendar &amp; Session</span>
      </div>
      <div class="hotspot" style="left: 45.5%; top: 73%; width: 9%; height: 11%;" onclick="triggerModuleReport('module', 'Knowledge Base', '10. Knowledge Base & Memory', 50, 78)">
        <span class="hotspot-tip">10. Knowledge Base &amp; Memory</span>
      </div>
      <div class="hotspot" style="left: 66.5%; top: 30%; width: 7.5%; height: 12%;" onclick="triggerModuleReport('module', 'Self Evaluator', '11. Self-Learning Advisor', 70, 36)">
        <span class="hotspot-tip">11. Self-Learning Advisor</span>
      </div>

      <!-- 5. Right Wall Research Analysts (12-15) -->
      <div class="hotspot" style="left: 72%; top: 35%; width: 8.5%; height: 14%;" onclick="triggerModuleReport('module', 'Drawdown Guard', '12. Risk & Exposure Guard', 76, 42)">
        <span class="hotspot-tip">12. Risk &amp; Exposure Guard</span>
      </div>
      <div class="hotspot" style="left: 78.5%; top: 39%; width: 8.5%; height: 14%;" onclick="triggerModuleReport('module', 'Trade Lessons', '13. Strategy Optimizer', 83, 46)">
        <span class="hotspot-tip">13. Strategy Optimizer</span>
      </div>
      <div class="hotspot" style="left: 81%; top: 55%; width: 8%; height: 12%;" onclick="triggerModuleReport('module', 'Spread & Slippage', '14. Execution Auditor', 85, 61)">
        <span class="hotspot-tip">14. Execution Auditor</span>
      </div>
      <div class="hotspot" style="left: 85.5%; top: 43%; width: 9%; height: 15%;" onclick="triggerModuleReport('module', 'Backtest Audit', '15. Backtest & Simulation', 90, 50)">
        <span class="hotspot-tip">15. Backtest &amp; Simulation</span>
      </div>

      <!-- 6. Back-Left Glass Server Room & Watchdog -->
      <div class="hotspot" style="left: 25.5%; top: 18%; width: 15%; height: 30%;" onclick="triggerWatchdogReport(33, 35)">
        <span class="hotspot-tip">🛡️ Core Services &amp; Watchdog Server Room</span>
      </div>
    </div>
  </main>

  <aside class="report-drawer" id="reportDrawer">
    <div class="drawer-header">
      <span class="drawer-title" id="drawerTitle">Module Report</span>
      <button class="drawer-close" onclick="closeDrawer()">✕</button>
    </div>
    <div class="drawer-body" id="drawerBody">Loading live telemetry...</div>
    <div class="drawer-metrics" id="drawerMetrics"></div>
  </aside>

  <section class="studio-modal" id="studioModal">
    <div class="studio-frame" id="studioFrame">
      <img src="/static/hq/hq_two_babies.jpg?v=2" id="studioImg" alt="Baby CEO AI Studio" />
      <div class="ceo-reply-box">
        <span id="ceoReplyText">നമസ്കാരം നൗഫൽ! എങ്ങനെ സഹായിക്കണം? മലയാളത്തിൽ ചോദിക്കൂ.</span>
        <div style="display:flex; gap:6px; flex-shrink:0;">
          <button class="btn-studio-switch" onclick="switchStudioImage('two_babies')">2-Baby Desk</button>
          <button class="btn-studio-switch" onclick="switchStudioImage('speaking')">Close-Up Baby Mic</button>
          <button class="btn-studio-switch" onclick="closeStudio()">✕ HQ</button>
        </div>
      </div>

      <div class="eq-bars">
        <div class="eq-bar"></div><div class="eq-bar"></div><div class="eq-bar"></div>
        <div class="eq-bar"></div><div class="eq-bar"></div><div class="eq-bar"></div><div class="eq-bar"></div>
      </div>

      <div class="voice-bar">
        <button class="btn-mic" id="micBtn" onclick="toggleMalayalamMic()">🎤 മലയാളം Mic</button>
        <input type="text" id="malayalamInput" placeholder="മലയാളത്തിൽ / Manglish-ൽ ചോദ്യം ചോദിക്കൂ..."
               onkeydown="if(event.key==='Enter') askCeoMalayalam()" />
        <button class="btn-ask" onclick="askCeoMalayalam()">Ask &amp; Speak</button>
      </div>
    </div>
  </section>

  <script>
    let currentAudio = null;
    let currentAudioUrl = null;
    let activeRec = null;
    let lastHeard = '';

    // =========================================================================
    // LIVE CANVAS ANIMATION ENGINE:
    // 1. Animated Candlestick Charts on Workstation Monitors
    // 2. Pulsing Amber/Emerald Data Flow along Floor Conduits -> Central CEO
    // 3. On-Click Report Delivery Comet + Burst Ring at CEO Booth
    // =========================================================================
    const canvas = document.getElementById('liveHqCanvas');
    const ctx = canvas.getContext('2d');

    function resizeCanvas() {
      const rect = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.max(1, Math.floor(rect.width * dpr));
      canvas.height = Math.max(1, Math.floor(rect.height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    window.addEventListener('resize', resizeCanvas);
    resizeCanvas();

    // Monitor overlay rects (percent of 16:9 scene) for live animated candlestick overlays
    const monitors = [
      { x: 21.4, y: 52.0, w: 7.4, h: 4.0, skew: 0.24, seed: 1.1 },  // TG_SIGNAL
      { x: 35.8, y: 63.8, w: 8.4, h: 4.2, skew: 0.22, seed: 2.3 },  // SR_SHIFT
      { x: 55.6, y: 63.8, w: 8.4, h: 4.2, skew: -0.22, seed: 3.7 }, // EMA_PULL12
      { x: 70.6, y: 52.0, w: 7.4, h: 4.0, skew: -0.24, seed: 4.9 }, // AMD_SMC
      { x: 8.0,  y: 44.8, w: 4.4, h: 2.5, skew: -0.22, seed: 5.5 }, // Left 1
      { x: 14.3, y: 40.3, w: 4.4, h: 2.5, skew: -0.22, seed: 6.2 }, // Left 2
      { x: 20.6, y: 35.6, w: 4.4, h: 2.5, skew: -0.22, seed: 7.4 }, // Left 3
      { x: 74.0, y: 35.6, w: 4.4, h: 2.5, skew: 0.22, seed: 8.1 },  // Right 1
      { x: 80.5, y: 40.2, w: 4.4, h: 2.5, skew: 0.22, seed: 9.3 },  // Right 2
      { x: 87.0, y: 44.8, w: 4.4, h: 2.5, skew: 0.22, seed: 10.6 }  // Right 3
    ];

    // Floor conduit paths (percent coords) leading into the Central CEO Booth (50, 48)
    const conduits = [
      [[33, 44], [40, 48], [47, 48]],             // Server Room -> CEO
      [[27, 56], [35, 52], [44, 52], [48, 49]],   // TG_SIGNAL -> CEO
      [[41, 66], [45, 62], [49, 54]],             // SR_SHIFT -> CEO
      [[59, 66], [55, 62], [51, 54]],             // EMA_PULL12 -> CEO
      [[73, 56], [65, 52], [56, 52], [52, 49]],   // AMD_SMC -> CEO
      [[15, 50], [29, 54], [43, 50], [48, 48]],   // Left Lab -> CEO
      [[75, 41], [63, 47], [53, 48]],             // Right Lab -> CEO
      [[50, 26], [50, 36], [50, 45]]              // Top Lab -> CEO
    ];

    const conduitParticles = conduits.map((path, idx) => ({
      path,
      t: (idx * 0.17) % 1,
      speed: 0.0042 + (idx % 3) * 0.0011,
      color: idx === 0 ? '#34d399' : '#fbbf24'
    }));

    // Active report-delivery comets triggered on click
    const deliveries = [];
    const impactRings = [];

    function samplePath(pts, t, W, H) {
      const n = pts.length - 1;
      const seg = Math.min(n - 1, Math.floor(t * n));
      const localT = (t * n) - seg;
      const a = pts[seg], b = pts[seg + 1];
      return {
        x: (a[0] + (b[0] - a[0]) * localT) * W / 100,
        y: (a[1] + (b[1] - a[1]) * localT) * H / 100
      };
    }

    function launchReportDelivery(startX, startY) {
      deliveries.push({
        sx: startX, sy: startY,
        ex: 50, ey: 47,
        t: 0,
        trail: []
      });
    }

    let frameTick = 0;
    function renderLoop() {
      frameTick += 0.035;
      const rect = canvas.getBoundingClientRect();
      const W = rect.width;
      const H = rect.height;
      ctx.clearRect(0, 0, W, H);

      // 1. Live animated candlestick lines on workstation monitors
      for (let i = 0; i < monitors.length; i++) {
        const m = monitors[i];
        const mx = m.x * W / 100;
        const my = m.y * H / 100;
        const mw = m.w * W / 100;
        const mh = m.h * H / 100;
        ctx.save();
        ctx.translate(mx, my);
        ctx.transform(1, m.skew, 0, 1, 0, 0);

        const bars = 9;
        const step = mw / bars;
        for (let b = 0; b < bars; b++) {
          const wave = Math.sin(frameTick * 1.4 + m.seed + b * 0.72);
          const up = wave >= 0;
          const bh = Math.max(2, (0.28 + Math.abs(wave) * 0.58) * mh);
          const by = (mh - bh) * 0.5 + Math.cos(frameTick + b + m.seed) * (mh * 0.14);
          ctx.fillStyle = up ? 'rgba(52, 211, 153, 0.78)' : 'rgba(251, 191, 36, 0.78)';
          ctx.fillRect(b * step + 1, by, Math.max(1.5, step * 0.52), bh);
        }
        // Scanning highlight line across monitor
        const scanX = ((frameTick * 18 + m.seed * 11) % mw);
        ctx.fillStyle = 'rgba(254, 243, 199, 0.25)';
        ctx.fillRect(scanX, 0, 2, mh);
        ctx.restore();
      }

      // 2. Pulsing conduit data-flow particles toward Central CEO Booth
      for (const p of conduitParticles) {
        p.t = (p.t + p.speed) % 1;
        const pos = samplePath(p.path, p.t, W, H);
        const tail = samplePath(p.path, Math.max(0, p.t - 0.06), W, H);
        const grad = ctx.createLinearGradient(tail.x, tail.y, pos.x, pos.y);
        grad.addColorStop(0, 'rgba(245, 158, 11, 0)');
        grad.addColorStop(1, p.color);
        ctx.strokeStyle = grad;
        ctx.lineWidth = 2.4;
        ctx.beginPath();
        ctx.moveTo(tail.x, tail.y);
        ctx.lineTo(pos.x, pos.y);
        ctx.stroke();

        ctx.beginPath();
        ctx.arc(pos.x, pos.y, 3.1, 0, Math.PI * 2);
        ctx.fillStyle = '#fef3c7';
        ctx.shadowColor = p.color;
        ctx.shadowBlur = 12;
        ctx.fill();
        ctx.shadowBlur = 0;
      }

      // 3. Clicked Workstation -> CEO Booth Report Delivery Comets
      for (let i = deliveries.length - 1; i >= 0; i--) {
        const d = deliveries[i];
        d.t += 0.032;
        const ease = 1 - Math.pow(1 - Math.min(1, d.t), 3);
        const cx = (d.sx + (d.ex - d.sx) * ease) * W / 100;
        const cy = (d.sy + (d.ey - d.sy) * ease - Math.sin(ease * Math.PI) * 6.5) * H / 100;
        d.trail.push({ x: cx, y: cy });
        if (d.trail.length > 14) d.trail.shift();

        for (let j = 1; j < d.trail.length; j++) {
          ctx.strokeStyle = 'rgba(251, 191, 36,' + (j / d.trail.length) * 0.85 + ')';
          ctx.lineWidth = (j / d.trail.length) * 5;
          ctx.beginPath();
          ctx.moveTo(d.trail[j - 1].x, d.trail[j - 1].y);
          ctx.lineTo(d.trail[j].x, d.trail[j].y);
          ctx.stroke();
        }
        ctx.beginPath();
        ctx.arc(cx, cy, 5.5, 0, Math.PI * 2);
        ctx.fillStyle = '#ffffff';
        ctx.shadowColor = '#f59e0b';
        ctx.shadowBlur = 18;
        ctx.fill();
        ctx.shadowBlur = 0;

        if (d.t >= 1) {
          deliveries.splice(i, 1);
          impactRings.push({ x: d.ex * W / 100, y: d.ey * H / 100, r: 8, alpha: 1 });
        }
      }

      // 4. CEO Booth Delivery Impact Ripple Rings
      for (let i = impactRings.length - 1; i >= 0; i--) {
        const ring = impactRings[i];
        ring.r += 2.2;
        ring.alpha -= 0.032;
        if (ring.alpha <= 0) { impactRings.splice(i, 1); continue; }
        ctx.beginPath();
        ctx.arc(ring.x, ring.y, ring.r, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(251, 191, 36,' + ring.alpha + ')';
        ctx.lineWidth = 2.5;
        ctx.stroke();
      }

      requestAnimationFrame(renderLoop);
    }
    requestAnimationFrame(renderLoop);

    // =========================================================================
    // MALAYALAM VOICE AI & LIVE REPORT CONTROLS
    // =========================================================================
    function stopAudio() {
      if (currentAudio) { try { currentAudio.pause(); currentAudio.currentTime = 0; } catch (e) {} currentAudio = null; }
      if (currentAudioUrl) { try { URL.revokeObjectURL(currentAudioUrl); } catch (e) {} currentAudioUrl = null; }
      if ('speechSynthesis' in window) { try { window.speechSynthesis.cancel(); } catch (e) {} }
      document.getElementById('studioFrame').classList.remove('talking');
      document.getElementById('ceoAura').classList.remove('speaking');
      document.getElementById('boothEq').classList.remove('speaking');
    }

    function speakMalayalam(text, ttsUrl) {
      stopAudio();
      document.getElementById('studioFrame').classList.add('talking');
      document.getElementById('ceoAura').classList.add('speaking');
      document.getElementById('boothEq').classList.add('speaking');
      const src = ttsUrl || ('/api/tts?lang=ml&text=' + encodeURIComponent(String(text || '').slice(0, 800)));
      fetch(src, { cache: 'no-store' })
        .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.blob(); })
        .then(blob => {
          if (!blob || blob.size < 200) throw new Error('Empty audio');
          currentAudioUrl = URL.createObjectURL(blob);
          currentAudio = new Audio(currentAudioUrl);
          currentAudio.onended = stopAudio;
          currentAudio.onerror = () => fallbackTts(text);
          const p = currentAudio.play();
          if (p && p.catch) p.catch(() => fallbackTts(text));
        })
        .catch(() => fallbackTts(text));
    }

    function fallbackTts(text) {
      if (!('speechSynthesis' in window)) { stopAudio(); return; }
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = 'ml-IN';
      utter.rate = 0.98;
      utter.onend = utter.onerror = stopAudio;
      window.speechSynthesis.speak(utter);
    }

    async function triggerModuleReport(kind, backendName, displayTitle, startX, startY) {
      launchReportDelivery(startX, startY);
      document.getElementById('drawerTitle').textContent = displayTitle;
      document.getElementById('drawerBody').textContent = '⏳ ലൈവ് റിപ്പോർട്ട് CEO ബൂത്തിലേക്ക് അയക്കുന്നു...';
      document.getElementById('drawerMetrics').innerHTML = '';
      document.getElementById('reportDrawer').classList.add('active');
      try {
        const res = await fetch('/api/hq-module-report', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ kind: kind, name: backendName, lang: 'ml' })
        });
        const data = await res.json();
        document.getElementById('drawerBody').textContent = data.answer || data.summary || 'No report';
        const kvs = data.metrics || [];
        document.getElementById('drawerMetrics').innerHTML = kvs.slice(0, 4).map(m =>
          '<div class="drawer-kv"><span>' + m.key + '</span><strong>' + m.val + '</strong></div>'
        ).join('');
        speakMalayalam(data.answer || data.summary, data.tts_url);
      } catch (e) {
        document.getElementById('drawerBody').textContent = '⚠️ Error loading live report: ' + e;
      }
    }

    async function triggerWatchdogReport(startX, startY) {
      launchReportDelivery(startX, startY);
      document.getElementById('drawerTitle').textContent = 'CORE SERVICES & WATCHDOG';
      document.getElementById('drawerBody').textContent = '⏳ സിസ്റ്റം സ്റ്റാറ്റസ് പരിശോധിക്കുന്നു...';
      document.getElementById('drawerMetrics').innerHTML = '';
      document.getElementById('reportDrawer').classList.add('active');
      try {
        const res = await fetch('/api/hq-ask', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ question: 'ലാപ്ടോപ്പ് ബാറ്ററിയും വാച്ച്ഡോഗ് സ്റ്റാറ്റസും പറയൂ', lang: 'ml' })
        });
        const data = await res.json();
        document.getElementById('drawerBody').textContent = data.answer;
        speakMalayalam(data.answer, data.tts_url);
      } catch (e) {
        document.getElementById('drawerBody').textContent = '⚠️ Watchdog status error.';
      }
    }

    function closeDrawer() { document.getElementById('reportDrawer').classList.remove('active'); }
    function openStudio(mode) { switchStudioImage(mode || 'two_babies'); document.getElementById('studioModal').classList.add('active'); }
    function closeStudio() { document.getElementById('studioModal').classList.remove('active'); stopAudio(); }
    function switchStudioImage(mode) {
      document.getElementById('studioImg').src =
        mode === 'speaking' ? '/static/hq/hq_ceo_speaking.jpg?v=2' : '/static/hq/hq_two_babies.jpg?v=2';
    }

    async function askCeoMalayalam() {
      const input = document.getElementById('malayalamInput');
      const query = input.value.trim();
      if (!query) return;
      input.value = '';
      switchStudioImage('speaking');
      const replyBox = document.getElementById('ceoReplyText');
      replyBox.textContent = '⏳ ചിന്തിക്കുന്നു...';
      try {
        const res = await fetch('/api/hq-ask', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ question: query, lang: 'ml' })
        });
        const data = await res.json();
        if (data && data.ok && data.answer) {
          replyBox.textContent = data.answer;
          speakMalayalam(data.answer, data.tts_url);
        }
      } catch (e) {
        replyBox.textContent = '⚠️ Connection error calling /api/hq-ask.';
      }
    }

    function toggleMalayalamMic() {
      const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SpeechRec) { alert('ഈ ബ്രൗസറിൽ വോയിസ് ഇൻപുട്ട് ലഭ്യമല്ല; താഴെ ടൈപ്പ് ചെയ്ത് Ask & Speak അമർത്തുക.'); return; }
      const btn = document.getElementById('micBtn');
      if (activeRec) { try { activeRec.stop(); } catch (e) {} return; }
      stopAudio();
      lastHeard = '';
      const rec = new SpeechRec();
      activeRec = rec;
      rec.lang = 'ml-IN';
      rec.interimResults = true;
      btn.classList.add('listening');
      rec.onresult = (event) => {
        let t = '';
        for (let i = 0; i < event.results.length; i++) t += event.results[i][0].transcript + ' ';
        lastHeard = t.trim();
        document.getElementById('malayalamInput').value = lastHeard;
      };
      rec.onend = rec.onerror = () => {
        activeRec = null;
        btn.classList.remove('listening');
        if (lastHeard) {
          document.getElementById('malayalamInput').value = lastHeard;
          lastHeard = '';
          askCeoMalayalam();
        }
      };
      rec.start();
    }

    async function refreshTopStrip() {
      try {
        const r = await fetch('/api/command-deck', { cache: 'no-store' });
        if (!r.ok) return;
        const d = await r.json();
        const wd = d.watchdog || {};
        const engs = (d.self_learning_proposals || {}).engine_performance || [];
        let pnl = 0;
        const byMagic = {};
        for (const e of engs) {
          const np = Number(e.net_pnl || 0);
          pnl += np;
          byMagic[String(e.magic || '')] = np;
        }
        document.getElementById('liveSvcBadge').textContent = (wd.services_running || 5) + '/' + (wd.services_total || 5) + ' SERVICES LIVE';
        document.getElementById('livePnl').textContent = '7d P&L: ' + (pnl >= 0 ? '+' : '') + '$' + pnl.toFixed(2);
        const fmt = (v) => (v >= 0 ? '+$' : '-$') + Math.abs(v).toFixed(2);
        if (byMagic['270004'] !== undefined) document.getElementById('pillTg').textContent = fmt(byMagic['270004']);
        if (byMagic['270002'] !== undefined) document.getElementById('pillSr').textContent = fmt(byMagic['270002']);
        if (byMagic['270003'] !== undefined) document.getElementById('pillEma').textContent = fmt(byMagic['270003']);
        if (byMagic['270001'] !== undefined) document.getElementById('pillAmd').textContent = fmt(byMagic['270001']);
      } catch (e) {}
    }
    refreshTopStrip();
    setInterval(refreshTopStrip, 12000);
  </script>
</body>
</html>"""
