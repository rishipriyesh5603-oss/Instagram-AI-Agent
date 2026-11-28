import base64
import os
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv
from groq import Groq

from app.agent import run_agent

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")

VISION_MODEL = os.getenv(
    "GROQ_VISION_MODEL",
    "qwen/qwen3.8-27b",
)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

GEMINI_VISION_MODEL = os.getenv(
    "GEMINI_VISION_MODEL",
    "gemini-2.5-flash",
)

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
TAVILY_SEARCH_URL = "https://api.tavily.com/search"

INSTAGRAM_ACCESS_TOKEN = os.getenv("INSTAGRAM_ACCESS_TOKEN")

INSTAGRAM_API_VERSION = os.getenv(
    "INSTAGRAM_API_VERSION",
    "v26.0",
)

MAX_IMAGE_BYTES = 8 * 1024 * 1024
VISION_TIMEOUT_SECONDS = 25.0
RESEARCH_TIMEOUT_SECONDS = 8.0


# =========================================================
# MODEL ERROR DETECTION
# =========================================================

def _should_use_gemini(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None)
    error_text = str(exc).lower()

    return (
        status_code in (413, 429)
        or (
            isinstance(status_code, int)
            and 500 <= status_code < 600
        )
        or "rate_limit" in error_text
        or "rate limit" in error_text
        or "tokens per day" in error_text
        or "tokens per minute" in error_text
        or "timeout" in error_text
        or "connection error" in error_text
    )


# =========================================================
# RESOLVE IMAGE URL
# =========================================================

def _resolve_image_url(
    media_id: str = "",
    image_url: str = "",
) -> str:

    candidate = (image_url or "").strip()

    if (
        candidate
        and urlparse(candidate).scheme == "https"
    ):
        return candidate

    if not media_id or not INSTAGRAM_ACCESS_TOKEN:
        return ""

    endpoint = (
        f"https://graph.instagram.com/"
        f"{INSTAGRAM_API_VERSION}/{media_id}"
    )

    try:
        response = httpx.get(
            endpoint,
            params={
                "fields": "media_url,media_type",
                "access_token": INSTAGRAM_ACCESS_TOKEN,
            },
            timeout=20.0,
        )

        response.raise_for_status()
        data = response.json()

        media_type = str(
            data.get("media_type", "")
        ).upper()

        if media_type == "IMAGE":
            return str(data.get("media_url", "") or "")

        if media_type == "CAROUSEL_ALBUM":
            children = data.get("children", {}).get("data", [])

            for child in children:
                child_id = child.get("id")

                if not child_id:
                    continue

                child_response = httpx.get(
                    (
                        "https://graph.instagram.com/"
                        f"{INSTAGRAM_API_VERSION}/{child_id}"
                    ),
                    params={
                        "fields": "media_url,media_type",
                        "access_token": INSTAGRAM_ACCESS_TOKEN,
                    },
                    timeout=20.0,
                )

                child_response.raise_for_status()
                child_data = child_response.json()

                if (
                    str(child_data.get("media_type", "")).upper()
                    == "IMAGE"
                ):
                    return str(
                        child_data.get("media_url", "") or ""
                    )

        print(
            "[POST] Graph API returned media type "
            f"{media_type!r}; no image URL resolved."
        )

    except Exception as exc:
        print("[POST] Graph API image resolution failed:", exc)

    return ""


# =========================================================
# DOWNLOAD IMAGE
# =========================================================

def _fetch_image_data_url(image_url: str) -> str:

    if not image_url:
        return ""

    if urlparse(image_url).scheme != "https":
        return ""

    try:
        with httpx.Client(
            follow_redirects=True,
            timeout=VISION_TIMEOUT_SECONDS,
            headers={"User-Agent": "Mozilla/5.0"},
        ) as client:

            response = client.get(image_url)
            response.raise_for_status()

        content_type = (
            response.headers.get("content-type", "")
            .split(";")[0]
            .lower()
        )

        if not content_type.startswith("image/"):
            print(
                "[POST] URL did not return an image:",
                content_type,
            )
            return ""

        if len(response.content) > MAX_IMAGE_BYTES:
            print("[POST] Image exceeds the 8 MB limit.")
            return ""

        encoded = base64.b64encode(
            response.content
        ).decode("ascii")

        return f"data:{content_type};base64,{encoded}"

    except Exception as exc:
        print("[POST] Image download failed:", exc)
        return ""


