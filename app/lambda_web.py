"""AWS Lambda entrypoint for the FastAPI web app (Mangum ASGI adapter).

Used by the `web` Lambda function. The in-process click-flush loop is disabled
here (see app.main.run_background_flush); flushing runs as a separate
EventBridge-scheduled Lambda (app.lambda_flush).
"""
import os

# Ensure the background loop never starts inside the request Lambda.
os.environ.setdefault("RUN_BACKGROUND_FLUSH", "0")

from mangum import Mangum
from app.main import app

# api_gateway_base_path="/" because CloudFront forwards the full path unchanged.
handler = Mangum(app, lifespan="on")
