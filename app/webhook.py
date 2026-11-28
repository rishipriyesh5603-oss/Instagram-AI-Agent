import os
import asyncio
import httpx
import re

from fastapi import (
    APIRouter,
    Request,
    Query,
    HTTPException,
)

from fastapi.responses import PlainTextResponse

from app.agent import run_agent
from app.config import META_VERIFY_TOKEN

from app.reel_chat import chat_about_reel
from app.post_chat import chat_about_post

from app.memory import (
    get_all_reel_contexts,
    save_active_media_context,
    get_active_media_context,
)


# =========================================================
# CONFIGURATION
# =========================================================

router = APIRouter()

INSTAGRAM_ACCESS_TOKEN = os.getenv(
    "INSTAGRAM_ACCESS_TOKEN"
)

INSTAGRAM_API_VERSION = os.getenv(
    "INSTAGRAM_API_VERSION",
    "v26.0",
)

INSTAGRAM_MESSAGES_URL = (
    "https://graph.instagram.com/"
    f"{INSTAGRAM_API_VERSION}/me/messages"
)

# Avoid processing duplicate webhook messages.
processed_messages = set()


# =========================================================
# SEND INSTAGRAM MESSAGE
# =========================================================

async def send_instagram_message(
    recipient_id: str,
    message_text: str,
):

    if not INSTAGRAM_ACCESS_TOKEN:

        raise RuntimeError(
            "INSTAGRAM_ACCESS_TOKEN is missing."
        )

    message_text = str(
        message_text or ""
    ).strip()

    if not message_text:

        print(
            "[SEND] Cannot send an empty message."
        )

        return None

    max_length = 1000

    chunks = []

    while len(message_text) > max_length:

        split_at = message_text.rfind(
            "\n\n",
            0,
            max_length,
        )

        if split_at < max_length // 2:

            split_at = message_text.rfind(
                ". ",
                0,
                max_length,
            )

        if split_at < max_length // 2:

            split_at = message_text.rfind(
                " ",
                0,
                max_length,
            )

        if split_at < max_length // 2:

            split_at = max_length

        chunks.append(
            message_text[:split_at].strip()
        )

        message_text = message_text[
            split_at:
        ].strip()

    if message_text:

        chunks.append(message_text)

    headers = {
        "Authorization": (
            f"Bearer {INSTAGRAM_ACCESS_TOKEN}"
        ),
        "Content-Type": "application/json",
    }

    results = []

    async with httpx.AsyncClient(
        timeout=30.0
    ) as client:

        for index, chunk in enumerate(
            chunks,
            start=1,
        ):

            payload = {
                "recipient": {
                    "id": recipient_id,
                },
                "message": {
                    "text": chunk,
                },
            }

            response = await client.post(
                INSTAGRAM_MESSAGES_URL,
                headers=headers,
                json=payload,
            )

            if response.is_error:

                print(
                    "[SEND] Instagram API error:",
                    response.status_code,
                    response.text,
                )

                response.raise_for_status()

            results.append(
                response.json()
            )

            print(
                f"[SEND] Message {index}/"
                f"{len(chunks)} sent successfully."
            )

    return results


# =========================================================
# WEBHOOK VERIFICATION
# =========================================================

@router.get("/webhook/instagram")
async def verify_instagram_webhook(

    hub_mode: str | None = Query(
        None,
        alias="hub.mode",
    ),

    hub_verify_token: str | None = Query(
        None,
        alias="hub.verify_token",
    ),

    hub_challenge: str | None = Query(
        None,
        alias="hub.challenge",
    ),

):

    if (
        hub_mode == "subscribe"
        and hub_verify_token == META_VERIFY_TOKEN
    ):

        print(
            "[WEBHOOK] Instagram verification successful."
        )

        return PlainTextResponse(
            content=hub_challenge or ""
        )

    raise HTTPException(
        status_code=403,
        detail="Webhook verification failed",
    )


# =========================================================
# EXTRACT REEL INFORMATION
# =========================================================

def extract_reel_info(
    message: dict,
) -> dict | None:

    for attachment in message.get(
        "attachments",
        [],
    ):

        if attachment.get("type") != "ig_reel":

            continue

        payload = attachment.get(
            "payload",
            {},
        )

        reel_url = str(
            payload.get("url") or ""
        ).strip()

        reel_title = str(
            payload.get("title") or ""
        ).strip()

        if not reel_url:

            print(
                "[REEL] Attachment does not contain a URL."
            )

            return None

        print("[REEL] Reel detected.")

        return {
            "url": reel_url,
            "title": reel_title,
        }

    return None


