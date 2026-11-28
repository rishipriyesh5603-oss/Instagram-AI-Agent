import os
import cv2
import re
import base64
import shutil
import tempfile
import subprocess
import time

from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


# =========================================================
# CONFIGURATION
# =========================================================

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

GEMINI_VISION_MODEL = os.getenv(
    "GEMINI_VISION_MODEL",
    "gemini-2.5-flash"
)

GROQ_VISION_MODEL = os.getenv(
    "GROQ_VISION_MODEL",
    "qwen/qwen3.8-27b"
)

TRANSCRIPTION_MODEL = os.getenv(
    "GROQ_TRANSCRIPTION_MODEL",
    "whisper-large-v3-turbo"
)

MAX_VIDEO_SECONDS = 600

# Frame and image optimization
MAX_FRAMES = 4
FRAMES_PER_BATCH = 1
MAX_IMAGE_DIMENSION = 640
JPEG_QUALITY = 75

# Audio settings
MAX_AUDIO_SIZE_MB = 25

# Model output limits
GEMINI_MAX_OUTPUT_TOKENS = 1000
GROQ_MAX_OUTPUT_TOKENS = 1000

# Gemini cooldown
GEMINI_RATE_LIMIT_COOLDOWN = 60

# Groq retry settings
GROQ_MAX_RETRIES = 3
GROQ_RETRY_BASE_DELAY = 5
GROQ_MAX_RETRY_DELAY = 60

# Avoid excessively long waits inside webhook requests
GROQ_MAX_TOTAL_WAIT = 120


# =========================================================
# GEMINI PROVIDER STATE
# =========================================================

GEMINI_DAILY_QUOTA_EXHAUSTED = False

GEMINI_COOLDOWN_UNTIL = 0


# =========================================================
# GEMINI CLIENT
# =========================================================

def get_gemini_client():

    if not GEMINI_API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY is missing."
        )

    from google import genai

    return genai.Client(
        api_key=GEMINI_API_KEY
    )


# =========================================================
# ERROR CLASSIFICATION
# =========================================================

def classify_gemini_error(exc):

    error_text = str(exc).lower()

    daily_quota_indicators = [
        "per day",
        "per_day",
        "daily quota",
        "daily limit",
        "requests per day",
        "requests_per_day",
        "quota exhausted",
        "quota exceeded",
        "limit: 0",
        "free_tier_requests"
    ]

    rate_limit_indicators = [
        "429",
        "resource_exhausted",
        "rate limit",
        "rate_limit",
        "too many requests",
        "tokens per minute",
        "requests per minute",
        "quota"
    ]

    server_error_indicators = [
        "500",
        "502",
        "503",
        "504",
        "internal server error",
        "service unavailable",
        "deadline exceeded",
        "timeout",
        "timed out",
        "connection error"
    ]

    if any(
        indicator in error_text
        for indicator in daily_quota_indicators
    ):
        return "daily_quota"

    if any(
        indicator in error_text
        for indicator in rate_limit_indicators
    ):
        return "rate_limit"

    if any(
        indicator in error_text
        for indicator in server_error_indicators
    ):
        return "temporary"

    return "other"


# =========================================================
# GROQ ERROR HELPERS
# =========================================================

def is_groq_rate_limit_error(exc):

    error_text = str(exc).lower()

    indicators = [
        "429",
        "rate_limit_exceeded",
        "rate limit reached",
        "too many requests",
        "tokens per minute",
        "tokens per day",
        "resource_exhausted"
    ]

    return any(
        indicator in error_text
        for indicator in indicators
    )


def get_groq_retry_delay(exc, attempt):

    error_text = str(exc)

    # Example:
    # Please try again in 29.34s.

    patterns = [
        r"try again in\s+([\d.]+)\s*s",
        r"retry after\s+([\d.]+)",
        r"retry-after[:\s]+([\d.]+)"
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            error_text,
            re.IGNORECASE
        )

        if match:

            try:

                delay = float(
                    match.group(1)
                )

                return min(
                    max(delay + 1, 1),
                    GROQ_MAX_RETRY_DELAY
                )

            except ValueError:
                pass

    # Fallback exponential backoff
    return min(
        GROQ_RETRY_BASE_DELAY * (2 ** (attempt - 1)),
        GROQ_MAX_RETRY_DELAY
    )


