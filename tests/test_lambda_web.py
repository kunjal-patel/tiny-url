import os
import importlib


def test_health_through_mangum_handler():
    """The Mangum-wrapped handler returns 200 for GET /health via an API-Gateway-v2 event."""
    os.environ["RUN_BACKGROUND_FLUSH"] = "0"  # don't start the asyncio loop under test
    lambda_web = importlib.import_module("app.lambda_web")

    event = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": "/health",
        "rawQueryString": "",
        "headers": {"host": "example.com"},
        "requestContext": {
            "http": {"method": "GET", "path": "/health", "sourceIp": "1.2.3.4"},
        },
        "isBase64Encoded": False,
    }
    resp = lambda_web.handler(event, None)
    assert resp["statusCode"] == 200
    assert "ok" in resp["body"]


def test_background_loop_skipped_when_disabled():
    """main.run_background_flush() is False when RUN_BACKGROUND_FLUSH=0."""
    os.environ["RUN_BACKGROUND_FLUSH"] = "0"
    main = importlib.reload(importlib.import_module("app.main"))
    assert main.run_background_flush() is False
