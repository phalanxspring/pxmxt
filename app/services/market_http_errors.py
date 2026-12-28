"""Exception families for both supported Schwab OAuth transports."""
import httpx

try:
    import httpx2
except ModuleNotFoundError as exc:
    if exc.name != "httpx2":
        raise
    httpx2 = httpx

STATUS = (httpx.HTTPStatusError, httpx2.HTTPStatusError)
TIMEOUT = (httpx.ReadTimeout, httpx.ConnectTimeout, httpx2.ReadTimeout, httpx2.ConnectTimeout)
TRANSPORT = (httpx.TransportError, httpx2.TransportError)