# =========================================================
# EXTRACT POST INFORMATION
# =========================================================

def extract_post_info(
    message: dict,
) -> dict | None:

    for attachment in message.get(
        "attachments",
        [],
    ):

        if attachment.get("type") != "ig_post":

            continue

        payload = attachment.get(
            "payload",
            {},
        )

        title = str(
            payload.get("title") or ""
        ).strip()

        url = str(
            payload.get("url") or ""
        ).strip()

        image_url = str(
            payload.get("image_url")
            or payload.get("media_url")
            or ""
        ).strip()

        media_id = str(
            payload.get("ig_post_media_id") or ""
        ).strip()

        print("[POST] Instagram post detected.")

        print(
            "[POST] Media ID:",
            media_id
        )

        print(
            "[POST] Attachment URL available:",
            bool(url),
        )

        return {
            "title": title,
            "url": url,
            "media_id": media_id,
            "image_url": image_url or url,
        }

    return None


# =========================================================
# DETECT REEL FOLLOW-UP QUESTIONS
# =========================================================

def asks_about_reel(
    message_text: str,
) -> bool:

    question = message_text.lower().strip()

    question = re.sub(
        r"[^\w\s]",
        " ",
        question,
    )

    question = re.sub(
        r"\s+",
        " ",
        question,
    ).strip()

    phrases = [

        "reel",
        "video",
        "clip",
        "frames",

        "in the video",
        "in that video",
        "in this video",

        "in the reel",
        "in that reel",
        "in this reel",

        "shared reel",
        "previous reel",
        "earlier reel",
        "latest reel",
        "last reel",
        "first reel",
        "second reel",

        "what does he say",
        "what did he say",
        "what is he saying",
        "what he is saying",
        "what hes saying",

        "what is he talking about",
        "tell me what he said",
        "tell me what he is saying",

        "translate what he said",
        "translate this dialogue",
        "transcribe this",
        "write the dialogue",

        "what does the person say",
        "what is the person saying",
        "what did the person say",

        "what does she say",
        "what did she say",
        "what is she saying",

        "what are they saying",
        "what is being said",
        "what are they talking about",

        "what happened in the video",
        "what happens in the video",
        "what is happening in the video",
        "what happens at the end",

        "who is speaking",
        "who is talking",
        "who is in the video",

        "what is shown in the video",
        "explain the video",
        "explain this reel",

        "compare reels",
        "compare videos",

        "transcript",
        "dialogue",
        "audio",
        "voice",
        "speech",

        "what is the main point",
        "what is the joke",
        "explain the joke",
    ]

    return any(
        phrase in question
        for phrase in phrases
    )


# =========================================================
# BUILD HISTORICAL REEL CONTEXT
# =========================================================

def build_reel_context(
    message_text: str,
    reel_contexts: list,
) -> str:

    question = message_text.lower()

    compare_intent = any(
        phrase in question
        for phrase in [
            "compare",
            "comparison",
            "both reels",
            "both videos",
            "these two",
            "difference between",
            "which one is funnier",
        ]
    )

    if compare_intent:

        selected_reels = reel_contexts[:2]

    elif any(
        phrase in question
        for phrase in [
            "first reel",
            "first video",
            "1st reel",
            "1st video",
            "oldest reel",
        ]
    ):

        selected_reels = reel_contexts[-1:]

    elif any(
        phrase in question
        for phrase in [
            "second reel",
            "second video",
            "2nd reel",
            "2nd video",
        ]
    ):

        selected_reels = reel_contexts[1:2]

    else:

        selected_reels = reel_contexts[:1]

    if not selected_reels:

        return ""

    reel_summaries = []

    for index, reel in enumerate(
        selected_reels,
        start=1,
    ):

        title = str(
            reel.get("reel_title") or ""
        )

        url = str(
            reel.get("reel_url") or ""
        )

        analysis = str(
            reel.get("video_analysis") or ""
        )

        reel_summaries.append(
            f"""
Saved Reel {index}

Caption/title: {title}

URL: {url}

Visual analysis and audio transcript:

{analysis[:7000]}
"""
        )

    return f"""
You are answering a question about a previously shared Reel.

Use the saved Reel analysis as your evidence.

{''.join(reel_summaries)}

User question:

{message_text}

Instructions:

- Answer the user's question directly using the saved Reel analysis.
- For spoken words, use the AUDIO TRANSCRIPT as the primary evidence.
- Do not infer dialogue from visuals, facial expressions, captions,
  titles, or the general topic.
- Preserve actual wording and sentence order.
- Do not replace a requested transcript with a summary.
- Automatically identify the language or languages in the transcript.

LANGUAGE OUTPUT:

- Hindi: Hinglish and English translation.
- Telugu: Teluglish and English translation.
- Tamil: Tanglish and English translation.
- Kannada: Kanglish and English translation.
- Malayalam: Manglish and English translation.
- Other languages: Romanized transcription and English translation.
- English: English transcript only.

Do not output native-language script.

If a word is unclear, use [unclear].

If transcription is unavailable, clearly say so.

Use visual notes for visible objects, actions, and scenes.

Do not claim sampled frames show the entire video.

For "what is being said?", include the complete available dialogue.
"""