def call_groq_with_retry(api_function):

    start_time = time.monotonic()

    for attempt in range(
        1,
        GROQ_MAX_RETRIES + 2
    ):

        try:

            return api_function()

        except Exception as exc:

            if not is_groq_rate_limit_error(exc):
                raise

            if attempt > GROQ_MAX_RETRIES:
                raise

            delay = get_groq_retry_delay(
                exc,
                attempt
            )

            elapsed = (
                time.monotonic() - start_time
            )

            if (
                elapsed + delay
                > GROQ_MAX_TOTAL_WAIT
            ):

                raise RuntimeError(
                    "Groq rate limit encountered. "
                    "Maximum retry waiting time exceeded."
                ) from exc

            print(
                f"[GROQ] Rate limit detected. "
                f"Retry {attempt}/{GROQ_MAX_RETRIES} "
                f"after {delay:.2f} seconds."
            )

            time.sleep(delay)

    raise RuntimeError(
        "Groq request failed after all retry attempts."
    )


# =========================================================
# FRAME EXTRACTION
# =========================================================

def extract_video_frames(video_path):

    video_file = Path(video_path)

    if not video_file.is_file():
        raise FileNotFoundError(
            f"Video not found: {video_path}"
        )

    capture = cv2.VideoCapture(
        str(video_file)
    )

    if not capture.isOpened():
        raise ValueError(
            "Could not open the video."
        )

    frame_dir = Path(
        tempfile.mkdtemp(
            prefix="instagram_frames_"
        )
    )

    try:

        fps = capture.get(
            cv2.CAP_PROP_FPS
        )

        frame_count = int(
            capture.get(
                cv2.CAP_PROP_FRAME_COUNT
            )
        )

        if fps <= 0 or frame_count <= 0:
            raise ValueError(
                "Unable to read video metadata."
            )

        duration = frame_count / fps

        if duration > MAX_VIDEO_SECONDS:
            raise ValueError(
                f"Video exceeds {MAX_VIDEO_SECONDS} seconds."
            )

        number_of_frames = min(
            MAX_FRAMES,
            frame_count
        )

        if number_of_frames == 1:

            timestamps = [0.0]

        else:

            safe_duration = max(
                0,
                duration - 0.05
            )

            timestamps = [
                safe_duration * index / (number_of_frames - 1)
                for index in range(number_of_frames)
            ]

        frame_paths = []

        for index, timestamp in enumerate(
            timestamps,
            start=1
        ):

            capture.set(
                cv2.CAP_PROP_POS_MSEC,
                timestamp * 1000
            )

            success, frame = capture.read()

            if not success:

                print(
                    f"[VIDEO] Could not read frame at "
                    f"{timestamp:.2f}s."
                )

                continue

            height, width = frame.shape[:2]

            scale = min(
                1.0,
                MAX_IMAGE_DIMENSION / max(height, width)
            )

            if scale < 1:

                frame = cv2.resize(
                    frame,
                    (
                        max(1, int(width * scale)),
                        max(1, int(height * scale))
                    ),
                    interpolation=cv2.INTER_AREA
                )

            output_path = frame_dir / (
                f"frame_{index}_{timestamp:.2f}.jpg"
            )

            saved = cv2.imwrite(
                str(output_path),
                frame,
                [
                    int(cv2.IMWRITE_JPEG_QUALITY),
                    JPEG_QUALITY
                ]
            )

            if not saved:
                continue

            frame_paths.append({
                "path": output_path,
                "timestamp": timestamp,
                "frame_number": index
            })

        if not frame_paths:
            raise RuntimeError(
                "No video frames could be extracted."
            )

        print(
            f"[VIDEO] Extracted {len(frame_paths)} frames."
        )

        print(
            f"[VIDEO] Duration: {duration:.2f} seconds."
        )

        return frame_paths

    except Exception:

        shutil.rmtree(
            frame_dir,
            ignore_errors=True
        )

        raise

    finally:

        capture.release()