# =========================================================
# GROQ VISION
# =========================================================

def _analyze_with_groq(
    image_data_url: str,
    prompt: str,
) -> str:

    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is not configured.")

    client = Groq(
        api_key=GROQ_API_KEY,
        max_retries=0,
        timeout=VISION_TIMEOUT_SECONDS,
    )

    response = client.chat.completions.create(
        model=VISION_MODEL,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": prompt,
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": image_data_url,
                        },
                    },
                ],
            }
        ],
        temperature=0.2,
        max_completion_tokens=650,
    )

    answer = (
        response.choices[0].message.content or ""
    ).strip()

    if not answer:
        raise RuntimeError(
            "Groq returned an empty image-analysis response."
        )

    return answer


# =========================================================
# GEMINI VISION FALLBACK
# =========================================================

def _analyze_with_gemini(
    image_data_url: str,
    prompt: str,
) -> str:

    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    from google import genai
    from google.genai import types

    header, encoded = image_data_url.split(",", 1)

    mime_type = (
        header.split(";")[0].replace("data:", "")
    )

    image_bytes = base64.b64decode(encoded)

    client = genai.Client(api_key=GEMINI_API_KEY)

    result = client.models.generate_content(
        model=GEMINI_VISION_MODEL,
        contents=[
            prompt,
            types.Part.from_bytes(
                data=image_bytes,
                mime_type=mime_type,
            ),
        ],
        config=types.GenerateContentConfig(
            temperature=0.2,
            max_output_tokens=650,
        ),
    )

    answer = (result.text or "").strip()

    if not answer:
        raise RuntimeError(
            "Gemini returned an empty image-analysis response."
        )

    return answer


# =========================================================
# ANALYZE IMAGE
# =========================================================

def _analyze_image(
    image_url: str,
    caption: str = "",
) -> str:

    # Do not use the caption as evidence.
    image_data_url = _fetch_image_data_url(image_url)

    if not image_data_url:
        print("[POST] Could not download the image.")
        return ""

    prompt = """
You are analyzing the actual pixels of one Instagram image.
The image itself is your primary evidence.

Carefully inspect:
- The main subject and visible actions.
- Text, memes, screenshots and embedded graphics.
- Logos, objects and relationships between visual elements.
- The likely message or joke, if supported by the image.

Accuracy rules:
- Describe what is actually visible.
- Read embedded text carefully.
- Do not invent names, events, teams, locations or text.
- Do not identify real people by their faces.
- Do not mistake an embedded screenshot for the main scene.
- Separate visible facts from uncertain interpretations.
- If something is unclear, say so.
- Provide enough specific information for a short follow-up reply.

Return concise but useful visual observations.
"""

    try:
        answer = _analyze_with_groq(
            image_data_url,
            prompt,
        )

        print(f"[POST] Image analyzed with Groq/{VISION_MODEL}")
        return answer

    except Exception as exc:
        print("[POST] Groq vision failed:", exc)

        if not _should_use_gemini(exc):
            return ""

        if not GEMINI_API_KEY:
            print("[POST] Gemini API key is missing.")
            return ""

        print("[POST] Trying Gemini vision fallback.")

        try:
            answer = _analyze_with_gemini(
                image_data_url,
                prompt,
            )

            print(
                "[POST] Image analyzed with "
                f"Gemini/{GEMINI_VISION_MODEL}"
            )

            return answer

        except Exception as fallback_error:
            print(
                "[POST] Gemini fallback failed:",
                fallback_error,
            )
            return ""


# =========================================================
# RESEARCH IMAGE CONTEXT
# =========================================================

