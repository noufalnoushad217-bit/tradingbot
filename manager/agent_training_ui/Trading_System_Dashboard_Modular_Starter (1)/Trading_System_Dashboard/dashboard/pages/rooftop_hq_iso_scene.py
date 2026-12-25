"""
NOUFAL TRADING SYSTEM — ISOMETRIC GLASS-WALLED RESEARCH HQ (100VW x 100VH)
==========================================================================
Single-viewport full-screen headquarters featuring:
  - Top Bar: Prominent "MAIN HOME" (/), Command Deck, DEMO_ONLY=True,
    5/5 SERVICES LIVE, live 7d P&L, and 3-skin theme switcher.
  - Centerpiece: Glass-enclosed "CENTRAL EXECUTIVE CEO OFFICE · MALAYALAM VOICE AI COMMAND"
    with anime/semi-human CEO character, desk microphone, animated soundwave equalizer,
    "എങ്ങനെ സഹായിക്കണം?" prompt bubble, and working Malayalam Ask & Speak voice + text.
  - Surrounding Stations: 4 Live Engines (TG_SIGNAL, SR_SHIFT, EMA_PULL12, AMD_SMC),
    Core Services / Watchdog Rack, and 15 numbered Research Lab workstations (#01-#15)
    connected by animated SVG pulsing data-flow conduits leading into the central CEO hub.
  - Every module & engine click calls POST /api/hq-module-report for real live Malayalam
    findings & spoken audio via /api/tts.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List


def build_isometric_hq_html(initial: Dict[str, Any], cubicles: List[Dict[str, str]]) -> str:
    initial_json = json.dumps(initial, default=str).replace("</", "<\\/")
    cubicles_json = json.dumps(cubicles).replace("</", "<\\/")

    return f"""<!doctype html>