# =========================================================
# VISUAL ANALYSIS PROMPT
# =========================================================

def build_visual_prompt(batch):

    frame_details = "\n".join(
        [
            (
                f"Image {index + 1}: "
                f"{item['timestamp']:.2f} seconds"
            )
            for index, item in enumerate(batch)
        ]
    )

    return f"""
You are a precise multimodal video understanding system.

Analyze the supplied Instagram Reel frame.

FRAME TIMESTAMP:
{frame_details}

TASKS:

1. Describe the visible scene and actions.
2. Identify clearly visible people and objects.
3. Extract readable on-screen text exactly.
4. Extract names, brands, numbers, prices and dates.
5. Describe relevant visual details.
6. Identify uncertainty explicitly.

TEXT RULES:

- Preserve exact spelling.
- Do not silently correct text.
- Do not invent unreadable words.
- Distinguish visible text from interpretation.
- Recognize Romanized Telugu, Hindi and other Indian languages.
- Preserve negation, tense and time references.
- Translate complete sentences when confident.

Example:

"Ninnati gurinchi regret undodhu,
repati gurinchi bhayam undodhu."

Means:

"Don't regret the past, and don't fear the future."

OUTPUT FORMAT:

FRAME OBSERVATIONS:
Describe the supplied frame.

EXACT VISIBLE TEXT:
List readable text exactly.

TRANSLATION:
Provide translation when confident.

PEOPLE AND OBJECTS:
Mention sufficiently identifiable subjects.

IMPORTANT INFORMATION:
List readable names, numbers, prices, dates and brands.

UNCERTAINTY:
Explain what cannot be determined.

ACCURACY RULES:

- Never invent facts or dialogue.
- Never guess identity from facial appearance.
- Do not claim an object is visible unless supported.
- Do not treat uncertain translation as exact.
- Do not assume this frame represents the entire Reel.
- Be concise but preserve important information.
"""


# =========================================================
# GEMINI VISION
# =========================================================

def analyze_with_gemini(batch, prompt):

    if not GEMINI_API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY is missing."
        )

    from google.genai import types

    client = get_gemini_client()

    contents = [prompt]

    for item in batch:

        image_bytes = item["path"].read_bytes()

        contents.append(
            types.Part.from_bytes(
                data=image_bytes,
                mime_type="image/jpeg"
            )
        )

    response = client.models.generate_content(
        model=GEMINI_VISION_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            temperature=0.1,
            max_output_tokens=GEMINI_MAX_OUTPUT_TOKENS
        )
    )

    answer = (
        response.text or ""
    ).strip()

    if not answer:
        raise RuntimeError(
            "Gemini returned an empty visual analysis."
        )

    return answer


# =========================================================
# GROQ VISION
# =========================================================

def analyze_with_groq(batch, prompt):

    if not GROQ_API_KEY:
        raise RuntimeError(
            "GROQ_API_KEY is missing."
        )

    from groq import Groq

    client = Groq(
        api_key=GROQ_API_KEY,
        max_retries=0,
        timeout=90
    )

    content = [
        {
            "type": "text",
            "text": prompt
        }
    ]

    for item in batch:

        image_bytes = item["path"].read_bytes()

        encoded_image = base64.b64encode(
            image_bytes
        ).decode("utf-8")

        content.append({
            "type": "image_url",
            "image_url": {
                "url": (
                    "data:image/jpeg;base64,"
                    + encoded_image
                )
            }
        })

    def make_request():

        return client.chat.completions.create(
            model=GROQ_VISION_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": content
                }
            ],
            temperature=0.1,
            max_completion_tokens=GROQ_MAX_OUTPUT_TOKENS
        )

    response = call_groq_with_retry(
        make_request
    )

    answer = (
        response.choices[0].message.content or ""
    ).strip()

    if not answer:
        raise RuntimeError(
            "Groq returned an empty visual analysis."
        )

    return answer


