
import tempfile
from pathlib import Path

from fastapi import APIRouter, UploadFile, File, Form, HTTPException

from app.video_chat import chat_about_video

router = APIRouter()

MAX_VIDEO_SIZE = 50 * 1024 * 1024  # 50 MB

ALLOWED_VIDEO_TYPES = {
    "video/mp4",
    "video/webm",
    "video/quicktime",
}


@router.post("/analyze-video")
async def analyze_uploaded_video(
    video: UploadFile = File(...),
    user_id: str = Form("video_user"),
    message: str = Form("What is happening in this video?"),
):
    """
    Upload a video, analyze its content, and generate an AI reply.
    """

    if video.content_type not in ALLOWED_VIDEO_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Upload an MP4, WebM, or QuickTime video.",
        )

    suffix = Path(video.filename or "video.mp4").suffix.lower()

    if suffix not in {".mp4", ".webm", ".mov"}:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file extension.",
        )

    temporary_path = None

    try:
        total_size = 0

        with tempfile.NamedTemporaryFile(
            suffix=suffix,
            delete=False,
        ) as temporary_file:
            temporary_path = temporary_file.name

            while True:
                chunk = await video.read(1024 * 1024)

                if not chunk:
                    break

                total_size += len(chunk)

                if total_size > MAX_VIDEO_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="Video exceeds the 50 MB limit.",
                    )

                temporary_file.write(chunk)

        if total_size == 0:
            raise HTTPException(
                status_code=400,
                detail="The uploaded video is empty.",
            )

        # Analyze the video and generate a conversational reply.
        result = chat_about_video(
            user_id=user_id,
            video_path=temporary_path,
            user_message=message,
        )

        return {
            "status": "success",
            "filename": video.filename,
            "size_bytes": total_size,
            "video_analysis": result["video_analysis"],
            "ai_reply": result["reply"],
        }

    except HTTPException:
        raise

    except Exception as exc:
        print("Video analysis or chat failed:", str(exc))

        raise HTTPException(
            status_code=500,
            detail="Video processing failed. Check the server terminal.",
        )

    finally:
        await video.close()

        if temporary_path:
            Path(temporary_path).unlink(missing_ok=True)