def _research_visual_context(
    image_analysis: str,
) -> str:

    if not TAVILY_API_KEY:
        print("[RESEARCH] TAVILY_API_KEY is missing.")
        return ""

    if not image_analysis.strip():
        print("[RESEARCH] No image observations available.")
        return ""

    query = f"""
Find reliable sources that directly match these image observations.

Image observations:
{image_analysis[:650]}

Search for the same photograph or documented event.
Do not assume that similar-looking images show the same event.
Exclude unrelated articles.
"""

    try:
        response = httpx.post(
            TAVILY_SEARCH_URL,
            json={
                "api_key": TAVILY_API_KEY,
                "query": query,
                "search_depth": "basic",
                "max_results": 3,
                "include_answer": False,
            },
            timeout=RESEARCH_TIMEOUT_SECONDS,
        )

        response.raise_for_status()

        results = response.json().get("results", [])
        research_items = []

        for result in results:
            title = str(result.get("title") or "").strip()
            url = str(result.get("url") or "").strip()
            content = str(result.get("content") or "").strip()

            if not title or not url or not content:
                continue

            research_items.append(
                f"Source title: {title}\n"
                f"Source URL: {url}\n"
                f"Source content: {content[:350]}"
            )

        if not research_items:
            print("[RESEARCH] No usable results.")
            return ""

        print(
            f"[RESEARCH] Retrieved {len(research_items)} sources."
        )

        return "\n\n".join(research_items)

    except Exception as exc:
        print("[RESEARCH] Search failed:", exc)
        return ""


# =========================================================
# CHAT ABOUT AN INSTAGRAM POST
# =========================================================

def chat_about_post(
    user_id: str,
    post_title: str = "",
    post_url: str = "",
    user_message: str = "",
    media_id: str = "",
    image_url: str = "",
) -> dict:

    # Keep these arguments for compatibility with existing callers.
    message = (user_message or "").strip()

    resolved_url = _resolve_image_url(
        media_id=media_id,
        image_url=image_url,
    )

    # STEP 1: Analyze the image.
    image_analysis = (
        _analyze_image(resolved_url)
        if resolved_url
        else ""
    )

    # STEP 2: Research may be retained for diagnostics,
    # but it will NOT be sent to the final response model.
    web_research = (
        _research_visual_context(image_analysis)
        if image_analysis
        else ""
    )

    # STEP 3: Build evidence from image analysis only.
    if image_analysis:
        evidence = (
            "OBSERVATIONS FROM THE ACTUAL IMAGE:\n"
            + image_analysis
        )
    else:
        evidence = ""

    # STEP 4: Ask for a short, natural response.
    if message:
        request = f"""
The user shared an Instagram post and asked:
{message}

Answer the user's exact question using the image observations.

Rules:
- Use simple, everyday English.
- Maximum 30 words.
- Prefer one short sentence; use two only if necessary.
- Answer directly and naturally, like a real Instagram conversation.
- Explain the main meaning, joke or context when supported by the image.
- Do not list every object, person, color or background detail.
- Do not repeat the full image analysis.
- Do not invent facts or identities.
- If the answer is unclear from the image, say so briefly.
"""
    elif image_analysis:
        request = """
Someone shared an Instagram post without asking a question.

Write a natural Instagram reply about the post.

Rules:
- Maximum 30 words.
- Prefer one short sentence; use two only if necessary.
- Use simple, everyday English.
- Explain the main meaning, joke or message.
- Focus on the most interesting or important detail.
- Do not describe every object, person, color or background detail.
- Do not repeat the entire image analysis.
- Do not invent facts, names or identities.
- If the meaning is unclear, say so briefly.
"""
    else:
        request = """
The Instagram image could not be analyzed.

Reply briefly and naturally, in no more than 15 words.
Explain that you could not view the image clearly and ask what the user
would like to know about it.
"""

    if evidence:
        request += (
            "\n\nIMAGE EVIDENCE:\n"
            + evidence
        )

    # STEP 5: Generate the final response.
    reply = run_agent(
        user_id=user_id,
        user_message=request,
        additional_context="",
        use_history=False,
    )

    # Enforce a short reply if the model ignores the instructions.
    reply = (reply or "").strip()

    if not reply:
        reply = "I couldn't understand the post clearly. Could you share more details?"

    return {
        "reply": reply,
        "image_analysis": image_analysis or None,
        "web_research": web_research or None,
    }