# =========================================================
# GEMINI PRIMARY + GROQ FALLBACK
# =========================================================

def analyze_frame_batch(batch, batch_number):

    global GEMINI_DAILY_QUOTA_EXHAUSTED
    global GEMINI_COOLDOWN_UNTIL

    prompt = build_visual_prompt(batch)

    print(
        f"[VIDEO] Analyzing batch {batch_number} "
        f"with {len(batch)} image(s)."
    )

    gemini_error = None

    gemini_available = (
        bool(GEMINI_API_KEY)
        and not GEMINI_DAILY_QUOTA_EXHAUSTED
        and time.monotonic() >= GEMINI_COOLDOWN_UNTIL
    )

    # -----------------------------------------------------
    # PRIMARY: GEMINI
    # -----------------------------------------------------

    if gemini_available:

        try:

            print(
                "[VIDEO] Trying Gemini Vision first."
            )

            result = analyze_with_gemini(
                batch,
                prompt
            )

            print(
                f"[VIDEO] Batch {batch_number} "
                "completed using Gemini."
            )

            return result, "Gemini"

        except Exception as exc:

            gemini_error = exc

            error_type = classify_gemini_error(
                exc
            )

            print(
                "[VIDEO] Gemini Vision failed:",
                repr(exc)
            )

            if error_type == "daily_quota":

                GEMINI_DAILY_QUOTA_EXHAUSTED = True

                print(
                    "[VIDEO] Gemini daily quota exhausted. "
                    "Skipping Gemini for this process."
                )

            elif error_type in (
                "rate_limit",
                "temporary"
            ):

                GEMINI_COOLDOWN_UNTIL = (
                    time.monotonic()
                    + GEMINI_RATE_LIMIT_COOLDOWN
                )

                print(
                    "[VIDEO] Gemini cooldown activated."
                )

    elif GEMINI_DAILY_QUOTA_EXHAUSTED:

        print(
            "[VIDEO] Gemini daily quota exhausted. "
            "Skipping to Groq."
        )

    elif time.monotonic() < GEMINI_COOLDOWN_UNTIL:

        print(
            "[VIDEO] Gemini is cooling down. "
            "Skipping to Groq."
        )

    elif not GEMINI_API_KEY:

        print(
            "[VIDEO] Gemini API key missing. "
            "Skipping to Groq."
        )

    # -----------------------------------------------------
    # FALLBACK: GROQ
    # -----------------------------------------------------

    if not GROQ_API_KEY:

        raise RuntimeError(
            "Gemini failed and GROQ_API_KEY is missing. "
            f"Gemini error: {gemini_error}"
        )

    try:

        print(
            "[VIDEO] Switching to Groq Vision."
        )

        result = analyze_with_groq(
            batch,
            prompt
        )

        print(
            f"[VIDEO] Batch {batch_number} "
            "completed using Groq."
        )

        return result, "Groq"

    except Exception as groq_error:

        print(
            "[VIDEO] Groq Vision failed:",
            repr(groq_error)
        )

        raise RuntimeError(
            "Both vision providers failed.\n"
            f"Gemini error: {gemini_error}\n"
            f"Groq error: {groq_error}"
        ) from groq_error


# =========================================================
# ANALYZE ALL VIDEO FRAMES
# =========================================================

