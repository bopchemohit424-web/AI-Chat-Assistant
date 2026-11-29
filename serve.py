import uvicorn

from gemini_connection import settings


if __name__ == "__main__":
    config = settings()
    host = config.get("HOST", "127.0.0.1")
    if host not in ("127.0.0.1", "::1", "localhost") and config.get("APP_MODE") != "hosted":
        raise SystemExit("Set APP_MODE=hosted before binding to a non-loopback address.")
    proxies = config.get("TRUSTED_PROXY_IPS", "")
    if "*" in proxies:
        raise SystemExit("TRUSTED_PROXY_IPS requires explicit proxy addresses.")
    uvicorn.run(
        "app:app",
        host=host,
        port=int(config.get("PORT", "8000")),
        access_log=False,
        proxy_headers=bool(proxies),
        forwarded_allow_ips=proxies,
    )
