from functools import lru_cache

import jwt
from fastapi import Request
from fastapi.responses import JSONResponse
from jwt import PyJWKClient
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import Settings, get_settings

CF_ACCESS_HEADER = "Cf-Access-Jwt-Assertion"
CF_ACCESS_COOKIE = "CF_Authorization"


@lru_cache(maxsize=4)
def _get_jwks_client(certs_url: str) -> PyJWKClient:
    return PyJWKClient(certs_url, cache_jwk_set=True, lifespan=300)


def verify_cf_access_token(token: str, settings: Settings) -> dict:
    team_domain = settings.cf_access_team_domain.strip().rstrip("/")
    audience = settings.cf_access_aud.strip()
    certs_url = f"{team_domain}/cdn-cgi/access/certs"
    jwk_client = _get_jwks_client(certs_url)
    signing_key = jwk_client.get_signing_key_from_jwt(token)
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256", "ES256"],
        audience=audience,
        issuer=team_domain,
    )


class PrivacyAndCloudflareMiddleware(BaseHTTPMiddleware):
    """Enforces no-cache headers for PHI and optional Cloudflare Access JWT checks."""

    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        path = request.url.path

        if (
            settings.cf_access_enabled
            and path.startswith("/api/")
            and path != "/api/v1/health"
        ):
            token = request.headers.get(CF_ACCESS_HEADER) or request.cookies.get(CF_ACCESS_COOKIE)
            if not token:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Missing Cloudflare Access assertion."},
                    headers=_privacy_headers(),
                )
            try:
                claims = verify_cf_access_token(token, settings)
                request.state.cf_access_email = claims.get("email")
            except (jwt.PyJWTError, ValueError, OSError):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid Cloudflare Access assertion."},
                    headers=_privacy_headers(),
                )

        response = await call_next(request)
        if path.startswith("/api/"):
            for key, value in _privacy_headers().items():
                response.headers[key] = value
        return response


def _privacy_headers() -> dict[str, str]:
    return {
        "Cache-Control": "private, no-store, max-age=0",
        "CDN-Cache-Control": "no-store",
        "Cloudflare-CDN-Cache-Control": "no-store",
        "Pragma": "no-cache",
        "X-Content-Type-Options": "nosniff",
    }