# =========================================================
# DETECT EXPLICIT HISTORICAL MEDIA REFERENCES
# =========================================================

def asks_for_historical_reel(
    message_text: str
) -> bool:

    question = message_text.lower()

    historical_phrases = [
        "previous reel",
        "earlier reel",
        "old reel",
        "first reel",
        "second reel",
        "last reel",
        "older reel",
        "previous video",
        "earlier video",
        "old video",
        "first video",
        "second video",
        "compare reels",
        "compare videos",
        "both reels",
        "both videos",
    ]

    return any(
        phrase in question
        for phrase in historical_phrases
    )


# =========================================================
# PROCESS INSTAGRAM MESSAGE
# =========================================================

async def process_instagram_message(
    sender_id: str,
    message: dict,
):

    if not sender_id:

        print(
            "[WEBHOOK] Ignoring message without sender ID."
        )

        return

    if message.get("is_echo"):

        print(
            "[WEBHOOK] Ignoring echo message."
        )

        return

    message_id = message.get("mid")

    if (
        message_id
        and message_id in processed_messages
    ):

        print(
            "[WEBHOOK] Ignoring duplicate message:",
            message_id,
        )

        return

    if message_id:

        processed_messages.add(message_id)

    user_id = f"instagram:{sender_id}"

    message_text = str(
        message.get("text") or ""
    ).strip()

    print(
        "\n[WEBHOOK] Instagram user:",
        sender_id,
    )

    print(
        "[WEBHOOK] Message:",
        repr(message_text),
    )

    # -----------------------------------------------------
    # CASE 1: USER SHARES A REEL
    # -----------------------------------------------------

    reel_info = extract_reel_info(message)

    if reel_info:

        print(
            "[REEL] Starting Reel analysis."
        )

        try:

            result = await asyncio.to_thread(
                chat_about_reel,
                user_id=user_id,
                reel_url=reel_info["url"],
                user_message=message_text,
                reel_title=reel_info.get(
                    "title",
                    "",
                ),
            )

            ai_response = (
                result.get("reply", "")
                if isinstance(result, dict)
                else str(result or "")
            )

            if not ai_response:

                ai_response = (
                    "I received your Reel, but couldn't "
                    "analyze it properly. Please try again."
                )

            print(
                "[REEL] Reply:",
                str(ai_response)[:500],
            )

            await send_instagram_message(
                recipient_id=sender_id,
                message_text=str(ai_response),
            )

        except Exception as exc:

            import traceback

            print(
                "[REEL] Processing failed:",
                repr(exc),
            )

            traceback.print_exc()

            await send_instagram_message(
                recipient_id=sender_id,
                message_text=(
                    "I received your Reel, but couldn't "
                    "analyze it right now. Please try again."
                ),
            )

        return

    # -----------------------------------------------------
    # CASE 2: USER SHARES AN IMAGE OR POST
    # -----------------------------------------------------

    post_info = extract_post_info(message)

    if post_info:

        print(
            "[POST] Starting image analysis."
        )

        try:

            result = await asyncio.to_thread(
                chat_about_post,

                user_id=user_id,

                post_title=post_info.get(
                    "title",
                    "",
                ),

                post_url=post_info.get(
                    "url",
                    "",
                ),

                user_message=message_text,

                media_id=post_info.get(
                    "media_id",
                    "",
                ),

                image_url=(
                    post_info.get("image_url")
                    or post_info.get("url")
                    or ""
                ),
            )

            if isinstance(result, dict):

                ai_response = (
                    result.get("reply") or ""
                )

                image_analysis = (
                    result.get("image_analysis") or ""
                )

                web_research = (
                    result.get("web_research") or ""
                )

            else:

                ai_response = str(
                    result or ""
                )

                image_analysis = ""
                web_research = ""

            # -------------------------------------------------
            # SAVE IMAGE AS ACTIVE MEDIA
            # -------------------------------------------------

            if image_analysis:

                save_active_media_context(
                    user_id=user_id,
                    media_type="image",
                    media_id=post_info.get(
                        "media_id",
                        ""
                    ),
                    media_url=(
                        post_info.get("image_url")
                        or post_info.get("url")
                        or ""
                    ),
                    media_title=post_info.get(
                        "title",
                        ""
                    ),
                    analysis=image_analysis,
                    web_research=web_research,
                )

                print(
                    "[MEDIA] Active context set to the newly shared image."
                )

            if not ai_response:

                ai_response = (
                    "I received your post. "
                    "What would you like to know about it?"
                )

            print(
                "[POST] Image analysis available:",
                bool(image_analysis),
            )

            print(
                "[POST] Web research available:",
                bool(web_research),
            )

            print(
                "[POST] Reply:",
                str(ai_response)[:500],
            )

            await send_instagram_message(
                recipient_id=sender_id,
                message_text=str(ai_response),
            )

        except Exception as exc:

            import traceback

            print(
                "[POST] Processing failed:",
                repr(exc),
            )

            traceback.print_exc()

            await send_instagram_message(
                recipient_id=sender_id,
                message_text=(
                    "I received your post, but couldn't "
                    "analyze it properly. Please try again."
                ),
            )

        return

    # -----------------------------------------------------
    # CASE 3: ORDINARY TEXT OR FOLLOW-UP QUESTION
    # -----------------------------------------------------

    if not message_text:

        print(
            "[WEBHOOK] Empty message without a supported attachment."
        )

        return

    print(
        "[WEBHOOK] Processing ordinary text:",
        message_text,
    )

    try:

        # -------------------------------------------------
        # A. CHECK FOR EXPLICIT HISTORICAL REEL REQUEST
        # -------------------------------------------------

        if asks_for_historical_reel(message_text):

            reel_contexts = (
                get_all_reel_contexts(user_id) or []
            )

            if reel_contexts:

                print(
                    "[REEL] Explicit historical Reel reference."
                )

                historical_context = build_reel_context(
                    message_text=message_text,
                    reel_contexts=reel_contexts,
                )

                ai_response = await asyncio.to_thread(
                    run_agent,

                    user_id=user_id,

                    user_message=historical_context,

                    additional_context="",

                    use_history=False,
                )

                await send_instagram_message(
                    recipient_id=sender_id,
                    message_text=str(ai_response),
                )

                return

        # -------------------------------------------------
        # B. GET ACTIVE MEDIA CONTEXT
        # -------------------------------------------------

        active_media = get_active_media_context(
            user_id
        )

        if active_media:

            media_type = str(
                active_media.get("media_type") or "media"
            ).lower()

            media_analysis = str(
                active_media.get("analysis") or ""
            )

            media_research = str(
                active_media.get("web_research") or ""
            )

            media_title = str(
                active_media.get("media_title") or ""
            )

            media_url = str(
                active_media.get("media_url") or ""
            )

            print(
                f"[MEDIA] Active context found: type={media_type}"
            )

            # -------------------------------------------------
            # BUILD UNIFIED MEDIA PROMPT
            # -------------------------------------------------

            active_media_prompt = f"""
You are an intelligent Instagram assistant.

The user has previously shared media.

The latest shared media is the ACTIVE MEDIA.

ACTIVE MEDIA TYPE:
{media_type}

MEDIA TITLE:
{media_title or "Not provided"}

MEDIA URL:
{media_url or "Not provided"}


==================================================
MEDIA ANALYSIS
==================================================

{media_analysis[:10000]}


==================================================
RELATED WEB RESEARCH
==================================================

{media_research[:4000] or "No web research is available."}


==================================================
CURRENT USER MESSAGE
==================================================

{message_text}


==================================================
INSTRUCTIONS
==================================================

1. First determine whether the user's message is a follow-up
   about the active media.

2. Short contextual questions must be treated as follow-ups
   when an active media item exists.

   Examples:

   - What questions are there?
   - What topics does it cover?
   - What is written?
   - Explain this.
   - What is the main point?
   - What does it mean?
   - Explain question number 5.
   - What is he saying?
   - Translate this.
   - Give me the complete transcript.

3. If the message is about the active media, use the active
   media analysis as the source of evidence.

4. NEVER substitute an older Reel for the active image.

5. If the active media is an image:
   - Read the visible text.
   - Extract question numbers.
   - Extract names and headings.
   - Explain diagrams and concepts.
   - Answer questions based on the image.
   - Use related research only when relevant.

6. If the active media is a Reel:
   - Use the audio transcript for spoken dialogue.
   - Use visual analysis for scenes and actions.
   - Use OCR or extracted visual text for displayed text.
   - Do not infer speech from visual descriptions.

7. If the user asks about something that is not present
   in the media, clearly state that it is unavailable.

8. Do not invent names, numbers, questions, or facts.

9. Do not identify real people from their faces.

10. If the message is unrelated to the active media,
    answer as a normal general assistant.

11. Do not force the active media context into unrelated
    questions.

12. Answer directly using simple English.

13. Answer every part of the question.

14. Keep answers concise unless the user requests
    a detailed explanation or complete transcript.
"""

            # -------------------------------------------------
            # GENERATE ANSWER
            # -------------------------------------------------

            ai_response = await asyncio.to_thread(
                run_agent,

                user_id=user_id,

                user_message=active_media_prompt,

                additional_context="",

                use_history=False,
            )

            print(
                "[MEDIA] Active media follow-up answered."
            )

            await send_instagram_message(
                recipient_id=sender_id,
                message_text=str(ai_response),
            )

            return

        # -------------------------------------------------
        # C. HISTORICAL REEL FALLBACK
        # -------------------------------------------------

        # If no active media exists, only retrieve old Reel
        # context when the user explicitly refers to a Reel.

        if asks_about_reel(message_text):

            reel_contexts = (
                get_all_reel_contexts(user_id) or []
            )

            if reel_contexts:

                print(
                    "[REEL] Retrieving historical Reel context."
                )

                additional_context = build_reel_context(
                    message_text=message_text,
                    reel_contexts=reel_contexts,
                )

                ai_response = await asyncio.to_thread(
                    run_agent,

                    user_id=user_id,

                    user_message=additional_context,

                    additional_context="",

                    use_history=False,
                )

                await send_instagram_message(
                    recipient_id=sender_id,
                    message_text=str(ai_response),
                )

                return

        # -------------------------------------------------
        # D. GENERAL CONVERSATION
        # -------------------------------------------------

        print(
            "[WEBHOOK] No active media context found."
        )

        print(
            "[WEBHOOK] Sending message to general AI agent."
        )

        ai_response = await asyncio.to_thread(
            run_agent,

            user_id=user_id,

            user_message=message_text,
        )

        await send_instagram_message(
            recipient_id=sender_id,
            message_text=str(ai_response),
        )

    except Exception as exc:

        import traceback

        print(
            "[WEBHOOK] Message processing failed:",
            repr(exc),
        )

        traceback.print_exc()


