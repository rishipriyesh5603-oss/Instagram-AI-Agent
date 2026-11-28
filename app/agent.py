from langchain_groq import ChatGroq

from langchain_core.messages import (
    SystemMessage,
    HumanMessage,
    AIMessage,
)

from groq import (
    RateLimitError,
    APIStatusError,
    APIConnectionError,
)

from app.config import GROQ_API_KEY

from app.prompts import SYSTEM_PROMPT

from app.memory import (
    get_history,
    add_message
)


# =========================================================
# CONFIGURATION
# =========================================================

PRIMARY_MODEL = "openai/gpt-oss-120b"

FALLBACK_MODEL = "openai/gpt-oss-20b"

MAX_CONTEXT_CHARS = 10000

MAX_HISTORY_MESSAGES = 4

MAX_HISTORY_CHARS = 700


# =========================================================
# MODEL INITIALIZATION
# =========================================================

def build_llm(model_name, max_tokens=1800):

    return ChatGroq(
        api_key=GROQ_API_KEY,
        model=model_name,
        temperature=0.2,
        max_tokens=max_tokens,
        max_retries=1,
        timeout=60
    )


llm = build_llm(
    PRIMARY_MODEL
)

fallback_llm = build_llm(
    FALLBACK_MODEL
)


# =========================================================
# ERROR HANDLING
# =========================================================

def _is_token_limit_error(exc):

    status = getattr(
        exc,
        "status_code",
        None
    )

    message = str(exc).lower()

    return (
        isinstance(exc, RateLimitError)
        or status in (413, 429)
        or "rate_limit_exceeded" in message
        or "tokens per minute" in message
        or "tokens per day" in message
        or "request too large" in message
    )


# =========================================================
# TEXT UTILITIES
# =========================================================

def _compact(text, limit):

    text = (
        text or ""
    ).strip()

    if len(text) <= limit:
        return text

    return (
        text[:limit]
        .rsplit(" ", 1)[0]
        .rstrip()
        + "..."
    )


def _content_to_text(content):

    if isinstance(content, str):
        return content.strip()

    if isinstance(content, list):

        parts = []

        for item in content:

            if (
                isinstance(item, dict)
                and item.get("text")
            ):

                parts.append(
                    str(item["text"])
                )

            elif getattr(item, "text", None):

                parts.append(
                    str(item.text)
                )

        return "\n".join(parts).strip()

    return str(
        content or ""
    ).strip()


# =========================================================
# MODEL INVOCATION
# =========================================================

def _invoke_model(messages, use_fallback=False):

    model = (
        fallback_llm
        if use_fallback
        else llm
    )

    return model.invoke(messages)


# =========================================================
# HISTORY LOADING
# =========================================================

def _load_history(user_id):

    try:

        history = get_history(user_id) or []

        history = history[-MAX_HISTORY_MESSAGES:]

        history = sorted(
            history,
            key=lambda item: item.get("created_at", "")
        )

        messages = []

        for item in history:

            content = (
                item.get("content") or ""
            ).strip()

            if not content:
                continue

            content = _compact(
                content,
                MAX_HISTORY_CHARS
            )

            if item.get("role") == "user":

                messages.append(
                    HumanMessage(
                        content=content
                    )
                )

            elif item.get("role") == "assistant":

                messages.append(
                    AIMessage(
                        content=content
                    )
                )

        return messages

    except Exception as exc:

        print(
            "[MEMORY] History loading failed:",
            repr(exc)
        )

        return []


# =========================================================
# FALLBACK ANSWER
# =========================================================

def _fallback_answer(
    final_prompt,
    use_history=False
):

    fallback_messages = [
        SystemMessage(
            content="""
You are an accurate Instagram AI assistant.

Answer the exact question.

Use supplied evidence.

Prioritize original source evidence.

Never invent dialogue, names, objects, numbers,
events or other information.

If something is unclear, acknowledge the uncertainty.

Use natural, concise language.
"""
        ),

        HumanMessage(
            content=_compact(
                final_prompt,
                9000
            )
        )
    ]

    response = _invoke_model(
        fallback_messages,
        use_fallback=True
    )

    return _content_to_text(
        getattr(response, "content", "")
    )