def analyze_video_frames(frame_items):

    if not frame_items:
        raise ValueError(
            "No frames available."
        )

    batches = [
        frame_items[index:index + FRAMES_PER_BATCH]
        for index in range(
            0,
            len(frame_items),
            FRAMES_PER_BATCH
        )
    ]

    analyses = []

    failed_batches = []

    providers_used = set()

    for batch_number, batch in enumerate(
        batches,
        start=1
    ):

        print(
            f"[VIDEO] Analyzing batch "
            f"{batch_number}/{len(batches)}."
        )

        try:

            analysis, provider = analyze_frame_batch(
                batch,
                batch_number
            )

            providers_used.add(
                provider
            )

            timestamp = batch[0]["timestamp"]

            analyses.append(
                f"""
========================================
VIDEO SECTION {batch_number}
TIMESTAMP: {timestamp:.2f}s
PROVIDER: {provider}
========================================

{analysis}
"""
            )

        except Exception as exc:

            timestamp = batch[0]["timestamp"]

            print(
                f"[VIDEO] Batch {batch_number} failed:",
                repr(exc)
            )

            failed_batches.append({
                "batch": batch_number,
                "timestamp": timestamp,
                "error": str(exc)
            })

            analyses.append(
                f"""
========================================
VIDEO SECTION {batch_number}
TIMESTAMP: {timestamp:.2f}s
STATUS: ANALYSIS FAILED
========================================

This frame could not be analyzed.
Do not infer its visual content.
"""
            )

    if not analyses:
        raise RuntimeError(
            "No visual analysis results were produced."
        )

    if failed_batches:

        failure_summary = "\n".join(
            [
                (
                    f"- Frame at {item['timestamp']:.2f}s "
                    f"(batch {item['batch']}) failed: "
                    f"{item['error']}"
                )
                for item in failed_batches
            ]
        )

    else:

        failure_summary = "None"

    provider_summary = (
        ", ".join(sorted(providers_used))
        if providers_used
        else "None"
    )

    result = f"""
VISUAL ANALYSIS SUMMARY

Providers used: {provider_summary}

Successful frames: {
    len(batches) - len(failed_batches)
}

Failed frames: {len(failed_batches)}

Failed frame details:
{failure_summary}

{"".join(analyses)}
"""

    if len(failed_batches) == len(batches):

        raise RuntimeError(
            "All visual frame analyses failed.\n"
            + failure_summary
        )

    return result


# =========================================================
# FFMPEG EXECUTABLE
# =========================================================

def get_ffmpeg_executable():

    ffmpeg_exe = shutil.which("ffmpeg")

    if ffmpeg_exe:
        return ffmpeg_exe

    try:

        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()

    except Exception:

        return None


# =========================================================
# AUDIO TRANSCRIPTION - GROQ WHISPER
# =========================================================

