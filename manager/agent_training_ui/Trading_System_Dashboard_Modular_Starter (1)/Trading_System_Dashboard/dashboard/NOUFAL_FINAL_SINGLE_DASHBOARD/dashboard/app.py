from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from pathlib import Path
from html import escape
import importlib
import sys


# ============================================================
# NOUFAL TRADING HEADQUARTERS
# MODULAR DASHBOARD APPLICATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent

TRADINGBOT_DIR = None


# ------------------------------------------------------------
# Locate the main tradingbot project directory
# ------------------------------------------------------------

for parent in BASE_DIR.parents:
    if (
        parent
        / "manager"
        / "modules"
        / "research_lab"
        / "research_coordinator.py"
    ).is_file():
        TRADINGBOT_DIR = parent
        break


# ------------------------------------------------------------
# Add project paths to Python's import path
# ------------------------------------------------------------

for folder in (PROJECT_DIR, TRADINGBOT_DIR):
    if folder is not None and str(folder) not in sys.path:
        sys.path.insert(0, str(folder))


# ------------------------------------------------------------
# Dashboard page registry
# Each page remains a separate module
# ------------------------------------------------------------

PAGES = {
    "rooftop": (
        "Rooftop",
        "dashboard.pages.rooftop",
    ),

    "global-markets": (
        "Global Markets",
        "dashboard.pages.global_markets",
    ),

    "command-center": (
        "Command Center",
        "dashboard.pages.command_center",
    ),

    "research-lab": (
        "Research Lab",
        "dashboard.pages.research_lab",
    ),

    "backtest": (
        "Backtest",
        "dashboard.pages.backtest",
    ),

    "live-trade": (
        "Live Trade",
        "dashboard.pages.live_trade",
    ),

    "reports": (
        "Reports",
        "dashboard.pages.reports",
    ),

    "settings": (
        "Settings",
        "dashboard.pages.settings",
    ),
}


# ------------------------------------------------------------
# Pages that should automatically refresh
# ------------------------------------------------------------

AUTO_REFRESH_PAGES = {
    "global-markets",
    "command-center",
}

AUTO_REFRESH_SECONDS = 5

PAGE_ICONS = {
    "rooftop": "⌂",
    "global-markets": "◎",
    "command-center": "▣",
    "research-lab": "⚗",
    "backtest": "▦",
    "live-trade": "◩",
    "reports": "▤",
    "settings": "⚙",
}


# ------------------------------------------------------------
# Render the selected dashboard page
# ------------------------------------------------------------

def render_page(slug, query=None):

    if slug not in PAGES:
        slug = "rooftop"

    title, module_name = PAGES[slug]

    try:

        # Import the requested page module.
        # The module's render() function runs on each request.

        module = importlib.import_module(module_name)

        # ----------------------------------------------------
        # Research Lab manual run action
        # ----------------------------------------------------

        if (
            slug == "research-lab"
            and query
            and query.get("action") == ["run"]
        ):

            runner = getattr(
                module,
                "run_research",
                None,
            )

            if not callable(runner):
                raise RuntimeError(
                    "Research page has no run_research() action."
                )

            module.LAST_ACTION_RESULT = runner()

        # ----------------------------------------------------
        # Render the selected page
        # ----------------------------------------------------

        body = module.render()

    except Exception as exc:

        body = f"""
        <section class="panel">

            <h2 class="panel-title">
                Page Loading Error
            </h2>

            <p class="page-description">
                The requested dashboard page could not be rendered.
            </p>

            <pre>{escape(str(exc))}</pre>

        </section>
        """


    # --------------------------------------------------------
    # Build navigation links
    # --------------------------------------------------------

    nav = []

    for key, (label, _) in PAGES.items():

        active = "active" if key == slug else ""

        nav.append(
            f'<a class="{active}" href="/{key}">'
            f'<span>{PAGE_ICONS.get(key, "◈")}</span> {escape(label)}</a>'
        )


    # --------------------------------------------------------
    # Load dashboard CSS
    # --------------------------------------------------------

    css_path = BASE_DIR / "static" / "dashboard.css"

    try:
        css = css_path.read_text(encoding="utf-8")

    except OSError:
        css = ""


    # --------------------------------------------------------
    # Configure automatic page refresh
    #
    # Only Global Markets and Command Center refresh.
    # Other pages are unaffected.
    # --------------------------------------------------------

    auto_refresh_script = ""

    if slug in AUTO_REFRESH_PAGES:

        auto_refresh_script = f"""
        <script>
        (function () {{

            const refreshDelay =
                {AUTO_REFRESH_SECONDS * 1000};

            window.setTimeout(function () {{

                window.location.reload();

            }}, refreshDelay);

        }})();
        </script>
        """


    # --------------------------------------------------------
    # Build complete HTML page
    # --------------------------------------------------------

    return f"""<!doctype html>

<html lang="en">

<head>

    <meta charset="utf-8">

    <meta
        name="viewport"
        content="width=device-width, initial-scale=1"
    >

    <meta
        name="theme-color"
        content="#080d18"
    >

    <meta
        http-equiv="Cache-Control"
        content="no-cache, no-store, must-revalidate"
    >

    <title>
        NOUFAL Trading Headquarters — {escape(title)}
    </title>

    <style>
        {css}
    </style>

    {auto_refresh_script}

</head>


<body class="{'is-rooftop' if slug == 'rooftop' else '' }">

<div class="app-shell">


    <!-- ================================================ -->
    <!-- TOP HEADER                                       -->
    <!-- ================================================ -->

    <header class="topbar">

        <div class="brand">

            <div class="brand-symbol">
                N
            </div>

            <div>

                <h2 class="brand-title">
                    NOUFAL TRADING
                </h2>

                <div class="brand-subtitle">
                    AI RESEARCH &amp; TRADING HEADQUARTERS
                </div>

            </div>

        </div>


        <!-- Navigation -->

        <nav class="nav-links">

            {''.join(nav)}

        </nav>


        <!-- Safety status -->

        <div class="connection-badge">

            <span class="connection-dot"></span>

            DEMO MODE<br>LIVE TRADE DISABLED

        </div>

    </header>

    <!-- Left navigation rail mirrors the supplied Rooftop reference. -->
    <aside class="side-nav" aria-label="Dashboard navigation">
        {''.join(
            f'<a class="{"active" if key == slug else ""}" href="/{key}">'
            f'<span>{icon}</span><b>{escape(label)}</b></a>'
            for key, (label, _) in PAGES.items()
            for icon in [PAGE_ICONS.get(key, "◈")]
        )}
    </aside>


    <!-- ================================================ -->
    <!-- MAIN CONTENT                                      -->
    <!-- ================================================ -->

    <main class="main-container">

        <section class="page-container">


            <!-- Other pages use a compact title; Rooftop has its own hero title. -->

            {"" if slug == "rooftop" else f"""
            <div class="page-heading">
                <div>
                    <div class="eyebrow">NOUFAL · TRADING HEADQUARTERS</div>
                    <h1 class="page-title">{escape(title)}</h1>
                    <p class="page-description">Modular trading workspace · Live execution disabled</p>
                </div>
            </div>
            """}

            <!-- Selected page content -->
            {body}


        </section>

    </main>



    <!-- ================================================ -->
    <!-- FOOTER                                           -->
    <!-- ================================================ -->

    <footer class="app-footer">

        NOUFAL TRADING HEADQUARTERS

        · Modular Dashboard

        · Live execution disabled

    </footer>


</div>

</body>

</html>
"""


