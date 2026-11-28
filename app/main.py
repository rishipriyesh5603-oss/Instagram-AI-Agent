from fastapi import FastAPI, Request
from pydantic import BaseModel

from app.agent import run_agent
from app.webhook import router as instagram_webhook_router
from app.video_upload import router as video_upload_router

import httpx
from dotenv import set_key
from pathlib import Path

from app.config import (
    INSTAGRAM_APP_ID,
    INSTAGRAM_APP_SECRET,
    INSTAGRAM_REDIRECT_URI,
)


app = FastAPI(
    title="Social Media AI Agent",
    description="AI Agent for Instagram and WhatsApp automation",
    version="1.0.0"
)


class ChatRequest(BaseModel):
    user_id: str
    message: str


@app.get("/")
async def home():
    return {
        "message": "Social Media AI Agent is running"
    }

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "application": "Social Media AI Agent",
        "version": "1.0.0"
    }


@app.post("/chat")
async def chat(request: ChatRequest):

    response = run_agent(
        user_id=request.user_id,
        user_message=request.message
    )

    return {
        "response": response
    }

# ==========================================
# INSTAGRAM BUSINESS LOGIN
# ==========================================

@app.get("/auth/instagram/callback")
async def instagram_callback(
    code: str | None = None,
    error: str | None = None,
):
    if error:
        return {
            "status": "error",
            "message": error,
        }

    if not code:
        return {
            "status": "error",
            "message": "Instagram authorization code was not received.",
        }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:

            # Exchange authorization code for a short-lived token
            token_response = await client.post(
                "https://api.instagram.com/oauth/access_token",
                data={
                    "client_id": INSTAGRAM_APP_ID,
                    "client_secret": INSTAGRAM_APP_SECRET,
                    "grant_type": "authorization_code",
                    "redirect_uri": INSTAGRAM_REDIRECT_URI,
                    "code": code,
                },
            )

            token_response.raise_for_status()
            token_data = token_response.json()

            short_lived_token = token_data["access_token"]

            # Exchange for a long-lived token
            long_token_response = await client.get(
                "https://graph.instagram.com/access_token",
                params={
                    "grant_type": "ig_exchange_token",
                    "client_secret": INSTAGRAM_APP_SECRET,
                    "access_token": short_lived_token,
                },
            )

            long_token_response.raise_for_status()
            long_token_data = long_token_response.json()

            long_lived_token = long_token_data["access_token"]

            # Save the token in the project's .env file
            env_path = Path(__file__).resolve().parent.parent / ".env"

            set_key(
                str(env_path),
                "INSTAGRAM_ACCESS_TOKEN",
                long_lived_token,
            )

            return {
                "status": "success",
                "message": "Instagram connected successfully.",
                "user_id": token_data.get("user_id"),
                "token_saved": True,
            }

    except httpx.HTTPStatusError as exc:
        print("Instagram API error:", exc.response.text)

        return {
            "status": "error",
            "message": (
                "Instagram token exchange failed. "
                "Check the server terminal for details."
            ),
        }

    except Exception as exc:
        print("Instagram callback error:", str(exc))

        return {
            "status": "error",
            "message": "Instagram connection failed. Check the server terminal.",
        }


@app.post("/auth/instagram/deauthorize")
async def instagram_deauthorize(request: Request):
    data = await request.json()

    print("Instagram deauthorization request:")
    print(data)

    return {
        "status": "ok"
    }


@app.post("/auth/instagram/data-deletion")
async def instagram_data_deletion(request: Request):
    data = await request.json()

    print("Instagram data deletion request:")
    print(data)

    return {
        "status": "ok"
    }

# ==========================================
# WEBHOOK
# ==========================================

app.include_router(instagram_webhook_router)
app.include_router(video_upload_router)