# =========================================================
# RECEIVE INSTAGRAM WEBHOOK EVENTS
# =========================================================

@router.post("/webhook/instagram")
async def receive_instagram_webhook(
    request: Request,
):

    data = await request.json()

    print(
        "\n========== INSTAGRAM WEBHOOK =========="
    )

    print(data)

    print(
        "=======================================\n"
    )

    try:

        for entry in data.get("entry", []):

            # ---------------------------------------------
            # FORMAT 1: ENTRY -> MESSAGING[]
            # ---------------------------------------------

            for messaging_event in entry.get(
                "messaging",
                [],
            ):

                sender = messaging_event.get(
                    "sender",
                    {},
                )

                message = messaging_event.get(
                    "message",
                    {},
                )

                if not message:

                    continue

                await process_instagram_message(
                    sender_id=sender.get("id"),
                    message=message,
                )

            # ---------------------------------------------
            # FORMAT 2: ENTRY -> CHANGES[]
            # ---------------------------------------------

            for change in entry.get(
                "changes",
                [],
            ):

                if change.get("field") != "messages":

                    continue

                value = change.get(
                    "value",
                    {},
                )

                sender = value.get(
                    "sender",
                    {},
                )

                message = value.get(
                    "message",
                    {},
                )

                if not message:

                    continue

                await process_instagram_message(
                    sender_id=sender.get("id"),
                    message=message,
                )

    except Exception as exc:

        import traceback

        print(
            "[WEBHOOK] Error receiving Instagram event:",
            repr(exc),
        )

        traceback.print_exc()

    return {
        "status": "ok"
    }