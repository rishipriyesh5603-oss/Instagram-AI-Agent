import os
from dotenv import load_dotenv

# Load variables from .env
load_dotenv()


# ==============================
# GROQ
# ==============================

GROQ_API_KEY = os.getenv("GROQ_API_KEY")

if not GROQ_API_KEY:
    raise ValueError("GROQ_API_KEY is not set in the .env file")


# ==============================
# INSTAGRAM
# ==============================

INSTAGRAM_ACCESS_TOKEN = os.getenv("INSTAGRAM_ACCESS_TOKEN")

if not INSTAGRAM_ACCESS_TOKEN:
    raise ValueError(
        "INSTAGRAM_ACCESS_TOKEN is not set in the .env file"
    )


# ==============================
# META WEBHOOK
# ==============================

META_VERIFY_TOKEN = os.getenv("META_VERIFY_TOKEN")

if not META_VERIFY_TOKEN:
    raise ValueError(
        "META_VERIFY_TOKEN is not set in the .env file"
    )

# ========================
# ========================
INSTAGRAM_APP_ID = os.getenv("INSTAGRAM_APP_ID")
INSTAGRAM_APP_SECRET = os.getenv("INSTAGRAM_APP_SECRET")

if not INSTAGRAM_APP_ID:
    raise ValueError("INSTAGRAM_APP_ID is missing from .env")

if not INSTAGRAM_APP_SECRET:
    raise ValueError("INSTAGRAM_APP_SECRET is missing from .env")


# ====================

INSTAGRAM_REDIRECT_URI = os.getenv("INSTAGRAM_REDIRECT_URI")

if not INSTAGRAM_REDIRECT_URI:
    raise ValueError("INSTAGRAM_REDIRECT_URI is missing from .env")


WHATSAPP_ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN")
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
WHATSAPP_VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN")