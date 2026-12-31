"""Run manually with python tests/dashboard_smoke.py using isolated local Firefox."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import subprocess
import runpy
import sys

root = Path(__file__).resolve().parents[1]
web = root / "app/web"
render = runpy.run_path(str(web / "bundle.py"))["render"]
widths = (320, 768, 1280)
files = {
    "/": ("text/html", f"""<iframe height="860"></iframe>
        <script>
        const frame = document.querySelector('iframe')
        const widths = {list(widths)}
        function next() {{
          if (!widths.length) return
          frame.width = widths.shift()
          frame.src = '/desk?' + frame.width
        }}
        next()
        </script>"""),
    "/desk": ("text/html", (web / "index.html").read_text().replace(
        "<head>", """<head><script>
        window.originalFetch = window.fetch
        window.testWidth = Number(location.search.slice(1))
        if (testWidth !== 320) {
          sessionStorage.setItem('pxmxt.auth.binding','sample-binding')
          history.replaceState(null,'',testWidth === 768 ?
            '/desk?state=xyz&code=sample' : '/desk?state=xyz&error=access_denied')
          window.fetch = async (url,opts) => {
            const body=JSON.parse(opts.body)
            if (url!=='/dashboard/auth/exchange' || body.binding!=='sample-binding' ||
                body.code!=='sample' || body.state!=='xyz') throw Error('exchange')
            window.exchanged=true
            return Response.json({access_token:'synthetic'})
          }
        }
        </script>""").replace(
        "</head>", '<script defer src="/test.js"></script></head>')),
    "/dashboard/dashboard.js": ("text/javascript", render("dashboard.js")),
    "/dashboard/dashboard.css": ("text/css", render("dashboard.css")),
    "/test.js": ("text/javascript", (root / "tests/dashboard_browser.js").read_text()),
}
if "--compact" in sys.argv:
    from compact_browser import instrument
    mime, js = files["/test.js"]
    files["/test.js"] = mime, instrument(js, "--native" in sys.argv)
done = Event()
reports = []


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/report/"):
            reports.append(self.path)
            self.send_response(204)
            self.end_headers()
            if len(reports) == len(widths):
                done.set()
            return
        path = self.path.partition("?")[0]
        if path not in files:
            self.send_error(404)
            return
        mime, body = files[path]
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())


if __name__ == "__main__":
    with TemporaryDirectory() as profile, HTTPServer(("127.0.0.1", 0), Handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        with subprocess.Popen(["firefox", "--headless", "--no-remote", "--profile", profile,
                               f"http://127.0.0.1:{server.server_port}/"]) as browser:
            try:
                assert done.wait(45) and set(reports) == {f"/report/{w}/passed" for w in widths}, reports
            finally:
                browser.terminate()
                server.shutdown()