# ============================================================
# HTTP REQUEST HANDLER
# ============================================================

class Handler(BaseHTTPRequestHandler):

    def do_GET(self):

        parsed = urlparse(self.path)

        slug = parsed.path.strip("/") or "rooftop"

        query = parse_qs(parsed.query)


        # ----------------------------------------------------
        # Serve local dashboard assets (same dashboard only)
        # ----------------------------------------------------

        if parsed.path.startswith("/static/"):
            relative = parsed.path.removeprefix("/static/")
            asset_root = (BASE_DIR / "static").resolve()
            asset_path = (asset_root / relative).resolve()
            if asset_root not in asset_path.parents or not asset_path.is_file():
                self.send_error(404)
                return
            content_type = (
                "image/png" if asset_path.suffix.lower() == ".png"
                else "text/css" if asset_path.suffix.lower() == ".css"
                else "application/octet-stream"
            )
            data = asset_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            self.wfile.write(data)
            return

        # ----------------------------------------------------
        # Ignore favicon requests
        # ----------------------------------------------------

        if slug == "favicon.ico":

            self.send_response(204)

            self.end_headers()

            return


        # ----------------------------------------------------
        # Render the requested dashboard page
        # ----------------------------------------------------

        try:

            html = render_page(
                slug,
                query,
            )

            data = html.encode("utf-8")


            self.send_response(200)

            self.send_header(
                "Content-Type",
                "text/html; charset=utf-8",
            )

            self.send_header(
                "Content-Length",
                str(len(data)),
            )

            self.send_header(
                "Cache-Control",
                "no-store, no-cache, must-revalidate",
            )

            self.send_header(
                "Pragma",
                "no-cache",
            )

            self.send_header(
                "Expires",
                "0",
            )

            self.end_headers()

            self.wfile.write(data)


        except Exception as exc:

            message = escape(str(exc))

            data = (
                "<!doctype html>"
                "<html>"
                "<head>"
                '<meta charset="utf-8">'
                "<title>Dashboard Error</title>"
                "</head>"
                "<body>"
                "<h1>Dashboard Error</h1>"
                f"<pre>{message}</pre>"
                "</body>"
                "</html>"
            ).encode("utf-8")


            self.send_response(500)

            self.send_header(
                "Content-Type",
                "text/html; charset=utf-8",
            )

            self.send_header(
                "Content-Length",
                str(len(data)),
            )

            self.send_header(
                "Cache-Control",
                "no-store",
            )

            self.end_headers()

            self.wfile.write(data)


    # --------------------------------------------------------
    # Server logging
    # --------------------------------------------------------

    def log_message(self, fmt, *args):

        print(
            "%s - %s"
            % (
                self.address_string(),
                fmt % args,
            )
        )


# ============================================================
# START DASHBOARD SERVER
# ============================================================

if __name__ == "__main__":

    HOST = "127.0.0.1"

    PORT = 8503

    print("=" * 60)

    print("NOUFAL TRADING HEADQUARTERS")

    print("Modular Dashboard")

    print("=" * 60)

    print(
        f"Dashboard URL: http://{HOST}:{PORT}"
    )

    print(
        "Automatic refresh: Global Markets, Command Center"
    )

    print(
        f"Refresh interval: {AUTO_REFRESH_SECONDS} seconds"
    )

    print("Live trade execution: DISABLED")

    print("=" * 60)


    server = ThreadingHTTPServer(
        (HOST, PORT),
        Handler,
    )


    try:

        server.serve_forever()


    except KeyboardInterrupt:

        print("\nDashboard server stopped.")


    finally:

        server.server_close()

        print("Dashboard server closed.")