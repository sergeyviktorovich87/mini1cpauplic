"""Public, data-free shell and fixed asset allowlist. Private data only via authenticated APIs."""
from pathlib import Path
from django.http import FileResponse, Http404
from django.views.decorators.http import require_GET
ROOT=Path(__file__).resolve().parent.parent/"web"
ASSETS={"reconciliation-ui.js":"reconciliation-ui.js","reconciliation-ui.css":"reconciliation-ui.css","bank-ui.js":"bank-ui.js","bank-ui.css":"bank-ui.css","journal.js":"journal.js","journal.css":"journal.css","":"index.html","app.css":"app.css","server-ui.css":"server-ui.css","server-ui.js":"server-ui.js","realization-ui.js":"realization-ui.js","realization-ui.css":"realization-ui.css","brand.svg":"brand.svg","login-brand.svg":"login-brand.svg","login-landscape.svg":"login-landscape.svg","login-waterfront.webp":"login-waterfront.webp","manifest.webmanifest":"manifest.webmanifest","sw.js":"sw.js","icon-180.png":"icon-180.png","icon-192.png":"icon-192.png","icon-512.png":"icon-512.png","vendor/400Regular.woff":"vendor/400Regular.woff","vendor/700Bold.woff":"vendor/700Bold.woff"}
MIME={".html":"text/html; charset=utf-8",".css":"text/css; charset=utf-8",".js":"application/javascript; charset=utf-8",".webmanifest":"application/manifest+json",".svg":"image/svg+xml",".png":"image/png",".webp":"image/webp",".woff":"font/woff"}
@require_GET
def shell(request,asset=""):
    if asset not in ASSETS:raise Http404()
    p=ROOT/ASSETS[asset]
    r=FileResponse(p.open("rb"),content_type=MIME[p.suffix])
    r["Content-Security-Policy"]="default-src 'self'; connect-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
    return r