# =========================================================
# MAIN AI AGENT
# =========================================================

def run_agent(
    user_id: str,
    user_message: str,
    additional_context: str = "",
    use_history: bool = True,
) -> str:

    user_text = (
        user_message or ""
    ).strip()

    additional_context = (
        additional_context or ""
    ).strip()

    if not user_text and not additional_context:

        return (
            "Send me a message or share a post "
            "and I'll take a look."
        )

    # -----------------------------------------------------
    # PREPARE CONTEXT
    # -----------------------------------------------------

    context = _compact(
        additional_context,
        MAX_CONTEXT_CHARS
    )

    messages = [
        SystemMessage(
            content=SYSTEM_PROMPT
        )
    ]

    # -----------------------------------------------------
    # LOAD HISTORY ONLY WHEN REQUESTED
    # -----------------------------------------------------

    if use_history:

        history_messages = _load_history(
            user_id
        )

        messages.extend(
            history_messages
        )

    # -----------------------------------------------------
    # BUILD CURRENT REQUEST
    # -----------------------------------------------------

    final_prompt = user_text

    if not final_prompt:

        final_prompt = (
            "The user shared an Instagram post."
        )

    if context:

        final_prompt += f"""

==================================================
CURRENT SOURCE EVIDENCE
==================================================

The following information belongs to the current
request.

Use it as the primary evidence.

Do not use unsupported assumptions.

{context}
"""

    messages.append(
        HumanMessage(
            content=final_prompt
        )
    )

    # -----------------------------------------------------
    # PRIMARY MODEL
    # -----------------------------------------------------

    response = None

    try:

        response = _invoke_model(
            messages
        )

    except (
        RateLimitError,
        APIStatusError,
        APIConnectionError
    ) as exc:

        if not _is_token_limit_error(exc):
            raise

        print(
            "[WARN] Primary model rate/token limit:",
            repr(exc)
        )

    # -----------------------------------------------------
    # FALLBACK MODEL
    # -----------------------------------------------------

    if response is None:

        print(
            "[AGENT] Trying fallback model."
        )

        try:

            answer = _fallback_answer(
                final_prompt
            )

        except Exception as exc:

            print(
                "[ERROR] Fallback model failed:",
                repr(exc)
            )

            answer = (
                "I couldn't prepare a reliable answer "
                "right now. Please try again."
            )

    else:

        answer = _content_to_text(
            getattr(response, "content", "")
        )

        metadata = (
            getattr(
                response,
                "response_metadata",
                {}
            ) or {}
        )

        print(
            "[DEBUG] Model:",
            metadata.get(
                "model_name",
                PRIMARY_MODEL
            )
        )

        print(
            "[DEBUG] Finish reason:",
            metadata.get("finish_reason")
        )

        print(
            "[DEBUG] Response length:",
            len(answer)
        )

    # -----------------------------------------------------
    # RETRY EMPTY OR TRUNCATED RESPONSE
    # -----------------------------------------------------

    if not answer:

        print(
            "[WARN] Empty response. Retrying with fallback."
        )

        try:

            answer = _fallback_answer(
                final_prompt
            )

        except Exception as exc:

            print(
                "[ERROR] Retry failed:",
                repr(exc)
            )

            answer = (
                "I couldn't prepare a reliable answer "
                "from the available information."
            )

    # -----------------------------------------------------
    # SAVE CONVERSATION
    # -----------------------------------------------------

    if user_text:

        add_message(
            user_id,
            "user",
            user_text
        )

    add_message(
        user_id,
        "assistant",
        answer
    )

    return answer