<html lang="en" data-skin="obsidian">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>NOUFAL — Isometric Research HQ · Central CEO Voice Command</title>
  <style>
    :root {{
      --bg: #080605; --bg2: #140F0C; --panel: rgba(22, 16, 13, 0.94);
      --room: rgba(15, 11, 9, 0.90); --glass: rgba(255, 107, 26, 0.10);
      --line: rgba(255, 107, 26, 0.40); --line-soft: rgba(255, 107, 26, 0.18);
      --accent: #FF6B1A; --accent2: #FF944D; --accent-soft: #FFC299;
      --text: #FAFAFA; --muted: #A69A94; --green: #22C55E; --red: #EF4444;
      --sky: rgba(255, 107, 26, 0.18); --bevel: rgba(0,0,0,0.62);
    }}
    html[data-skin="cyber"] {{
      --bg: #040812; --bg2: #0C1526; --panel: rgba(10, 20, 36, 0.94);
      --room: rgba(8, 16, 30, 0.90); --glass: rgba(56, 189, 248, 0.10);
      --line: rgba(56, 189, 248, 0.42); --line-soft: rgba(56, 189, 248, 0.18);
      --accent: #38BDF8; --accent2: #818CF8; --accent-soft: #BAE6FD;
      --text: #F8FAFC; --muted: #94A3B8; --green: #22C55E; --red: #F43F5E;
      --sky: rgba(56, 189, 248, 0.20); --bevel: rgba(0,0,0,0.68);
    }}
    html[data-skin="emerald"] {{
      --bg: #040D09; --bg2: #0B1C15; --panel: rgba(10, 26, 20, 0.94);
      --room: rgba(7, 20, 15, 0.90); --glass: rgba(16, 185, 129, 0.10);
      --line: rgba(16, 185, 129, 0.42); --line-soft: rgba(16, 185, 129, 0.18);
      --accent: #10B981; --accent2: #34D399; --accent-soft: #A7F3D0;
      --text: #F0FDF4; --muted: #86B39F; --green: #4ADE80; --red: #FB7185;
      --sky: rgba(16, 185, 129, 0.20); --bevel: rgba(0,0,0,0.68);
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; width: 100vw; height: 100vh; overflow: hidden;
      background: var(--bg); color: var(--text);
      font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
      background-image:
        radial-gradient(ellipse 85% 42% at 50% 45%, var(--sky), transparent 72%),
        linear-gradient(30deg, rgba(255,255,255,0.015) 1px, transparent 1px),
        linear-gradient(150deg, rgba(255,255,255,0.015) 1px, transparent 1px);
      background-size: 100% 100%, 40px 24px, 40px 24px;
    }}

    /* SINGLE-VIEWPORT 100VW x 100VH */
    .hq-screen {{
      width: 100vw; height: 100vh; padding: 6px 8px; gap: 6px;
      display: grid; grid-template-rows: 42px minmax(0, 1fr); overflow: hidden;
    }}

    /* TOP BAR */
    .topbar {{
      display: flex; align-items: center; justify-content: space-between; gap: 6px;
      background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 0 10px;
      min-height: 0; overflow: hidden; z-index: 5;
    }}
    .brand {{ display: flex; align-items: center; gap: 6px; font-weight: 800; font-size: 11.5px; min-width: 0; overflow: hidden; }}
    .pill {{
      font-size: 9.5px; font-weight: 700; padding: 2px 7px; border-radius: 999px;
      border: 1px solid var(--line); background: rgba(0,0,0,0.45); color: var(--text); white-space: nowrap;
    }}
    .pill.green {{ border-color: rgba(34,197,94,0.65); color: var(--green); }}
    .pill.accent {{ border-color: var(--accent); color: var(--accent-soft); }}
    .controls {{ display: flex; align-items: center; gap: 5px; flex-shrink: 0; }}
    .btn {{
      border: 1px solid var(--line); background: rgba(255,255,255,0.06); color: var(--text);
      padding: 4px 9px; border-radius: 7px; font-size: 10.5px; font-weight: 700; cursor: pointer;
      text-decoration: none; display: inline-flex; align-items: center; gap: 4px; transition: 0.15s ease;
      white-space: nowrap;
    }}
    .btn:hover {{ border-color: var(--accent); background: rgba(255,255,255,0.14); }}
    .btn.primary {{ background: linear-gradient(135deg, var(--accent), var(--accent2)); color: #090706; border-color: transparent; font-weight: 800; }}
    .btn.home-btn {{ background: linear-gradient(135deg, var(--accent), var(--accent2)); color: #090706; border-color: transparent; font-weight: 900; padding: 5px 12px; letter-spacing: 0.3px; }}
    .btn.mic-live {{ background: #EF4444; color: #fff; border-color: #FCA5A5; animation: micPulse 1s infinite; }}
    @keyframes micPulse {{ 0%,100% {{ box-shadow: 0 0 0 0 rgba(239,68,68,0.75); }} 50% {{ box-shadow: 0 0 0 8px rgba(239,68,68,0); }} }}

    /* ISOMETRIC HQ FLOOR WITH ANIMATED DATA-FLOW CONDUIT OVERLAY */
    .floor-stage {{
      position: relative; width: 100%; height: 100%; min-height: 0; min-width: 0;
      display: grid;
      grid-template-rows: minmax(74px, 0.88fr) minmax(0, 2.45fr) minmax(74px, 0.88fr) minmax(74px, 0.88fr);
      gap: 7px;
    }}
    .conduit-bg {{
      position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; z-index: 0; opacity: 0.85;
    }}
    .flow-line {{
      fill: none; stroke: var(--line); stroke-width: 1.6; stroke-dasharray: 6 6;
      animation: flowDash 1.5s linear infinite;
    }}
    @keyframes flowDash {{ from {{ stroke-dashoffset: 24; }} to {{ stroke-dashoffset: 0; }} }}

    /* 15 NUMBERED ISOMETRIC RESEARCH LAB WORKSTATIONS */
    .analyst-row {{
      position: relative; z-index: 2;
      display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 7px; min-height: 0;
    }}
    .analyst-desk {{
      position: relative; background: linear-gradient(155deg, rgba(255,255,255,0.05), var(--room) 45%, rgba(0,0,0,0.68));
      border: 1px solid var(--line-soft); border-top: 2.5px solid var(--desk-col, var(--accent));
      border-bottom: 3px solid var(--bevel); border-radius: 10px;
      padding: 6px 8px; display: grid; grid-template-columns: 42px minmax(0, 1fr); gap: 7px;
      align-items: center; cursor: pointer; transition: 0.16s ease; min-height: 0; overflow: hidden;
      box-shadow: 0 5px 12px rgba(0,0,0,0.42);
    }}
    .analyst-desk:hover {{ border-color: var(--desk-col, var(--accent)); transform: translateY(-2px); box-shadow: 0 8px 18px rgba(0,0,0,0.55); }}
    .analyst-desk.pulsing {{ border-color: var(--green); box-shadow: 0 0 14px rgba(34,197,94,0.35); }}
    .desk-info {{ min-width: 0; display: flex; flex-direction: column; gap: 2px; }}
    .desk-top {{ display: flex; justify-content: space-between; align-items: center; gap: 4px; font-size: 10.5px; font-weight: 800; }}
    .desk-name {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
    .desk-meta {{ font-size: 9px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-family: Consolas, monospace; }}
    .desk-stat {{ font-size: 9.5px; color: var(--accent-soft); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}

    /* MIDDLE CORE: WEST ENGINES | CENTRAL GLASS-WALLED CEO OFFICE | EAST ENGINES + WATCHDOG RACK */
    .core-floor {{
      position: relative; z-index: 2;
      display: grid; grid-template-columns: minmax(215px, 0.96fr) minmax(460px, 1.9fr) minmax(225px, 1.02fr);
      gap: 9px; min-height: 0; min-width: 0;
    }}
    .lead-wing {{ display: grid; grid-template-rows: 1fr 1fr; gap: 7px; min-height: 0; }}
    .east-wing {{ display: grid; grid-template-rows: 1fr 1fr 0.72fr; gap: 6px; min-height: 0; }}
    .lead-office {{
      background: linear-gradient(155deg, rgba(255,255,255,0.05), var(--panel) 45%, rgba(0,0,0,0.65));
      border: 1px solid var(--line); border-left: 4px solid var(--lead-col, var(--accent));
      border-bottom: 3px solid var(--bevel); border-radius: 12px; padding: 8px 10px;
      display: flex; flex-direction: column; justify-content: space-between;
      cursor: pointer; transition: 0.16s ease; min-height: 0; overflow: hidden;
      box-shadow: 0 7px 18px rgba(0,0,0,0.45);
    }}
    .lead-office:hover {{ border-color: var(--lead-col, var(--accent)); transform: translateY(-2px); }}
    .lead-head {{ display: flex; align-items: center; gap: 8px; min-width: 0; }}
    .lead-stats {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 5px; }}
    .mini-kv {{ background: rgba(0,0,0,0.42); border: 1px solid var(--line-soft); border-radius: 7px; padding: 3px 5px; text-align: center; }}
    .mini-kv span {{ display: block; font-size: 8px; color: var(--muted); text-transform: uppercase; }}
    .mini-kv strong {{ font-size: 10.5px; color: var(--text); }}

    /* WATCHDOG & CORE SERVICES SERVER RACK */
    .watchdog-rack {{
      background: linear-gradient(155deg, rgba(34,197,94,0.08), var(--panel) 50%, rgba(0,0,0,0.7));
      border: 1px solid rgba(34,197,94,0.45); border-bottom: 3px solid var(--bevel);
      border-radius: 11px; padding: 6px 9px; display: flex; flex-direction: column; justify-content: space-between;
      cursor: pointer; min-height: 0; overflow: hidden;
    }}
    .rack-leds {{ display: flex; gap: 6px; align-items: center; flex-wrap: wrap; font-size: 9.5px; }}
    .led-dot {{ width: 7px; height: 7px; border-radius: 50%; background: var(--green); box-shadow: 0 0 8px var(--green); display: inline-block; animation: ledBlink 2s infinite; }}
    @keyframes ledBlink {{ 0%,100% {{ opacity: 1; }} 50% {{ opacity: 0.35; }} }}

    /* CENTERPIECE: GLASS-WALLED CENTRAL EXECUTIVE CEO OFFICE */
    .ceo-glass-office {{
      position: relative;
      background:
        linear-gradient(135deg, rgba(255,255,255,0.09) 0%, rgba(255,255,255,0.015) 35%, var(--panel) 60%, rgba(0,0,0,0.72) 100%);
      border: 2px solid var(--accent); border-bottom: 4px solid var(--bevel); border-radius: 16px;
      padding: 10px 14px; display: flex; flex-direction: column; justify-content: space-between; gap: 7px;
      min-height: 0; min-width: 0; overflow: hidden;
      box-shadow: 0 0 34px rgba(0,0,0,0.65), 0 0 24px var(--glass), inset 0 1px 0 rgba(255,255,255,0.18);
      backdrop-filter: blur(8px);
    }}
    .ceo-glass-office::before {{
      content: ""; position: absolute; top: 0; left: 0; right: 0; height: 3px;
      background: linear-gradient(90deg, transparent, var(--accent), var(--accent2), transparent);
    }}
    .ceo-header {{
      display: flex; justify-content: space-between; align-items: center; gap: 6px;
      font-size: 10px; font-weight: 900; letter-spacing: 0.85px; color: var(--accent-soft); text-transform: uppercase;
    }}
    .ceo-desk-stage {{
      display: grid; grid-template-columns: 162px minmax(0, 1fr); gap: 12px; align-items: center;
      min-height: 0; flex: 1 1 auto;
    }}
    .ceo-voice-pod {{
      display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px;
      padding: 8px 6px 6px; border-radius: 13px; border: 1px solid var(--line);
      background: radial-gradient(circle at 50% 42%, var(--glass), rgba(0,0,0,0.58));
      cursor: pointer; position: relative;
    }}
    .prompt-tag {{
      font-size: 10px; font-weight: 800; color: #fff; background: rgba(0,0,0,0.75);
      border: 1px solid var(--accent); border-radius: 999px; padding: 2px 8px; white-space: nowrap;
    }}
    .ceo-avatar {{ position: relative; width: 104px; height: 96px; display: flex; align-items: center; justify-content: center; }}
    .ceo-ring {{ position: absolute; inset: 0; border-radius: 50%; border: 2px dashed var(--line); animation: spinSlow 20s linear infinite; }}
    .ceo-avatar.listening .ceo-ring {{ border-color: #EF4444; border-style: solid; animation: spinSlow 2.5s linear infinite; box-shadow: 0 0 24px rgba(239,68,68,0.65); }}
    .ceo-avatar.speaking .ceo-ring {{ border-color: var(--accent); border-style: solid; animation: spinSlow 2.2s linear infinite; box-shadow: 0 0 24px var(--accent); }}
    .ceo-avatar svg {{ animation: charBreathe 3s ease-in-out infinite; }}
    .ceo-avatar.speaking svg {{ animation: charTalk 0.38s ease-in-out infinite; }}
    @keyframes spinSlow {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}
    @keyframes charBreathe {{ 0%,100% {{ transform: translateY(0); }} 50% {{ transform: translateY(-2.5px); }} }}
    @keyframes charTalk {{ 0%,100% {{ transform: translateY(0) scale(1); }} 50% {{ transform: translateY(-3px) scale(1.03); }} }}

    /* ANIMATED SOUNDWAVE EQUALIZER */
    .eq-bars {{ display: flex; gap: 3px; height: 14px; align-items: flex-end; }}
    .eq-bars span {{ width: 3.5px; height: 4px; border-radius: 2px; background: var(--accent); opacity: 0.45; }}
    .eq-bars.speaking span {{ opacity: 1; animation: eqBounce 0.36s ease-in-out infinite alternate; }}
    .eq-bars.speaking span:nth-child(2) {{ animation-delay: 0.06s; }}
    .eq-bars.speaking span:nth-child(3) {{ animation-delay: 0.14s; }}
    .eq-bars.speaking span:nth-child(4) {{ animation-delay: 0.22s; }}
    .eq-bars.speaking span:nth-child(5) {{ animation-delay: 0.10s; }}
    .eq-bars.speaking span:nth-child(6) {{ animation-delay: 0.18s; }}
    .eq-bars.speaking span:nth-child(7) {{ animation-delay: 0.04s; }}
    @keyframes eqBounce {{ from {{ height: 4px; }} to {{ height: 14px; }} }}

    .ceo-right {{ display: flex; flex-direction: column; gap: 6px; min-width: 0; height: 100%; justify-content: center; }}
    .macro-strip {{
      display: flex; gap: 4px; flex-wrap: wrap; align-items: center;
      background: rgba(0,0,0,0.40); border: 1px solid var(--line-soft); border-radius: 8px; padding: 4px 7px; font-size: 9.5px;
    }}
    .ceo-bubble {{
      background: rgba(0,0,0,0.56); border: 1px solid var(--line); border-radius: 10px;
      padding: 8px 11px; font-size: 12px; line-height: 1.44; color: var(--text);
      min-height: 58px; max-height: 88px; overflow-y: auto;
    }}
    .chips {{ display: flex; gap: 4px; flex-wrap: wrap; }}
    .chip {{
      font-size: 10px; padding: 2px 7px; border-radius: 999px; border: 1px solid var(--line-soft);
      background: rgba(255,255,255,0.06); color: var(--accent-soft); cursor: pointer; white-space: nowrap;
    }}
    .chip:hover {{ border-color: var(--accent); background: rgba(255,255,255,0.14); }}
    .ask-form {{ display: flex; align-items: center; gap: 5px; }}
    .ask-form input {{
      flex: 1 1 auto; min-width: 0; background: rgba(0,0,0,0.58); border: 1px solid var(--line);
      border-radius: 8px; color: var(--text); padding: 6px 9px; font-size: 11.5px; outline: none;
    }}
    .ask-form input:focus {{ border-color: var(--accent); }}
    .ask-form select {{
      background: rgba(0,0,0,0.58); border: 1px solid var(--line); border-radius: 7px;
      color: var(--text); padding: 5px 6px; font-size: 10px; font-weight: 700;
    }}

    /* INSPECTOR MODAL */
    .mod-modal {{
      position: fixed; inset: 0; background: rgba(0,0,0,0.8); backdrop-filter: blur(6px);
      display: none; align-items: center; justify-content: center; z-index: 9999; padding: 16px;
    }}
    .mod-modal.open {{ display: flex; }}
    .mod-modal-card {{
      width: min(740px, 95vw); max-height: 84vh; overflow-y: auto; background: var(--bg2);
      border: 1px solid var(--accent); border-radius: 14px; padding: 14px 16px;
      display: flex; flex-direction: column; gap: 10px; box-shadow: 0 20px 60px rgba(0,0,0,0.75);
    }}
    .mod-kv-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 7px; }}
    .mod-kv {{ background: rgba(0,0,0,0.4); border: 1px solid var(--line-soft); border-radius: 8px; padding: 7px 9px; }}
    .mod-kv span {{ display: block; font-size: 9.5px; color: var(--muted); }}
    .mod-kv strong {{ font-size: 12.5px; color: var(--text); }}
  </style>
</head>
<body>
  <div class="hq-screen">
    <!-- TOP BAR -->
    <header class="topbar">
      <div class="brand">
        <a class="btn home-btn" href="/" title="Back to Main Home Dashboard">🏠 MAIN HOME</a>
        <a class="btn" href="/command-deck" title="Open 3D Command Deck">◈ Command Deck</a>
        <span>🏢 NOUFAL RESEARCH HQ</span>
        <span class="pill green">DEMO_ONLY=True</span>
        <span class="pill green" id="hqServicesPill">5/5 SERVICES LIVE</span>
        <span class="pill accent" id="hqPnlPill">7d P&amp;L: —</span>
        <span class="pill green" id="hqDailyPill">AUTO-LEARN: OK</span>
        <span class="pill" id="hqBatteryPill">🌡 —</span>
      </div>
      <div class="controls">
        <button type="button" class="btn skin-btn" data-skin="obsidian">Obsidian</button>
        <button type="button" class="btn skin-btn" data-skin="cyber">Cyber</button>
        <button type="button" class="btn skin-btn" data-skin="emerald">Emerald</button>
        <a class="btn" href="/research-lab">🧪 Classic Lab</a>
      </div>
    </header>

    <!-- FULL-SCREEN ISOMETRIC HEADQUARTERS FLOOR -->
    <main class="floor-stage">
      <!-- PULSING DATA-FLOW CONDUITS LEADING INTO CENTRAL CEO HUB -->
      <svg class="conduit-bg" viewBox="0 0 1200 660" preserveAspectRatio="none" aria-hidden="true">
        <path class="flow-line" d="M 120 72 L 600 265"/>
        <path class="flow-line" d="M 360 72 L 600 265"/>
        <path class="flow-line" d="M 600 72 L 600 265"/>
        <path class="flow-line" d="M 840 72 L 600 265"/>
        <path class="flow-line" d="M 1080 72 L 600 265"/>
        <path class="flow-line" d="M 180 265 L 430 265"/>
        <path class="flow-line" d="M 1020 265 L 770 265"/>
        <path class="flow-line" d="M 120 560 L 600 320"/>
        <path class="flow-line" d="M 360 560 L 600 320"/>
        <path class="flow-line" d="M 600 560 L 600 320"/>
        <path class="flow-line" d="M 840 560 L 600 320"/>
        <path class="flow-line" d="M 1080 560 L 600 320"/>
        <circle r="3.5" fill="var(--accent)"><animateMotion dur="2.0s" repeatCount="indefinite" path="M 120 72 L 600 265"/></circle>
        <circle r="3.5" fill="var(--green)"><animateMotion dur="1.7s" repeatCount="indefinite" path="M 600 72 L 600 265"/></circle>
        <circle r="3.5" fill="#38BDF8"><animateMotion dur="2.2s" repeatCount="indefinite" path="M 1080 72 L 600 265"/></circle>
        <circle r="3.5" fill="#A855F7"><animateMotion dur="1.9s" repeatCount="indefinite" path="M 120 560 L 600 320"/></circle>
        <circle r="3.5" fill="var(--accent2)"><animateMotion dur="1.6s" repeatCount="indefinite" path="M 600 560 L 600 320"/></circle>
        <circle r="3.5" fill="#F59E0B"><animateMotion dur="2.1s" repeatCount="indefinite" path="M 1080 560 L 600 320"/></circle>
      </svg>

      <!-- NORTH WING: WORKSTATIONS #01 - #05 -->
      <section class="analyst-row" id="rowNorth"></section>

      <!-- MIDDLE CORE: WEST ENGINES | CENTRAL GLASS-WALLED CEO OFFICE | EAST ENGINES + WATCHDOG RACK -->
      <section class="core-floor">
        <div class="lead-wing" id="wingWest"></div>

        <!-- CENTERPIECE: GLASS-WALLED CENTRAL EXECUTIVE CEO OFFICE -->
        <section class="ceo-glass-office">
          <div class="ceo-header">
            <span>★ CENTRAL EXECUTIVE CEO OFFICE — MALAYALAM VOICE AI COMMAND</span>
            <span class="pill accent" id="ceoVoiceBadge">READY · ml-IN</span>
          </div>
          <div class="ceo-desk-stage">
            <div class="ceo-voice-pod" id="ceoStageBtn" title="Click CEO for Live Malayalam Executive Briefing">
              <div class="prompt-tag">എങ്ങനെ സഹായിക്കണം?</div>
              <div class="ceo-avatar" id="ceoAvatar">
                <div class="ceo-ring"></div>
                <!-- Speaking CEO Character + Glass Desk + Desk Microphone -->
                <svg viewBox="0 0 110 100" width="102" height="92" aria-hidden="true">
                  <path d="M28,40 Q26,14 55,10 Q84,14 82,40 L77,50 L33,50 Z" fill="#171A24" stroke="var(--accent)" stroke-width="1.3"/>
                  <rect x="49" y="51" width="12" height="9" rx="4" fill="#F1C7A8"/>
                  <path d="M19,82 Q24,60 42,58 L55,66 L68,58 Q86,60 91,82 Z" fill="#182230" stroke="var(--accent)" stroke-width="1.7"/>
                  <polygon points="55,64 49,79 55,82 61,79" fill="var(--accent)"/>
                  <path d="M36,33 Q36,54 55,56 Q74,54 74,33 Q74,21 55,21 Q36,21 36,33 Z" fill="#F5D0B5"/>
                  <path d="M32,33 Q36,13 55,12 Q74,13 78,33 Q70,24 61,27 Q55,20 47,27 Q39,23 32,33 Z" fill="#171A24"/>
                  <ellipse cx="47" cy="38" rx="3.2" ry="2.5" fill="#0B1220"/>
                  <ellipse cx="63" cy="38" rx="3.2" ry="2.5" fill="#0B1220"/>
                  <circle cx="47.8" cy="37.5" r="1.2" fill="var(--accent)"/>
                  <circle cx="63.8" cy="37.5" r="1.2" fill="var(--accent)"/>
                  <path d="M50,47 Q55,50 60,47" fill="none" stroke="#9A5B47" stroke-width="1.7" stroke-linecap="round"/>
                  <path d="M31,36 Q30,13 55,10 Q80,13 79,36" fill="none" stroke="var(--accent)" stroke-width="2"/>
                  <rect x="29" y="33" width="4.5" height="10" rx="2" fill="var(--accent)"/>
                  <rect x="76.5" y="33" width="4.5" height="10" rx="2" fill="var(--accent)"/>
                  <!-- Glass Desk Edge & Broadcast Desk Microphone -->
                  <polygon points="6,82 104,82 98,96 12,96" fill="rgba(10,14,20,0.9)" stroke="var(--accent)" stroke-width="1.4"/>
                  <rect x="74" y="64" width="7" height="12" rx="3.5" fill="var(--accent)" stroke="#fff" stroke-width="0.9"/>
                  <line x1="77.5" y1="76" x2="77.5" y2="85" stroke="var(--accent-soft)" stroke-width="2"/>
                  <ellipse cx="77.5" cy="86" rx="7" ry="2.2" fill="var(--accent2)"/>
                </svg>
              </div>
              <div class="eq-bars" id="ceoEqBars"><span></span><span></span><span></span><span></span><span></span><span></span><span></span></div>
            </div>

            <div class="ceo-right">
              <div class="macro-strip" id="macroStrip">Loading live DXY / US10Y / VIX / CFTC COT...</div>
              <div class="ceo-bubble" id="ceoBubble">
                🔊 എങ്ങനെ സഹായിക്കണം നൗഫൽ? 🎤 "മലയാളം Mic" അമർത്തി സംസാരിക്കൂ — അല്ലെങ്കിൽ താഴെ ടൈപ്പ് ചെയ്യൂ, അല്ലെങ്കിൽ ഏതെങ്കിലും റോബോട്ട് / എഞ്ചിൻ ക്ലിക്ക് ചെയ്യൂ!
              </div>
              <div class="chips">
                <button type="button" class="chip" data-q="ഇന്നത്തെ ലൈവ് സ്റ്റാറ്റസ് പറയൂ">📊 സ്റ്റാറ്റസ്</button>
                <button type="button" class="chip" data-q="ഇപ്പോൾ ഓപ്പൺ ട്രേഡുകളും ലാഭവും എത്രയാണ്?">💰 ലാഭം</button>
                <button type="button" class="chip" data-q="ടെലിഗ്രാം സിഗ്നൽ സ്റ്റാറ്റസ് എന്താണ്?">📨 TG_SIGNAL</button>
                <button type="button" class="chip" data-q="ഇന്നത്തെ PPI വാർത്തയും ഗോൾഡ് ബയസും പറയൂ">🔥 PPI/ഗോൾഡ്</button>
                <button type="button" class="chip" data-q="റിസർച്ച് ലാബ് കണ്ടെത്തലുകൾ എന്തൊക്കെയാണ്?">🧪 റിസർച്ച് ലാബ്</button>
              </div>
            </div>
          </div>

          <form class="ask-form" id="ceoAskForm" action="javascript:void(0)">
            <button type="button" class="btn primary" id="btnMalayalamMic" title="Speak in Malayalam (ml-IN)">🎤 മലയാളം Mic</button>
            <input type="text" id="ceoAskInput" placeholder="മലയാളം / Manglish / EN ചോദിക്കൂ... (ഉദാ: ഇന്നത്തെ ലാഭം എത്ര?)" autocomplete="off">
            <select id="ceoAskLang" aria-label="Language">
              <option value="ml" selected>മലയാളം</option>
              <option value="en">EN</option>
              <option value="auto">Auto</option>
            </select>
            <button type="submit" class="btn primary" id="btnAskSpeak">🔊 Ask &amp; Speak</button>
            <button type="button" class="btn" id="btnCeoStop">⏹ Stop</button>
          </form>
        </section>

        <div class="east-wing" id="wingEast"></div>
      </section>

      <!-- SOUTH WING A: WORKSTATIONS #06 - #10 -->
      <section class="analyst-row" id="rowSouthA"></section>

      <!-- SOUTH WING B: WORKSTATIONS #11 - #15 -->
      <section class="analyst-row" id="rowSouthB"></section>
    </main>
  </div>

  <!-- REAL 15-MODULE INSPECTOR MODAL -->
  <div class="mod-modal" id="modModal" role="dialog" aria-modal="true">
    <div class="mod-modal-card">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;border-bottom:1px solid var(--line);padding-bottom:8px;">
        <div>
          <div id="modModalKicker" style="font-size:10px;letter-spacing:0.9px;color:var(--accent-soft);font-weight:800;text-transform:uppercase;"></div>
          <h3 id="modModalTitle" style="margin:3px 0 0;font-size:17px;color:#fff;"></h3>
        </div>
        <div style="display:flex;gap:6px;">
          <button type="button" class="btn primary" id="modModalSpeakMlBtn">🔊 മലയാളം</button>
          <button type="button" class="btn" id="modModalSpeakEnBtn">🔊 EN</button>
          <button type="button" class="btn" id="modModalCloseBtn">✕ Close</button>
        </div>
      </div>
      <div class="mod-kv-grid" id="modModalKv"></div>
      <div style="background:rgba(0,0,0,0.36);border:1px solid var(--line-soft);border-radius:9px;padding:9px 11px;">
        <div style="font-size:10px;font-weight:800;color:var(--accent-soft);letter-spacing:0.7px;text-transform:uppercase;margin-bottom:5px;">Real Live Findings &amp; Runtime Context Impact</div>
        <ul id="modModalFindings" style="margin:0;padding-left:16px;font-size:12px;line-height:1.5;color:var(--text);"></ul>
      </div>
    </div>
  </div>

  <script>
  (function () {{
    var STATE = {initial_json};
    var CUBICLES = {cubicles_json};
    var currentAudio = null;
    var currentAudioUrl = null;
    var activeRecognition = null;
    var lastHeardTranscript = "";

    function esc(s) {{
      return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {{
        return {{"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;","'":"&#39;"}}[c];
      }});
    }}

    /* 3-Skin Theme Switcher */
    function applySkin(skin) {{
      document.documentElement.setAttribute("data-skin", skin);
      try {{ localStorage.setItem("noufal_hq_skin", skin); }} catch (e) {{}}
      document.querySelectorAll(".skin-btn").forEach(function (b) {{
        b.classList.toggle("primary", b.getAttribute("data-skin") === skin);
      }});
    }}
    try {{ var sv = localStorage.getItem("noufal_hq_skin"); applySkin(sv || "obsidian"); }} catch (e) {{}}
    document.querySelectorAll(".skin-btn").forEach(function (b) {{
      b.addEventListener("click", function () {{ applySkin(this.getAttribute("data-skin")); }});
    }});

    function buildAnimePortrait(accent, hairColor, size) {{
      var sz = size || 40;
      return '<svg viewBox="0 0 64 64" width="' + sz + '" height="' + sz + '" style="flex-shrink:0;" aria-hidden="true">'
        + '<circle cx="32" cy="32" r="30" fill="rgba(0,0,0,0.45)" stroke="' + accent + '" stroke-width="1.6"/>'
        + '<path d="M16,32 Q16,12 32,10 Q48,12 48,32 L46,38 L18,38 Z" fill="' + hairColor + '"/>'
        + '<path d="M11,58 Q15,43 32,42 Q49,43 53,58 Z" fill="#18202C" stroke="' + accent + '" stroke-width="1.4"/>'
        + '<polygon points="32,44 28,55 32,58 36,55" fill="' + accent + '"/>'
        + '<path d="M21,25 Q21,41 32,42 Q43,41 43,25 Q43,16 32,16 Q21,16 21,25 Z" fill="#F4CEB3"/>'
        + '<path d="M18,26 Q22,12 32,11 Q42,12 46,26 Q40,19 34,21 Q30,17 25,21 Q21,19 18,26 Z" fill="' + hairColor + '"/>'
        + '<circle cx="27" cy="29" r="2.1" fill="#0B1220"/><circle cx="37" cy="29" r="2.1" fill="#0B1220"/>'
        + '<circle cx="27.5" cy="28.6" r="0.9" fill="' + accent + '"/><circle cx="37.5" cy="28.6" r="0.9" fill="' + accent + '"/>'
        + '<path d="M29,35 Q32,37 35,35" fill="none" stroke="#9A5B47" stroke-width="1.3" stroke-linecap="round"/>'
        + '<rect x="17" y="25" width="3.5" height="8" rx="1.5" fill="' + accent + '"/>'
        + '<rect x="43.5" y="25" width="3.5" height="8" rx="1.5" fill="' + accent + '"/>'
        + '</svg>';
    }}

    /* CEO Voice State & Malayalam Audio */
    function setCeoState(mode, label) {{
      var av = document.getElementById("ceoAvatar");
      var eq = document.getElementById("ceoEqBars");
      var badge = document.getElementById("ceoVoiceBadge");
      av.classList.toggle("speaking", mode === "speaking");
      av.classList.toggle("listening", mode === "listening");
      eq.classList.toggle("speaking", mode === "speaking");
      badge.textContent = label || (mode === "speaking" ? "SPEAKING (ml)" : (mode === "listening" ? "LISTENING (ml-IN)" : "READY · ml-IN"));
    }}

    function stopAudioOnly() {{
      if (currentAudio) {{ try {{ currentAudio.pause(); currentAudio.currentTime = 0; }} catch (e) {{}} currentAudio = null; }}
      if (currentAudioUrl) {{ try {{ URL.revokeObjectURL(currentAudioUrl); }} catch (e) {{}} currentAudioUrl = null; }}
      if ("speechSynthesis" in window) {{ try {{ window.speechSynthesis.cancel(); }} catch (e) {{}} }}
    }}

    function stopAllSpeech() {{
      stopAudioOnly();
      if (activeRecognition) {{
        try {{ activeRecognition.abort(); }} catch (e) {{}}
        activeRecognition = null;
        var mb = document.getElementById("btnMalayalamMic");
        mb.classList.remove("mic-live");
        mb.textContent = "🎤 മലയാളം Mic";
      }}
      setCeoState("idle", "READY · ml-IN");
    }}

    function fallbackBrowserTts(text, langCode) {{
      if (!("speechSynthesis" in window)) {{ setCeoState("idle", "TEXT READY"); return; }}
      var u = new SpeechSynthesisUtterance(text);
      u.lang = (langCode === "ml") ? "ml-IN" : "en-US";
      u.rate = 0.98;
      u.onstart = function () {{ setCeoState("speaking", langCode === "ml" ? "SPEAKING (ml-IN)" : "SPEAKING (EN)"); }};
      u.onend = function () {{ setCeoState("idle", "READY · ml-IN"); }};
      u.onerror = function () {{ setCeoState("idle", "READY · ml-IN"); }};
      window.speechSynthesis.speak(u);
    }}

    function speakCeoReply(text, langCode, ttsUrl) {{
      stopAudioOnly();
      document.getElementById("ceoBubble").textContent = "🔊 " + text;
      setCeoState("speaking", "LOADING AUDIO...");
      var src = ttsUrl || ("/api/tts?lang=" + encodeURIComponent(langCode || "ml") + "&text=" + encodeURIComponent(String(text || "").slice(0, 800)));
      fetch(src, {{ cache: "no-store" }})
        .then(function (resp) {{ if (!resp.ok) throw new Error("HTTP " + resp.status); return resp.blob(); }})
        .then(function (blob) {{
          if (!blob || blob.size < 200) throw new Error("Empty audio");
          var objUrl = URL.createObjectURL(blob);
          currentAudioUrl = objUrl;
          var audio = new Audio(objUrl);
          currentAudio = audio;
          audio.onplay = function () {{ setCeoState("speaking", langCode === "ml" ? "SPEAKING (മലയാളം)" : "SPEAKING (EN)"); }};
          audio.onended = function () {{ stopAudioOnly(); setCeoState("idle", "READY · ml-IN"); }};
          audio.onerror = function () {{ stopAudioOnly(); fallbackBrowserTts(text, langCode); }};
          var p = audio.play();
          if (p && typeof p.catch === "function") {{ p.catch(function () {{ stopAudioOnly(); fallbackBrowserTts(text, langCode); }}); }}
        }})
        .catch(function () {{ fallbackBrowserTts(text, langCode); }});
    }}

    function askCeoLive(questionText, langOverride) {{
      var q = String(questionText || "").trim();
      var langPref = langOverride || document.getElementById("ceoAskLang").value || "ml";
      document.getElementById("ceoBubble").textContent = (langPref === "ml")
        ? ("⏳ ചോദിച്ചത്: " + (q || "ലൈവ് സ്റ്റാറ്റസ്") + " — മറുപടി തയ്യാറാക്കുന്നു...")
        : ("⏳ Asking: " + (q || "Live status") + "...");
      setCeoState("speaking", "ANALYZING...");
      fetch("/api/hq-ask", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ question: q, lang: langPref }})
      }})
      .then(function (r) {{ if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); }})
      .then(function (d) {{
        if (d && d.ok && d.answer) {{ speakCeoReply(d.answer, d.lang || langPref, d.tts_url); }}
        else {{ setCeoState("idle", "API ERROR"); document.getElementById("ceoBubble").textContent = "⚠️ മറുപടി ലഭിച്ചില്ല."; }}
      }})
      .catch(function (err) {{
        setCeoState("idle", "FETCH ERROR");
        document.getElementById("ceoBubble").textContent = "⚠️ Ask & Speak error: " + String(err && err.message ? err.message : err);
      }});
    }}

    function fetchAndSpeakReport(kind, name, openModalToo) {{
      var langPref = document.getElementById("ceoAskLang").value || "ml";
      document.getElementById("ceoBubble").textContent = "⏳ " + name + " — ലൈവ് ഡാറ്റ എടുക്കുന്നു...";
      setCeoState("speaking", "LOADING " + name.toUpperCase() + "...");
      fetch("/api/hq-module-report", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ kind: kind, name: name, lang: langPref }})
      }})
      .then(function (r) {{ if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); }})
      .then(function (d) {{
        if (!d || !d.ok) throw new Error("Invalid report");
        if (openModalToo) {{
          document.getElementById("modModalKicker").textContent = "LIVE TELEMETRY · UPDATED UTC: " + (d.updated_at_utc || "—");
          document.getElementById("modModalTitle").textContent = name + " — Real Live Findings";
          var kvs = d.metrics || [];
          document.getElementById("modModalKv").innerHTML = kvs.map(function (m) {{
            return '<div class="mod-kv"><span>' + esc(m.key) + '</span><strong>' + esc(m.val) + '</strong></div>';
          }}).join("");
          var fnds = d.findings || [d.answer];
          document.getElementById("modModalFindings").innerHTML =
            '<li style="color:var(--accent-soft);font-weight:700;margin-bottom:6px;">' + esc(d.answer || "") + '</li>'
            + fnds.map(function (f) {{ return "<li>" + esc(f) + "</li>"; }}).join("");
          document.getElementById("modModalSpeakMlBtn").onclick = function () {{ speakCeoReply(d.answer, "ml", d.tts_url); }};
          document.getElementById("modModalSpeakEnBtn").onclick = function () {{ speakCeoReply(name + ". " + fnds.slice(0, 3).join(". "), "en"); }};
          document.getElementById("modModal").classList.add("open");
        }}
        speakCeoReply(d.answer, d.lang || "ml", d.tts_url);
      }})
      .catch(function (err) {{
        setCeoState("idle", "REPORT ERROR");
        document.getElementById("ceoBubble").textContent = "⚠️ Report error (" + name + "): " + String(err && err.message ? err.message : err);
      }});
    }}

    function toggleMalayalamMic() {{
      var micBtn = document.getElementById("btnMalayalamMic");
      var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) {{
        document.getElementById("ceoBubble").textContent = "⚠️ വോയ്സ് മൈക്ക് ലഭ്യമല്ല — താഴെ ടൈപ്പ് ചെയ്ത് Ask & Speak അമർത്തൂ.";
        document.getElementById("ceoAskInput").focus();
        return;
      }}
      if (activeRecognition) {{ try {{ activeRecognition.stop(); }} catch (e) {{}} return; }}
      stopAudioOnly();
      lastHeardTranscript = "";
      var rec = new SR();
      activeRecognition = rec;
      var selLang = document.getElementById("ceoAskLang").value || "ml";
      rec.lang = (selLang === "en") ? "en-US" : "ml-IN";
      rec.interimResults = true;
      rec.continuous = false;
      rec.maxAlternatives = 1;
      micBtn.classList.add("mic-live");
      micBtn.textContent = "🔴 Listening...";
      setCeoState("listening", "LISTENING (" + rec.lang + ")");
      document.getElementById("ceoBubble").textContent = "🎤 കേൾക്കുന്നു... ഇപ്പോൾ മലയാളത്തിൽ സംസാരിക്കൂ!";

      rec.onresult = function (ev) {{
        var txt = "";
        for (var i = 0; i < ev.results.length; i++) {{ txt += ev.results[i][0].transcript + " "; }}
        lastHeardTranscript = txt.trim();
        document.getElementById("ceoAskInput").value = lastHeardTranscript;
        document.getElementById("ceoBubble").textContent = "🎤 കേട്ടത്: " + lastHeardTranscript;
      }};
      rec.onerror = function (ev) {{
        activeRecognition = null;
        micBtn.classList.remove("mic-live");
        micBtn.textContent = "🎤 മലയാളം Mic";
        if (lastHeardTranscript) {{
          var heard = lastHeardTranscript; lastHeardTranscript = "";
          document.getElementById("ceoAskInput").value = "";
          askCeoLive(heard, selLang === "en" ? "en" : "ml");
        }} else {{
          setCeoState("idle", "MIC: " + (ev.error || "ERR"));
          document.getElementById("ceoBubble").textContent = "⚠️ മൈക്ക് പിശക് (" + (ev.error || "no-speech") + ").";
        }}
      }};
      rec.onend = function () {{
        activeRecognition = null;
        micBtn.classList.remove("mic-live");
        micBtn.textContent = "🎤 മലയാളം Mic";
        var heard = (lastHeardTranscript || document.getElementById("ceoAskInput").value || "").trim();
        lastHeardTranscript = "";
        if (heard) {{
          document.getElementById("ceoAskInput").value = "";
          askCeoLive(heard, selLang === "en" ? "en" : "ml");
        }} else {{
          setCeoState("idle", "READY · ml-IN");
        }}
      }};
      try {{ rec.start(); }} catch (e) {{ activeRecognition = null; micBtn.classList.remove("mic-live"); micBtn.textContent = "🎤 മലയാളം Mic"; }}
    }}

    document.getElementById("btnMalayalamMic").addEventListener("click", toggleMalayalamMic);
    document.getElementById("ceoAskForm").addEventListener("submit", function (e) {{
      e.preventDefault();
      var inp = document.getElementById("ceoAskInput");
      var q = (inp.value || "").trim();
      if (q) {{ inp.value = ""; askCeoLive(q); }} else {{ toggleMalayalamMic(); }}
    }});
    document.getElementById("btnCeoStop").addEventListener("click", stopAllSpeech);
    document.getElementById("ceoStageBtn").addEventListener("click", function () {{ askCeoLive("ഇന്നത്തെ ലൈവ് സ്റ്റാറ്റസ് പറയൂ", document.getElementById("ceoAskLang").value || "ml"); }});
    document.querySelectorAll(".chip").forEach(function (ch) {{
      ch.addEventListener("click", function () {{ askCeoLive(this.getAttribute("data-q") || "", "ml"); }});
    }});
    function closeModModal() {{ document.getElementById("modModal").classList.remove("open"); }}
    document.getElementById("modModalCloseBtn").addEventListener("click", closeModModal);
    document.addEventListener("keydown", function (e) {{ if (e.key === "Escape") closeModModal(); }});

    var HAIR_PALETTE = ["#1A1D29","#2B1B17","#1E293B","#312E81","#3B1D36","#1C252C","#2D1E1A","#192338"];

    function renderLeadOffice(cfg, perf) {{
      var pnl = Number(perf.net_pnl || 0);
      var pnlCol = pnl >= 0 ? "var(--green)" : "var(--red)";
      return '<article class="lead-office" style="--lead-col:' + cfg.color + ';" data-eng="' + esc(cfg.title) + '">'
        + '<div class="lead-head">'
        + buildAnimePortrait(cfg.color, cfg.hair, 42)
        + '<div style="min-width:0;flex:1;">'
        + '<div style="display:flex;justify-content:space-between;align-items:center;gap:4px;">'
        + '<strong style="font-size:11.5px;">' + esc(cfg.title) + '</strong>'
        + '<span class="pill" style="border-color:' + cfg.color + ';color:' + cfg.color + ';">' + cfg.magic + '</span></div>'
        + '<div style="font-size:9.5px;color:var(--muted);">' + esc(cfg.role) + '</div>'
        + '</div></div>'
        + '<div class="lead-stats">'
        + '<div class="mini-kv"><span>7d Net</span><strong style="color:' + pnlCol + ';">' + (pnl >= 0 ? "+" : "") + "$" + pnl.toFixed(2) + '</strong></div>'
        + '<div class="mini-kv"><span>W/L/BE</span><strong>' + (perf.wins || 0) + '/' + (perf.losses || 0) + '/' + (perf.be || 0) + '</strong></div>'
        + '<div class="mini-kv"><span>WR</span><strong>' + (perf.win_rate_pct || 0) + '%</strong></div>'
        + '</div></article>';
    }}

    function renderAnalystDesk(cub, idx, modMap) {{
      var info = modMap[cub.name] || {{}};
      var kvs = info.metrics || [];
      var active = kvs.length > 0;
      var topM = kvs.length ? (kvs[0].key + ": " + kvs[0].val) : "Live Synced";
      var num = (idx + 1 < 10 ? "0" : "") + (idx + 1);
      var hair = HAIR_PALETTE[idx % HAIR_PALETTE.length];
      return '<article class="analyst-desk" style="--desk-col:' + cub.accent + ';" data-mname="' + esc(cub.name) + '">'
        + buildAnimePortrait(cub.accent, hair, 40)
        + '<div class="desk-info">'
        + '<div class="desk-top"><span class="desk-name">#' + num + ' · ' + esc(cub.name) + '</span>'
        + '<span style="color:' + (active ? "var(--green)" : "var(--muted)") + ';font-size:9px;">●</span></div>'
        + '<div class="desk-meta">' + esc(cub.short) + ' · ' + esc(cub.wing) + '</div>'
        + '<div class="desk-stat">' + esc(topM) + '</div>'
        + '</div></article>';
    }}

    function renderAll() {{
      var acc = STATE.account || {{}};
      var th = STATE.thermal || {{}};
      var wd = STATE.watchdog || {{}};
      var slp = STATE.self_learning_proposals || {{}};
      var engPerf = slp.engine_performance || [];
      var total7d = engPerf.reduce(function (s, e) {{ return s + Number(e.net_pnl || 0); }}, 0);
      var ms = STATE.macro_sentiment || {{}};
      var dr = STATE.daily_refresh || {{}};
      var modMap = STATE.research_15_details || {{}};

      document.getElementById("hqServicesPill").textContent = (wd.services_running || 5) + "/" + (wd.services_total || 5) + " SERVICES LIVE";
      document.getElementById("hqPnlPill").textContent = "7d P&L: " + (total7d >= 0 ? "+" : "") + "$" + total7d.toFixed(2) + " · Open " + (acc.open_positions || 0);
      document.getElementById("hqDailyPill").textContent = "AUTO-LEARN: " + (dr.last_run_date_utc || "DAILY OK");
      var tTxt = (typeof th.temp_c === "number") ? (th.temp_c.toFixed(0) + "°C") : ("CPU " + (th.cpu_load_pct != null ? th.cpu_load_pct + "%" : "—"));
      document.getElementById("hqBatteryPill").textContent = "🌡 " + tTxt + " · " + (th.ac_plugged ? "AC" : "BAT") + (th.battery_pct != null ? (" " + th.battery_pct + "%") : "");

      var dxy = ms.dxy || {{}};
      var us100 = ms.us100 || {{}};
      var corr = ms.correlations || {{}};
      var gsv = ms.gold_session_volatility || {{}};
      document.getElementById("macroStrip").innerHTML =
        '<span class="pill accent">DXY ' + (dxy.price || "—") + ' (' + (dxy.d1_change_pct != null ? (dxy.d1_change_pct + "%") : "—") + ')</span>'
        + '<span class="pill">US100 ' + (us100.price || "—") + '</span>'
        + '<span class="pill">r(DXY,XAU)=' + (corr.dxy_vs_xau_h1_48 != null ? corr.dxy_vs_xau_h1_48 : "—") + '</span>'
        + '<span class="pill green">' + esc(ms.risk_sentiment || "NEUTRAL") + '</span>'
        + '<span class="pill">' + esc(gsv.current_session_utc || "SESSION") + '</span>';

      var westCfgs = [
        {{ title: "TG_SIGNAL", magic: 270004, color: "#38BDF8", hair: "#172554", role: "@XAUUSDGOLDMASTER64 · Safety SL + $5 TP" }},
        {{ title: "EMA_PULL12", magic: 270003, color: "#A855F7", hair: "#2E1065", role: "EMA 12/200 Pure-Rule Pullback" }}
      ];
      var eastCfgs = [
        {{ title: "SR_SHIFT", magic: 270002, color: "#22C55E", hair: "#14532D", role: "Option A S/R + Structure Shift" }},
        {{ title: "AMD_SMC", magic: 270001, color: "#F59E0B", hair: "#451A03", role: "1.25R BE + ATR Floor + Session Gate" }}
      ];
      document.getElementById("wingWest").innerHTML = westCfgs.map(function (c) {{
        var p = engPerf.find(function (x) {{ return Number(x.magic) === c.magic; }}) || {{}};
        return renderLeadOffice(c, p);
      }}).join("");

      var rackHtml = '<article class="watchdog-rack" id="watchdogRackCard" title="Click for live Watchdog &amp; System Health report">'
        + '<div style="display:flex;justify-content:space-between;align-items:center;font-size:10px;font-weight:800;">'
        + '<span>🛡️ CORE SERVICES &amp; WATCHDOG RACK</span>'
        + '<span class="pill green">' + (wd.armed ? "ARMED" : "READY") + '</span></div>'
        + '<div class="rack-leds">'
        + '<span><i class="led-dot"></i> 5/5 Procs</span>'
        + '<span><i class="led-dot"></i> DEMO_ONLY</span>'
        + '<span><i class="led-dot"></i> 4/Day Cap</span>'
        + '<span><i class="led-dot"></i> Lab Bridge</span>'
        + '</div></article>';

      document.getElementById("wingEast").innerHTML = eastCfgs.map(function (c) {{
        var p = engPerf.find(function (x) {{ return Number(x.magic) === c.magic; }}) || {{}};
        return renderLeadOffice(c, p);
      }}).join("") + rackHtml;

      document.querySelectorAll(".lead-office").forEach(function (el) {{
        el.addEventListener("click", function () {{ fetchAndSpeakReport("engine", this.getAttribute("data-eng") || "TG_SIGNAL", false); }});
      }});
      var rkEl = document.getElementById("watchdogRackCard");
      if (rkEl) {{ rkEl.addEventListener("click", function () {{ askCeoLive("ലാപ്ടോപ്പ് ബാറ്ററിയും വാച്ച്ഡോഗ് സ്റ്റാറ്റസും പറയൂ", "ml"); }}); }}

      document.getElementById("rowNorth").innerHTML = CUBICLES.slice(0, 5).map(function (c, i) {{ return renderAnalystDesk(c, i, modMap); }}).join("");
      document.getElementById("rowSouthA").innerHTML = CUBICLES.slice(5, 10).map(function (c, i) {{ return renderAnalystDesk(c, i + 5, modMap); }}).join("");
      document.getElementById("rowSouthB").innerHTML = CUBICLES.slice(10, 15).map(function (c, i) {{ return renderAnalystDesk(c, i + 10, modMap); }}).join("");

      document.querySelectorAll(".analyst-desk").forEach(function (el) {{
        el.addEventListener("click", function () {{
          var nm = this.getAttribute("data-mname") || "Market Structure";
          this.classList.add("pulsing");
          setTimeout(function () {{ el.classList.remove("pulsing"); }}, 900);
          fetchAndSpeakReport("module", nm, true);
        }});
      }});
    }}

    renderAll();

    window.setInterval(function () {{
      var desks = document.querySelectorAll(".analyst-desk");
      if (!desks.length) return;
      var pick = desks[Math.floor(Math.random() * desks.length)];
      pick.classList.add("pulsing");
      setTimeout(function () {{ pick.classList.remove("pulsing"); }}, 1000);
    }}, 2200);

    window.setInterval(function () {{
      fetch("/api/command-deck", {{ cache: "no-store" }})
        .then(function (r) {{ return r.ok ? r.json() : null; }})
        .then(function (d) {{ if (d) {{ STATE = Object.assign({{}}, STATE, d); renderAll(); }} }})
        .catch(function () {{}});
    }}, 12000);
  }})();
  </script>
</body>
</html>"""
