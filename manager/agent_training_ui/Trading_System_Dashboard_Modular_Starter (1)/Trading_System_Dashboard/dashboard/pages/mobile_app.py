"""NOUFAL Streamlined Mobile App & Installable PWA (/mobile).

Read-only, mobile-first Obsidian & Burnt-Orange interface (#0D0A09 / #FF6B1A)
with large thumb-friendly touch targets, tap-to-open full-screen pages with
Back navigation, live MT5 multi-timeframe chart (1M/5M/15M/1H), 4-engine
status cards, @XAUUSDGOLDMASTER64 alert summary, Voice Briefing / AI Notes,
Balance & Equity, and Watchdog/Thermal status.
"""

from __future__ import annotations

import json

try:
    from dashboard.pages.command_deck import build_command_deck_payload
except ImportError:
    from pages.command_deck import build_command_deck_payload


def render_mobile_app_page() -> str:
    """Render the dedicated Mobile App / PWA page (/mobile)."""
    initial = build_command_deck_payload()
    initial_json = json.dumps(initial, default=str).replace("</", "<\\/")

    return f"""<!doctype html>
<html lang="en" data-skin="obsidian">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,viewport-fit=cover">
  <meta name="theme-color" content="#0D0A09">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
  <meta name="apple-mobile-web-app-title" content="NOUFAL">
  <meta name="mobile-web-app-capable" content="yes">
  <link rel="manifest" href="/manifest.json">
  <link rel="icon" type="image/svg+xml" href="/static/icon-noufal.svg">
  <link rel="apple-touch-icon" href="/static/hero_robot.png">
  <title>NOUFAL Mobile · Trading Command</title>
  <style>
    :root, [data-skin="obsidian"] {{
      --bg: #0D0A09;
      --card: #161210;
      --card-hi: #1F1916;
      --line: rgba(255, 140, 66, 0.24);
      --line-soft: rgba(255, 140, 66, 0.14);
      --orange: #FF6B1A;
      --amber: #FF8C42;
      --amber-soft: #FFB37A;
      --green: #22C55E;
      --red: #EF4444;
      --text: #FAFAFA;
      --muted: #B8A89E;
    }}
    [data-skin="cyan"] {{
      --bg: #050B14;
      --card: #0B1526;
      --card-hi: #11223A;
      --line: rgba(0, 229, 255, 0.26);
      --line-soft: rgba(0, 229, 255, 0.14);
      --orange: #00E5FF;
      --amber: #38BDF8;
      --amber-soft: #7DD3FC;
      --green: #22C55E;
      --red: #FB7185;
      --text: #F0F9FF;
      --muted: #94A3B8;
    }}
    [data-skin="emerald"] {{
      --bg: #050E0A;
      --card: #0B1B13;
      --card-hi: #122B20;
      --line: rgba(16, 185, 129, 0.28);
      --line-soft: rgba(16, 185, 129, 0.14);
      --orange: #10B981;
      --amber: #34D399;
      --amber-soft: #6EE7B7;
      --green: #34D399;
      --red: #F87171;
      --text: #ECFDF5;
      --muted: #9CA3AF;
    }}
    .m-skin-dots {{ display: inline-flex; align-items: center; gap: 4px; padding: 3px 6px; border-radius: 999px; border: 1px solid var(--line); background: rgba(0,0,0,0.35); }}
    .m-skin-dot {{ width: 11px; height: 11px; border-radius: 50%; border: 1.5px solid rgba(255,255,255,0.4); cursor: pointer; padding: 0; }}
    .m-skin-dot.active {{ border-color: #fff; box-shadow: 0 0 6px #fff; }}
    * {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
    html, body {{
      margin: 0; padding: 0; min-height: 100%; width: 100%; overflow-x: hidden;
      background:
        radial-gradient(circle at 80% 0%, rgba(255, 107, 26, 0.16), transparent 44%),
        var(--bg);
      color: var(--text);
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    }}
    body {{
      padding-top: env(safe-area-inset-top, 0px);
      padding-bottom: calc(74px + env(safe-area-inset-bottom, 0px));
    }}

    /* Sticky Top Header */
    .m-header {{
      position: sticky; top: 0; z-index: 40;
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      padding: 10px 14px;
      background: rgba(13, 10, 9, 0.94);
      border-bottom: 1px solid var(--line);
      backdrop-filter: blur(12px);
    }}
    .m-brand {{ display: flex; align-items: center; gap: 9px; font-weight: 800; font-size: 15px; letter-spacing: 0.4px; }}
    .m-logo {{
      width: 32px; height: 32px; border-radius: 9px;
      background: linear-gradient(135deg, var(--orange), var(--amber));
      color: #0D0A09; font-weight: 900; font-size: 15px;
      display: flex; align-items: center; justify-content: center;
      box-shadow: 0 0 16px rgba(255, 107, 26, 0.42);
    }}
    .m-pill {{
      font-size: 11px; font-weight: 700; padding: 4px 9px; border-radius: 999px;
      border: 1px solid var(--line); background: rgba(28, 22, 19, 0.9); color: var(--text);
      white-space: nowrap;
    }}
    .m-pill.green {{ border-color: rgba(34, 197, 94, 0.55); color: var(--green); background: rgba(34, 197, 94, 0.12); }}
    .m-pill.orange {{ border-color: rgba(255, 107, 26, 0.6); color: var(--amber-soft); background: rgba(255, 107, 26, 0.14); }}
    .m-pill.red {{ border-color: rgba(239, 68, 68, 0.7); color: #FCA5A5; background: rgba(239, 68, 68, 0.18); }}

    .m-page {{ display: none; padding: 12px 14px 18px; max-width: 680px; margin: 0 auto; }}
    .m-page.active {{ display: flex; flex-direction: column; gap: 12px; }}

    .m-subhead {{
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      padding-bottom: 4px;
    }}
    .m-back-btn {{
      display: inline-flex; align-items: center; gap: 6px;
      min-height: 40px; padding: 8px 14px; border-radius: 11px;
      border: 1px solid var(--line); background: var(--card); color: var(--text);
      font-size: 13px; font-weight: 700; cursor: pointer;
    }}
    .m-back-btn:active {{ transform: scale(0.97); }}

    .m-card {{
      background: linear-gradient(145deg, rgba(28, 22, 19, 0.95), rgba(16, 12, 10, 0.98));
      border: 1px solid var(--line); border-radius: 16px; padding: 14px;
      box-shadow: 0 10px 28px rgba(0, 0, 0, 0.45);
    }}
    .m-card.tap {{ cursor: pointer; transition: border-color .15s, transform .12s; }}
    .m-card.tap:active {{ transform: scale(0.985); border-color: var(--orange); }}

    .m-kicker {{ font-size: 10px; font-weight: 800; letter-spacing: 0.9px; text-transform: uppercase; color: var(--amber); }}
    .m-hero-val {{ font-size: 28px; font-weight: 800; margin: 4px 0 2px; color: #fff; }}
    .m-row {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
    .m-grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
    .m-grid-3 {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }}

    .m-tile {{
      min-height: 86px; display: flex; flex-direction: column; justify-content: space-between;
      background: linear-gradient(150deg, rgba(32, 24, 20, 0.96), rgba(17, 13, 11, 0.98));
      border: 1px solid var(--line); border-radius: 15px; padding: 12px;
      cursor: pointer; text-align: left; color: var(--text);
    }}
    .m-tile:active {{ transform: scale(0.97); border-color: var(--orange); }}
    .m-tile-ico {{ font-size: 20px; }}
    .m-tile-title {{ font-size: 14px; font-weight: 800; margin-top: 4px; }}
    .m-tile-sub {{ font-size: 11px; color: var(--muted); }}

    .m-btn {{
      min-height: 44px; padding: 10px 14px; border-radius: 12px;
      border: 1px solid var(--line); background: var(--card-hi); color: var(--text);
      font-size: 13px; font-weight: 700; cursor: pointer; text-decoration: none;
      display: inline-flex; align-items: center; justify-content: center; gap: 6px;
    }}
    .m-btn.orange {{
      background: linear-gradient(135deg, var(--orange), var(--amber));
      color: #0D0A09; border-color: transparent;
      box-shadow: 0 0 18px rgba(255, 107, 26, 0.38);
    }}
    .m-btn.sm {{ min-height: 38px; padding: 7px 11px; font-size: 12px; border-radius: 10px; }}

    .m-kpi {{ background: rgba(13, 10, 9, 0.8); border: 1px solid var(--line-soft); border-radius: 10px; padding: 8px; text-align: center; }}
    .m-kpi span {{ display: block; font-size: 10px; color: var(--muted); }}
    .m-kpi strong {{ display: block; font-size: 14px; margin-top: 2px; }}

    /* Live Mobile Chart */
    .m-chart-box {{
      width: 100%; height: 54vh; min-height: 300px; max-height: 520px;
      border-radius: 14px; overflow: hidden; border: 1px solid var(--line);
      background: #0B0807; position: relative;
    }}
    #mChartCanvas {{ width: 100%; height: 100%; display: block; }}
    .m-page.m-chart-fs {{
      position: fixed !important; inset: 0 !important; z-index: 9999 !important;
      width: 100vw !important; height: 100vh !important; max-width: 100vw !important;
      margin: 0 !important; padding: 8px !important; background: #0D0A09 !important;
      display: flex !important; flex-direction: column !important; gap: 8px !important;
    }}
    .m-page.m-chart-fs .m-chart-box {{
      flex: 1 1 auto !important; height: 100% !important; max-height: none !important; min-height: 0 !important;
    }}
    .m-page.m-chart-fs #mChartLevelsSummary {{
      display: none !important;
    }}

    /* Voice & Q&A */
    .m-note {{
      background: rgba(15, 11, 10, 0.92); border: 1px solid var(--line-soft);
      border-radius: 13px; padding: 12px; cursor: pointer;
    }}
    .m-note.speaking {{ border-color: var(--orange); background: rgba(255, 107, 26, 0.14); }}
    .m-input {{
      flex: 1; min-height: 44px; padding: 10px 12px; border-radius: 11px;
      border: 1px solid var(--line); background: #0B0807; color: var(--text); font-size: 14px; outline: none;
    }}
    .m-input:focus {{ border-color: var(--orange); }}

    /* Bottom Thumb Navigation Bar */
    .m-nav {{
      position: fixed; left: 0; right: 0; bottom: 0; z-index: 50;
      display: grid; grid-template-columns: repeat(5, 1fr);
      padding: 6px 6px calc(6px + env(safe-area-inset-bottom, 0px));
      background: rgba(13, 10, 9, 0.97);
      border-top: 1px solid var(--line);
      backdrop-filter: blur(14px);
    }}
    .m-nav-btn {{
      min-height: 52px; border: none; background: transparent; color: var(--muted);
      display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px;
      font-size: 10px; font-weight: 700; cursor: pointer; border-radius: 11px;
    }}
    .m-nav-btn .ico {{ font-size: 18px; line-height: 1; }}
    .m-nav-btn.active {{ color: #fff; background: rgba(255, 107, 26, 0.22); }}
    .m-install-bar {{ display: none; }}
    .m-install-bar.show {{ display: flex; align-items: center; justify-content: space-between; gap: 10px; }}
  </style>
</head>
<body>
  <header class="m-header">
    <div class="m-brand">
      <div class="m-logo">N</div>
      <div>
        <div>NOUFAL</div>
        <div id="mSubStatus" style="font-size:10px;color:var(--muted);font-weight:600;">DEMO ONLY · LIVE</div>
      </div>
    </div>
    <div style="display:flex;align-items:center;gap:5px;">
      <div class="m-skin-dots" role="group" aria-label="Theme Switcher">
        <button type="button" class="m-skin-dot active" data-skin="obsidian" style="background:#FF6B1A;" title="Obsidian"></button>
        <button type="button" class="m-skin-dot" data-skin="cyan" style="background:#00E5FF;" title="Cyan"></button>
        <button type="button" class="m-skin-dot" data-skin="emerald" style="background:#10B981;" title="Emerald"></button>
      </div>
      <span id="mThermalPill" class="m-pill green">🌡 NORMAL</span>
      <span id="mWatchdogPill" class="m-pill green">● ARMED</span>
    </div>
  </header>

  <!-- PAGE 1: MOBILE HOME -->
  <main class="m-page active" id="page-home">
    <div class="m-card m-install-bar" id="installBanner">
      <div>
        <div class="m-kicker">INSTALL STANDALONE APP</div>
        <div style="font-size:12px;color:var(--muted);margin-top:2px;">Add NOUFAL to your Home Screen for full-screen access.</div>
      </div>
      <button type="button" class="m-btn orange sm" id="btnInstallPwa">📲 Install</button>
    </div>

    <article class="m-card tap" id="cardBalanceHero">
      <div class="m-row">
        <span class="m-kicker">MT5 DEMO EQUITY</span>
        <span id="mDemoTag" class="m-pill green">VERIFIED DEMO</span>
      </div>
      <div class="m-hero-val" id="mEquityVal">—</div>
      <div class="m-grid-3" style="margin-top:10px;">
        <div class="m-kpi"><span>Balance</span><strong id="mBalVal">—</strong></div>
        <div class="m-kpi"><span>Free Margin</span><strong id="mMarginVal">—</strong></div>
        <div class="m-kpi"><span>Open P/L</span><strong id="mFloatVal">—</strong></div>
      </div>
    </article>

    <div class="m-grid-2">
      <button type="button" class="m-tile" data-go="chart">
        <div class="m-tile-ico">📈</div>
        <div>
          <div class="m-tile-title">Live MT5 Chart</div>
          <div class="m-tile-sub" id="mHomeChartSub">XAUUSDm · 1M–1H</div>
        </div>
      </button>
      <button type="button" class="m-tile" data-go="engines">
        <div class="m-tile-ico">⚡</div>
        <div>
          <div class="m-tile-title">4 Engines</div>
          <div class="m-tile-sub" id="mHomeEngSub">4/4 Active Demo</div>
        </div>
      </button>
      <button type="button" class="m-tile" data-go="alerts">
        <div class="m-tile-ico">📡</div>
        <div>
          <div class="m-tile-title">TG Signals</div>
          <div class="m-tile-sub" id="mHomeTgSub">@XAUUSDGOLDMASTER64</div>
        </div>
      </button>
      <button type="button" class="m-tile" data-go="voice">
        <div class="m-tile-ico">🔊</div>
        <div>
          <div class="m-tile-title">Voice Briefing</div>
          <div class="m-tile-sub" id="mHomeVoiceSub">8 AI Notes + Q&amp;A</div>
        </div>
      </button>
    </div>

    <div class="m-card">
      <div class="m-row" style="margin-bottom:8px;">
        <span class="m-kicker">4 ENGINE UNITS (TAP FOR TRADES)</span>
        <a href="/command-deck" style="font-size:11px;color:var(--amber);text-decoration:none;font-weight:700;">Desktop ↗</a>
      </div>
      <div id="mHomeEngineList" style="display:flex;flex-direction:column;gap:8px;"></div>
    </div>
  </main>

  <!-- PAGE 2: FULL-SCREEN LIVE MT5 CHART -->
  <section class="m-page" id="page-chart">
    <div class="m-subhead">
      <button type="button" class="m-back-btn" data-go="home">← Back</button>
      <div style="display:flex;align-items:center;gap:6px;">
        <span id="mChartBidAsk" class="m-pill orange">Bid — / Ask —</span>
        <button type="button" class="m-btn sm orange" id="mChartFsBtn">⛶ Full</button>
      </div>
    </div>
    <div class="m-row" style="flex-wrap:wrap;">
      <div style="display:flex;gap:6px;">
        <button type="button" class="m-btn sm orange" id="mSymXau">XAUUSDm</button>
        <button type="button" class="m-btn sm" id="mSymBtc">BTCUSDm</button>
      </div>
      <div style="display:flex;gap:5px;">
        <button type="button" class="m-btn sm m-tf" data-tf="M1">1M</button>
        <button type="button" class="m-btn sm m-tf orange" data-tf="M5">5M</button>
        <button type="button" class="m-btn sm m-tf" data-tf="M15">15M</button>
        <button type="button" class="m-btn sm m-tf" data-tf="H1">1H</button>
      </div>
    </div>
    <div class="m-chart-box">
      <canvas id="mChartCanvas"></canvas>
    </div>
    <div class="m-card" id="mChartLevelsSummary" style="font-size:12px;color:var(--muted);line-height:1.5;">
      Loading live MT5 candles &amp; key levels...
    </div>
  </section>

  <!-- PAGE 3: FULL-SCREEN 4 ENGINES -->
  <section class="m-page" id="page-engines">
    <div class="m-subhead">
      <button type="button" class="m-back-btn" data-go="home">← Back</button>
      <span class="m-pill green">4 ENGINES · DEMO ONLY</span>
    </div>
    <div id="mEnginesFullList" style="display:flex;flex-direction:column;gap:10px;"></div>
  </section>

  <!-- PAGE 3B: FULL-SCREEN SINGLE ENGINE DETAIL -->
  <section class="m-page" id="page-engine-detail">
    <div class="m-subhead">
      <button type="button" class="m-back-btn" data-go="engines">← Back to Engines</button>
      <span id="mEngDetailMagic" class="m-pill orange">MAGIC</span>
    </div>
    <div id="mEngDetailBody" style="display:flex;flex-direction:column;gap:10px;"></div>
  </section>

  <!-- PAGE 4: FULL-SCREEN TG ALERTS -->
  <section class="m-page" id="page-alerts">
    <div class="m-subhead">
      <button type="button" class="m-back-btn" data-go="home">← Back</button>
      <span id="mTgStatePill" class="m-pill green">@XAUUSDGOLDMASTER64</span>
    </div>
    <div id="mTgAlertsList" style="display:flex;flex-direction:column;gap:10px;"></div>
  </section>

  <!-- PAGE 5: FULL-SCREEN VOICE BRIEFING & AI Q&A -->
  <section class="m-page" id="page-voice">
    <div class="m-subhead">
      <button type="button" class="m-back-btn" data-go="home">← Back</button>
      <span id="mTtsPill" class="m-pill orange">READY</span>
    </div>
    <div class="m-grid-3">
      <button type="button" class="m-btn orange sm" id="mBtnReadAll">▶ Read All</button>
      <button type="button" class="m-btn sm" id="mBtnPause">⏯ Pause</button>
      <button type="button" class="m-btn sm" id="mBtnStop">⏹ Stop</button>
    </div>
    <form id="mQaForm" style="display:flex;gap:8px;">
      <input id="mQaInput" class="m-input" type="text" placeholder="Ask about balance, Gold, S/R, liquidity, thermal..." autocomplete="off">
      <button type="submit" class="m-btn orange sm">Ask</button>
    </form>
    <div class="m-card" id="mQaAns" style="font-size:13px;line-height:1.45;border-left:3px solid var(--orange);">
      Tap any briefing card below to hear it spoken aloud, or ask a question above.
    </div>
    <div id="mNotesList" style="display:flex;flex-direction:column;gap:9px;"></div>
  </section>

  <!-- PAGE 6: FULL-SCREEN BALANCE & POSITIONS -->
  <section class="m-page" id="page-balance">
    <div class="m-subhead">
      <button type="button" class="m-back-btn" data-go="home">← Back</button>
      <span class="m-pill green">MT5 DEMO ACCOUNT</span>
    </div>
    <div id="mBalanceDetailBody" style="display:flex;flex-direction:column;gap:10px;"></div>
  </section>

  <!-- BOTTOM THUMB NAVIGATION -->
  <nav class="m-nav" aria-label="Mobile Navigation">
    <button type="button" class="m-nav-btn active" data-go="home"><span class="ico">🏠</span><span>Home</span></button>
    <button type="button" class="m-nav-btn" data-go="chart"><span class="ico">📈</span><span>Chart</span></button>
    <button type="button" class="m-nav-btn" data-go="engines"><span class="ico">⚡</span><span>Engines</span></button>
    <button type="button" class="m-nav-btn" data-go="alerts"><span class="ico">📡</span><span>Alerts</span></button>
    <button type="button" class="m-nav-btn" data-go="voice"><span class="ico">🔊</span><span>Voice</span></button>
  </nav>

  <script>
  (function () {{
    var STATE = {initial_json};
    var activePage = 'home';
    var chartSym = 'XAUUSDm';
    var chartTf = 'M5';
    var chartData = null;
    var chartTimer = null;
    var deferredPrompt = null;
    var readQueue = [];
    var isReadingAll = false;

    if ('serviceWorker' in navigator) {{
      navigator.serviceWorker.register('/sw.js').catch(function () {{}});
    }}
    function applyMobileSkin(s) {{
      var sk = (s === 'cyan' || s === 'emerald') ? s : 'obsidian';
      document.documentElement.setAttribute('data-skin', sk);
      try {{ localStorage.setItem('noufal_hq_skin', sk); }} catch (e) {{}}
      document.querySelectorAll('.m-skin-dot').forEach(function (b) {{
        b.classList.toggle('active', b.getAttribute('data-skin') === sk);
      }});
    }}
    try {{ var msv = localStorage.getItem('noufal_hq_skin'); if (msv) applyMobileSkin(msv); }} catch (e) {{}}
    document.querySelectorAll('.m-skin-dot').forEach(function (b) {{
      b.addEventListener('click', function () {{ applyMobileSkin(this.getAttribute('data-skin')); }});
    }});
    window.addEventListener('beforeinstallprompt', function (e) {{
      e.preventDefault();
      deferredPrompt = e;
      var b = document.getElementById('installBanner');
      if (b) b.classList.add('show');
    }});
    document.getElementById('btnInstallPwa').addEventListener('click', function () {{
      if (!deferredPrompt) return;
      deferredPrompt.prompt();
      deferredPrompt.userChoice.finally(function () {{
        deferredPrompt = null;
        document.getElementById('installBanner').classList.remove('show');
      }});
    }});

    function esc(s) {{
      return String(s == null ? '' : s).replace(/[&<>\"']/g, function (c) {{
        return {{'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":'&#39;'}}[c];
      }});
    }}
    function fmt(v, d) {{
      if (v == null || v === '' || isNaN(Number(v))) return '—';
      return Number(v).toLocaleString(undefined, {{ minimumFractionDigits: d, maximumFractionDigits: d }});
    }}

    function goPage(name) {{
      activePage = name;
      document.querySelectorAll('.m-page').forEach(function (p) {{
        p.classList.toggle('active', p.id === 'page-' + name);
      }});
      var navMap = {{ 'engine-detail': 'engines', 'balance': 'home' }};
      var navKey = navMap[name] || name;
      document.querySelectorAll('.m-nav-btn').forEach(function (b) {{
        b.classList.toggle('active', b.getAttribute('data-go') === navKey);
      }});
      window.scrollTo(0, 0);
      if (name === 'chart') startMobileChart();
      if (name === 'alerts') loadTgAlerts();
    }}

    document.querySelectorAll('[data-go]').forEach(function (el) {{
      el.addEventListener('click', function () {{ goPage(this.getAttribute('data-go')); }});
    }});
    document.getElementById('cardBalanceHero').addEventListener('click', function () {{ goPage('balance'); }});

    function openEngineDetail(source) {{
      var b = (STATE.engines || []).find(function (x) {{ return x.source === source; }});
      if (!b) return;
      var wr = b.win_rate_pct != null ? (b.win_rate_pct.toFixed(1) + '%') : '—';
      var net = Number(b.floating_pnl || 0) + Number(b.realized_pnl || 0);
      document.getElementById('mEngDetailMagic').textContent = 'MAGIC ' + b.magic;
      var trHtml = (b.trades || []).length
        ? (b.trades || []).map(function (t) {{
            return '<div class="m-card" style="padding:11px;">'
              + '<div class="m-row"><strong>' + esc(t.symbol) + ' · ' + esc(t.side) + '</strong><span class="m-pill ' + (Number(t.profit || 0) >= 0 ? 'green' : 'red') + '">' + fmt(t.profit, 2) + '</span></div>'
              + '<div style="font-size:12px;color:var(--muted);margin-top:4px;">Status: <strong>' + esc(t.status) + '</strong> · Entry: ' + fmt(t.entry, 2) + ' · SL: ' + fmt(t.stop_loss, 2) + ' · TP: ' + fmt(t.take_profit, 2) + '</div>'
              + '<div style="font-size:11px;color:var(--muted);margin-top:2px;">Ticket #' + esc(t.ticket) + ' · ' + esc(t.time) + '</div></div>';
          }}).join('')
        : '<div class="m-card" style="color:var(--muted);font-size:13px;">No Demo trades taken by this engine yet (last 7 days).</div>';
      document.getElementById('mEngDetailBody').innerHTML =
        '<div class="m-card">'
        + '<div class="m-kicker">' + esc(b.source) + ' · ' + esc(b.run_mode) + '</div>'
        + '<div style="font-size:19px;font-weight:800;margin:4px 0;">' + esc(b.engine) + '</div>'
        + '<div style="font-size:12px;color:var(--muted);margin-bottom:10px;">' + esc(b.label) + '</div>'
        + '<div class="m-grid-3">'
        + '<div class="m-kpi"><span>Trades</span><strong>' + esc(b.total_trades) + '</strong></div>'
        + '<div class="m-kpi"><span>TP / SL</span><strong><span style="color:var(--green)">' + esc(b.tp_hits) + '</span> / <span style="color:var(--red)">' + esc(b.sl_hits) + '</span></strong></div>'
        + '<div class="m-kpi"><span>WR / Net</span><strong>' + esc(wr) + ' · ' + fmt(net, 2) + '</strong></div>'
        + '</div></div>' + trHtml;
      goPage('engine-detail');
    }}

    function renderState() {{
      var acc = STATE.account || {{}};
      var wd = STATE.watchdog || {{}};
      var th = STATE.thermal || {{}};
      var fp = Number(acc.floating_profit || 0);

      document.getElementById('mSubStatus').textContent = (acc.server || 'MT5 Demo') + ' · DEMO ONLY';
      document.getElementById('mEquityVal').textContent = fmt(acc.equity, 2) + ' ' + (acc.currency || 'USD');
      document.getElementById('mBalVal').textContent = fmt(acc.balance, 2);
      document.getElementById('mMarginVal').textContent = fmt(acc.margin_free, 2);
      var fEl = document.getElementById('mFloatVal');
      fEl.textContent = fmt(fp, 2);
      fEl.style.color = fp >= 0 ? 'var(--green)' : 'var(--red)';

      var wdEl = document.getElementById('mWatchdogPill');
      wdEl.className = 'm-pill ' + (wd.armed ? 'green' : 'orange');
      wdEl.textContent = wd.armed ? '● ARMED' : '○ STANDBY';

      var thEl = document.getElementById('mThermalPill');
      var tSt = String(th.status || 'NORMAL').toUpperCase();
      thEl.className = 'm-pill ' + (tSt === 'THERMAL_PAUSED' ? 'red' : (tSt === 'WARM' ? 'orange' : 'green'));
      var tTxt = (typeof th.temp_c === 'number') ? (th.temp_c.toFixed(0) + '°C') : ('CPU ' + (th.cpu_load_pct != null ? th.cpu_load_pct + '%' : '—'));
      thEl.textContent = (tSt === 'THERMAL_PAUSED' ? '🔥 ' : '🌡 ') + tTxt + (th.battery_pct != null ? (' · ' + th.battery_pct + '%') : '');

      var engs = STATE.engines || [];
      var liveCnt = engs.filter(function (e) {{ return e.runner_active; }}).length;
      document.getElementById('mHomeEngSub').textContent = liveCnt + '/4 Live Demo';
      document.getElementById('mHomeVoiceSub').textContent = (STATE.notes || []).length + ' AI Notes + TTS';

      var engCardsHtml = engs.map(function (b) {{
        var net = Number(b.floating_pnl || 0) + Number(b.realized_pnl || 0);
        return '<article class="m-card tap" data-eng="' + esc(b.source) + '" style="padding:12px;">'
          + '<div class="m-row"><div><strong style="font-size:14px;">' + esc(b.engine) + '</strong> <span style="font-size:11px;color:var(--muted);">#' + esc(b.magic) + '</span></div>'
          + '<span class="m-pill ' + (b.runner_active ? 'green' : '') + '">' + (b.runner_active ? esc(b.run_mode) : 'IDLE') + '</span></div>'
          + '<div class="m-row" style="margin-top:6px;font-size:12px;color:var(--muted);">'
          + '<span>Trades: <strong style="color:#fff">' + esc(b.total_trades) + '</strong> (TP ' + esc(b.tp_hits) + ' / SL ' + esc(b.sl_hits) + ')</span>'
          + '<strong style="color:' + (net >= 0 ? 'var(--green)' : 'var(--red)') + '">' + fmt(net, 2) + ' →</strong></div></article>';
      }}).join('');
      document.getElementById('mHomeEngineList').innerHTML = engCardsHtml;
      document.getElementById('mEnginesFullList').innerHTML = engCardsHtml;
      document.querySelectorAll('[data-eng]').forEach(function (el) {{
        el.addEventListener('click', function () {{ openEngineDetail(this.getAttribute('data-eng')); }});
      }});

      // Voice Notes
      document.getElementById('mNotesList').innerHTML = (STATE.notes || []).map(function (n) {{
        return '<article class="m-note" data-nid="' + esc(n.id) + '">'
          + '<div class="m-row"><span class="m-kicker">' + esc(n.kicker) + '</span><span class="m-pill" style="font-size:9px;">' + esc(n.badge) + '</span></div>'
          + '<div style="font-size:14px;font-weight:800;margin:4px 0;">🔊 ' + esc(n.title) + '</div>'
          + '<div style="font-size:12px;color:var(--muted);line-height:1.45;">' + esc(n.summary) + '</div></article>';
      }}).join('');
      document.querySelectorAll('[data-nid]').forEach(function (el) {{
        el.addEventListener('click', function () {{
          isReadingAll = false;
          speakNote(this.getAttribute('data-nid'));
        }});
      }});

      // Balance & Positions Detail Page
      var pos = STATE.positions || [];
      document.getElementById('mBalanceDetailBody').innerHTML =
        '<div class="m-card"><div class="m-kicker">LIVE ACCOUNT TELEMETRY</div>'
        + '<div class="m-grid-2" style="margin-top:10px;">'
        + '<div class="m-kpi"><span>Balance</span><strong>' + fmt(acc.balance, 2) + '</strong></div>'
        + '<div class="m-kpi"><span>Equity</span><strong style="color:var(--green)">' + fmt(acc.equity, 2) + '</strong></div>'
        + '<div class="m-kpi"><span>Free Margin</span><strong>' + fmt(acc.margin_free, 2) + '</strong></div>'
        + '<div class="m-kpi"><span>Margin Level</span><strong style="color:var(--amber)">' + (acc.margin_level != null ? fmt(acc.margin_level, 1) + '%' : '—') + '</strong></div>'
        + '</div></div>'
        + '<div class="m-card"><div class="m-kicker" style="margin-bottom:8px;">OPEN DEMO POSITIONS (' + pos.length + ')</div>'
        + (pos.length ? pos.map(function (p) {{
            return '<div style="padding:8px 0;border-bottom:1px solid var(--line-soft);font-size:12px;">'
              + '<div class="m-row"><strong>' + esc(p.symbol) + ' · ' + esc(p.side) + ' (' + esc(p.source) + ')</strong><strong style="color:' + (Number(p.profit || 0) >= 0 ? 'var(--green)' : 'var(--red)') + '">' + fmt(p.profit, 2) + '</strong></div>'
              + '<div style="color:var(--muted);margin-top:2px;">Entry ' + fmt(p.price_open, 2) + ' · SL ' + fmt(p.stop_loss, 2) + ' · TP ' + fmt(p.take_profit, 2) + '</div></div>';
          }}).join('') : '<div style="font-size:12px;color:var(--muted);">No open Demo positions right now.</div>')
        + '</div>';
    }}

    // Voice TTS & Q&A
    function setTts(txt) {{ var e = document.getElementById('mTtsPill'); if (e) e.textContent = txt; }}
    function speak(text, onDone) {{
      if (!('speechSynthesis' in window)) {{ setTts('NO TTS'); if (onDone) onDone(); return; }}
      window.speechSynthesis.cancel();
      var u = new SpeechSynthesisUtterance(text);
      u.rate = 1.02;
      u.onstart = function () {{ setTts('SPEAKING'); }};
      u.onend = function () {{ setTts('READY'); if (onDone) onDone(); }};
      u.onerror = function () {{ setTts('READY'); if (onDone) onDone(); }};
      window.speechSynthesis.speak(u);
    }}
    function speakNote(id, onDone) {{
      var n = (STATE.notes || []).find(function (x) {{ return x.id === id; }});
      if (!n) return;
      document.querySelectorAll('.m-note').forEach(function (c) {{ c.classList.toggle('speaking', c.getAttribute('data-nid') === id); }});
      speak(n.speech || n.summary, function () {{
        if (!isReadingAll) document.querySelectorAll('.m-note').forEach(function (c) {{ c.classList.remove('speaking'); }});
        if (onDone) onDone();
      }});
    }}
    document.getElementById('mBtnReadAll').addEventListener('click', function () {{
      isReadingAll = true;
      readQueue = (STATE.notes || []).map(function (n) {{ return n.id; }});
      function next() {{
        if (!isReadingAll || !readQueue.length) {{ isReadingAll = false; return; }}
        speakNote(readQueue.shift(), next);
      }}
      next();
    }});
    document.getElementById('mBtnPause').addEventListener('click', function () {{
      if (!('speechSynthesis' in window)) return;
      if (window.speechSynthesis.paused) {{ window.speechSynthesis.resume(); setTts('SPEAKING'); }}
      else if (window.speechSynthesis.speaking) {{ window.speechSynthesis.pause(); setTts('PAUSED'); }}
    }});
    document.getElementById('mBtnStop').addEventListener('click', function () {{
      isReadingAll = false; readQueue = [];
      if ('speechSynthesis' in window) window.speechSynthesis.cancel();
      setTts('STOPPED');
    }});
    document.getElementById('mQaForm').addEventListener('submit', function (e) {{
      e.preventDefault();
      var inp = document.getElementById('mQaInput');
      var q = (inp.value || '').trim().toLowerCase();
      if (!q) return;
      var ans = 'Live Demo Equity: ' + fmt((STATE.account || {{}}).equity, 2) + '.';
      if (q.indexOf('liquid') !== -1 || q.indexOf('heat') !== -1) {{
        var n1 = (STATE.notes || []).find(function (x) {{ return x.id === 'liquidity_heatmap'; }});
        if (n1) ans = n1.speech;
      }} else if (q.indexOf('support') !== -1 || q.indexOf('resist') !== -1 || q.indexOf('s/r') !== -1) {{
        var n2 = (STATE.notes || []).find(function (x) {{ return x.id === 'sr_fields'; }});
        if (n2) ans = n2.speech;
      }} else if (q.indexOf('gold') !== -1 || q.indexOf('xau') !== -1 || q.indexOf('btc') !== -1 || q.indexOf('level') !== -1) {{
        var n3 = (STATE.notes || []).find(function (x) {{ return x.id === 'levels'; }});
        if (n3) ans = n3.speech;
      }} else if (q.indexOf('temp') !== -1 || q.indexOf('thermal') !== -1 || q.indexOf('cpu') !== -1 || q.indexOf('bat') !== -1) {{
        var th = STATE.thermal || {{}};
        ans = 'Laptop thermal status is ' + (th.status || 'NORMAL') + ', CPU ' + (th.cpu_load_pct || 0) + '%, power ' + (th.charging_state || 'AC') + ' (' + (th.battery_pct || '—') + '%).';
      }} else {{
        var n0 = (STATE.notes || []).find(function (x) {{ return x.id === 'portfolio'; }});
        if (n0) ans = n0.speech;
      }}
      document.getElementById('mQaAns').textContent = ans;
      speak(ans);
      inp.value = '';
    }});

    // Telegram Alerts Feed
    function loadTgAlerts() {{
      fetch('/api/tg-alerts', {{ cache: 'no-store' }})
        .then(function (r) {{ return r.ok ? r.json() : null; }})
        .then(function (d) {{
          if (!d) return;
          var evs = (d.events || []).slice().reverse();
          document.getElementById('mTgAlertsList').innerHTML = evs.length
            ? evs.slice(0, 15).map(function (ev) {{
                return '<div class="m-card" style="padding:12px;">'
                  + '<div class="m-row"><span class="m-kicker">' + esc(ev.event_type || 'MESSAGE') + '</span><span style="font-size:10px;color:var(--muted);">' + esc(String(ev.logged_at || '').slice(5, 19)) + '</span></div>'
                  + '<div style="font-size:13px;margin:5px 0;color:#fff;">' + esc(ev.raw_preview || ev.message || '—') + '</div>'
                  + '<div style="font-size:11px;color:var(--amber-soft);">' + esc(ev.reason || ev.status || '') + '</div></div>';
              }}).join('')
            : '<div class="m-card" style="color:var(--muted);font-size:13px;">Listening live to @XAUUSDGOLDMASTER64. New messages will appear here automatically.</div>';
        }}).catch(function () {{}});
    }}

    // Live Mobile MT5 Chart (M1 / M5 / M15 / H1)
    function drawMobileChart() {{
      var cv = document.getElementById('mChartCanvas');
      if (!cv || !chartData) return;
      var dpr = window.devicePixelRatio || 1;
      var w = cv.clientWidth || 360;
      var h = cv.clientHeight || 320;
      if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {{
        cv.width = Math.round(w * dpr);
        cv.height = Math.round(h * dpr);
      }}
      var ctx = cv.getContext('2d');
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);

      var candles = (chartData.candles || []).slice(-52);
      if (!candles.length) return;
      var lo = Infinity, hi = -Infinity;
      candles.forEach(function (c) {{ if (c.low < lo) lo = c.low; if (c.high > hi) hi = c.high; }});
      if (typeof chartData.bid === 'number') {{ lo = Math.min(lo, chartData.bid); hi = Math.max(hi, chartData.bid); }}
      var pad = Math.max((hi - lo) * 0.14, hi * 0.001);
      lo -= pad; hi += pad;
      var span = Math.max(hi - lo, 0.0001);
      var padL = 8, padR = 62, padT = 14, padB = 22;
      var plotW = Math.max(w - padL - padR, 40);
      var plotH = Math.max(h - padT - padB, 40);
      function yOf(p) {{ return padT + (1 - (p - lo) / span) * plotH; }}

      ctx.strokeStyle = 'rgba(255, 140, 66, 0.10)';
      ctx.fillStyle = '#9E8D83';
      ctx.font = '10px system-ui, sans-serif';
      for (var g = 0; g <= 4; g++) {{
        var gy = padT + (g / 4) * plotH;
        ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(w - padR, gy); ctx.stroke();
        ctx.fillText((hi - (g / 4) * span).toFixed(2), w - padR + 4, gy + 3);
      }}

      var mc = chartData.market_context || {{}};
      (mc.resistance_zones || []).slice(0, 2).forEach(function (z) {{
        var y1 = yOf(z.zone_high), y2 = yOf(z.zone_low);
        if (y2 >= padT && y1 <= h - padB) {{
          ctx.fillStyle = 'rgba(239, 68, 68, 0.16)';
          ctx.fillRect(padL, y1, plotW, Math.max(6, y2 - y1));
        }}
      }});
      (mc.support_zones || []).slice(0, 2).forEach(function (z) {{
        var y1 = yOf(z.zone_high), y2 = yOf(z.zone_low);
        if (y2 >= padT && y1 <= h - padB) {{
          ctx.fillStyle = 'rgba(34, 197, 94, 0.16)';
          ctx.fillRect(padL, y1, plotW, Math.max(6, y2 - y1));
        }}
      }});

      var stepX = plotW / Math.max(candles.length + 1, 2);
      var bw = Math.max(2, Math.min(stepX * 0.65, 9));
      candles.forEach(function (c, i) {{
        var cx = padL + (i + 0.5) * stepX;
        var col = c.close >= c.open ? '#22C55E' : '#EF4444';
        ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineWidth = 1.2;
        ctx.beginPath(); ctx.moveTo(cx, yOf(c.high)); ctx.lineTo(cx, yOf(c.low)); ctx.stroke();
        var tY = yOf(Math.max(c.open, c.close)), bY = yOf(Math.min(c.open, c.close));
        ctx.fillRect(cx - bw / 2, tY, bw, Math.max(1.6, bY - tY));
        if (i % 12 === 0 || i === candles.length - 1) {{
          ctx.fillStyle = '#9E8D83';
          ctx.fillText(c.label || '', cx - 14, h - 6);
        }}
      }});

      if (typeof chartData.bid === 'number') {{
        var by = yOf(chartData.bid);
        ctx.save();
        ctx.strokeStyle = '#FF6B1A'; ctx.lineWidth = 1.4; ctx.setLineDash([4, 3]);
        ctx.beginPath(); ctx.moveTo(padL, by); ctx.lineTo(w - padR, by); ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = '#FF6B1A'; ctx.fillRect(w - padR + 2, by - 9, padR - 4, 18);
        ctx.fillStyle = '#0D0A09'; ctx.font = 'bold 10px system-ui, sans-serif';
        ctx.fillText(chartData.bid.toFixed(2), w - padR + 5, by + 4);
        ctx.restore();
      }}
    }}

    function fetchMobileChart() {{
      fetch('/api/chart-tutor?symbol=' + encodeURIComponent(chartSym) + '&tf=' + encodeURIComponent(chartTf), {{ cache: 'no-store' }})
        .then(function (r) {{ return r.ok ? r.json() : null; }})
        .then(function (d) {{
          if (!d) return;
          chartData = d;
          document.getElementById('mChartBidAsk').textContent = 'Bid ' + fmt(d.bid, 2) + ' / Ask ' + fmt(d.ask, 2);
          document.getElementById('mHomeChartSub').textContent = d.symbol + ' · ' + fmt(d.bid, 2);
          var mc = d.market_context || {{}};
          document.getElementById('mChartLevelsSummary').innerHTML =
            '<strong style="color:#fff;">' + esc(d.symbol) + ' (' + esc(d.timeframe) + ')</strong> · Today: ' + esc(mc.day_low) + '–' + esc(mc.day_high)
            + ' · PD: ' + esc(mc.pdl) + '–' + esc(mc.pdh)
            + '<div style="margin-top:4px;color:var(--amber-soft);">Live MT5 streaming every 2s · Green/Red bands = H4/H1 S/R Fields</div>';
          drawMobileChart();
        }}).catch(function () {{}});
    }}

    function startMobileChart() {{
      fetchMobileChart();
      if (!chartTimer) {{
        chartTimer = window.setInterval(function () {{
          if (activePage === 'chart') fetchMobileChart();
        }}, 2000);
      }}
    }}

    document.getElementById('mSymXau').addEventListener('click', function () {{
      chartSym = 'XAUUSDm'; this.classList.add('orange'); document.getElementById('mSymBtc').classList.remove('orange'); fetchMobileChart();
    }});
    document.getElementById('mSymBtc').addEventListener('click', function () {{
      chartSym = 'BTCUSDm'; this.classList.add('orange'); document.getElementById('mSymXau').classList.remove('orange'); fetchMobileChart();
    }});
    document.querySelectorAll('.m-tf').forEach(function (btn) {{
      btn.addEventListener('click', function () {{
        chartTf = this.getAttribute('data-tf');
        document.querySelectorAll('.m-tf').forEach(function (b) {{ b.classList.toggle('orange', b === btn); }});
        fetchMobileChart();
      }});
    }});
    function setMobileChartFs(on) {{
      var pg = document.getElementById('page-chart');
      var btn = document.getElementById('mChartFsBtn');
      if (!pg) return;
      pg.classList.toggle('m-chart-fs', Boolean(on));
      if (btn) btn.textContent = on ? '✕ Exit' : '⛶ Full';
      window.setTimeout(drawMobileChart, 60);
    }}
    document.getElementById('mChartFsBtn').addEventListener('click', function () {{
      var pg = document.getElementById('page-chart');
      setMobileChartFs(!(pg && pg.classList.contains('m-chart-fs')));
    }});
    document.addEventListener('keydown', function (e) {{
      if (e.key === 'Escape') setMobileChartFs(false);
    }});

    renderState();
    window.setInterval(function () {{
      fetch('/api/command-deck', {{ cache: 'no-store' }})
        .then(function (r) {{ return r.ok ? r.json() : null; }})
        .then(function (d) {{ if (d) {{ STATE = d; renderState(); }} }})
        .catch(function () {{}});
    }}, 8000);
  }})();
  </script>
</body>
</html>"""
