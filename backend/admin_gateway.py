"""HTTPS admin entrypoint on port 8445; forwards to the ONE live API process.

Never imports the DSP coordinator or creates a second ALSA/GPIO owner.
The original  'fish' session cookie enforces expert API permissions.
"""
from __future__ import annotations
from urllib.parse import quote
from urllib.request import Request as URLRequest, urlopen
from urllib.error import HTTPError, URLError
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
UPSTREAM = 'http://127.0.0.1:8000'

@app.get('/')
def home():
    return RedirectResponse('/app/?admin=1', status_code=302)

@app.api_route('/{path:path}', methods=['GET', 'POST', 'PATCH', 'PUT', 'DELETE', 'HEAD'])
async def proxy(path: str, request: Request):
    # The admin SPA is served from this origin, so relative fetch() stays HTTPS.
    if not (path in ('app', 'app/', 'favicon.svg') or
            path.startswith(('app/', 'assets/', 'api/', 'aurabubble-'))):
        return Response('Not found', status_code=404)
    origin = request.headers.get('origin')
    if origin:
        from urllib.parse import urlsplit
        parsed = urlsplit(origin)
        if parsed.scheme != 'https' or parsed.netloc != request.headers.get('host'):
            return Response('Cross-origin request forbidden', status_code=403)
    body = await request.body()
    if len(body) > 13 * 1024 * 1024:
        return Response('Request too large', status_code=413)
    suffix = '?' + request.url.query if request.url.query else ''
    url = UPSTREAM + '/' + quote(path, safe='/._~%-') + suffix
    headers = {}
    for key in ('cookie', 'content-type', 'accept'):
        if request.headers.get(key): headers[key] = request.headers[key]
    # This is an explicit same-origin HTTPS gateway. Do not forward Origin as
    # http://127.0.0.1:8000 (which would cause the application's CSRF guard
    # to treat it as cross-origin); the gateway has already verified it.
    outbound = URLRequest(url, method=request.method, headers=headers,
                          data=body if request.method not in ('GET', 'HEAD') else None)
    try:
        with urlopen(outbound, timeout=12) as response:
            content = response.read(13 * 1024 * 1024 + 1)
            status = response.status
            response_headers = response.headers
    except HTTPError as error:
        content = error.read(13 * 1024 * 1024 + 1)
        status = error.code
        response_headers = error.headers
    except URLError:
        return Response('AuraBubble API unavailable', status_code=503)
    if len(content) > 13 * 1024 * 1024:
        return Response('Upstream too large', status_code=502)
    result = Response(content, status_code=status,
                      media_type=response_headers.get('Content-Type'))
    for value in response_headers.get_all('Set-Cookie', []):
        result.raw_headers.append((b'set-cookie', value.encode('latin-1')))
    result.headers['Cache-Control'] = 'no-store' if path.startswith('api/') else 'max-age=60'
    result.headers['X-Content-Type-Options'] = 'nosniff'
    return result