def transcribe_video_audio(video_path):

    if not GROQ_API_KEY:

        return (
            "TRANSCRIPTION UNAVAILABLE: "
            "GROQ_API_KEY is missing."
        )

    ffmpeg_exe = get_ffmpeg_executable()

    if not ffmpeg_exe:

        return (
            "TRANSCRIPTION UNAVAILABLE: "
            "FFmpeg is not installed."
        )

    try:

        with tempfile.TemporaryDirectory(
            prefix="instagram_audio_"
        ) as temp_dir:

            audio_path = (
                Path(temp_dir) / "audio.mp3"
            )

            # ---------------------------------------------
            # CHECK AUDIO STREAM
            # ---------------------------------------------

            probe_command = [
                ffmpeg_exe,
                "-i",
                str(video_path),
                "-hide_banner"
            ]

            probe = subprocess.run(
                probe_command,
                capture_output=True,
                text=True,
                timeout=30
            )

            probe_output = (
                probe.stderr or ""
            ).lower()

            if "audio:" not in probe_output:

                print(
                    "[AUDIO] No audio stream found."
                )

                return (
                    "TRANSCRIPTION UNAVAILABLE: "
                    "This Reel has no audio stream."
                )

            # ---------------------------------------------
            # EXTRACT AUDIO
            # ---------------------------------------------

            command = [
                ffmpeg_exe,
                "-y",
                "-i",
                str(video_path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-b:a",
                "64k",
                str(audio_path)
            ]

            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=180
            )

            if (
                result.returncode != 0
                or not audio_path.exists()
                or audio_path.stat().st_size == 0
            ):

                print(
                    "[AUDIO] Extraction failed:",
                    (result.stderr or "")[-1000:]
                )

                return (
                    "TRANSCRIPTION UNAVAILABLE: "
                    "Audio extraction failed."
                )

            size_mb = (
                audio_path.stat().st_size
                / (1024 * 1024)
            )

            print(
                f"[AUDIO] Extracted audio: {size_mb:.2f} MB."
            )

            if size_mb > MAX_AUDIO_SIZE_MB:

                return (
                    "TRANSCRIPTION UNAVAILABLE: "
                    "Audio exceeds the configured size limit."
                )

            # ---------------------------------------------
            # GROQ WHISPER
            # ---------------------------------------------

            from groq import Groq

            client = Groq(
                api_key=GROQ_API_KEY,
                max_retries=0,
                timeout=120
            )

            def make_transcription_request():

                with audio_path.open("rb") as file:

                    return (
                        client.audio.transcriptions.create(
                            file=(
                                audio_path.name,
                                file.read()
                            ),
                            model=TRANSCRIPTION_MODEL,
                            response_format="text"
                        )
                    )

            transcription = call_groq_with_retry(
                make_transcription_request
            )

            if isinstance(transcription, str):

                transcript = transcription

            else:

                transcript = getattr(
                    transcription,
                    "text",
                    ""
                )

            transcript = (
                transcript or ""
            ).strip()

            if not transcript:

                print(
                    "[AUDIO] Empty transcription returned."
                )

                return (
                    "TRANSCRIPTION UNAVAILABLE: "
                    "No speech was detected."
                )

            print(
                f"[AUDIO] Transcription completed: "
                f"{len(transcript)} characters."
            )

            # Avoid logging the actual transcript
            print(
                "[AUDIO] Transcript successfully generated."
            )

            return transcript

    except Exception as exc:

        print(
            "[AUDIO] Transcription failed:",
            repr(exc)
        )

        return (
            "TRANSCRIPTION UNAVAILABLE: "
            + str(exc)
        )


# =========================================================
# COMPLETE MULTIMODAL ANALYSIS
# =========================================================

def analyze_local_video(video_path):

    frame_items = extract_video_frames(
        video_path
    )

    frame_dir = (
        frame_items[0]["path"].parent
    )

    try:

        print(
            "[VIDEO] Starting visual analysis."
        )

        visual_analysis = analyze_video_frames(
            frame_items
        )

        print(
            "[VIDEO] Starting audio transcription."
        )

        audio_transcript = transcribe_video_audio(
            video_path
        )

        complete_analysis = f"""
====================================================
INSTAGRAM REEL MULTIMODAL ANALYSIS
====================================================

VIDEO INFORMATION

Frames extracted: {len(frame_items)}

Primary vision provider: Gemini
Fallback vision provider: Groq

Maximum image dimension: {MAX_IMAGE_DIMENSION}px

Frames per request: {FRAMES_PER_BATCH}

Important limitation:
Only sampled frames were visually analyzed.
Events between sampled frames may not be visible.


====================================================
1. AUDIO TRANSCRIPT
====================================================

{audio_transcript}


====================================================
2. VISUAL ANALYSIS
====================================================

{visual_analysis}


====================================================
3. EVIDENCE RULES
====================================================

AUDIO:
Use the transcript only for spoken words.

VISUAL:
Use frame analysis for visible objects,
actions, scenes and on-screen text.

OCR:
Preserve exact readable spelling.
Do not invent unreadable words.

CAPTION:
The Instagram caption is separate context.
It is not proof of what is visually present.

UNCERTAINTY:
Do not convert uncertain observations into facts.

CHRONOLOGY:
Do not invent events between sampled frames.

PARTIAL ANALYSIS:
If a frame failed, do not assume its contents.
Use only successfully analyzed visual evidence.
"""

        print(
            "[VIDEO] Multimodal analysis completed."
        )

        return complete_analysis

    finally:

        for item in frame_items:

            item["path"].unlink(
                missing_ok=True
            )

        shutil.rmtree(
            frame_dir,
            ignore_errors=True
        )