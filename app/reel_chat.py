import shutil

from app.reel_retriever import download_reel

from app.video_chat import chat_about_video

from app.memory import (
    save_reel_context,
    save_active_media_context
)


# =========================================================
# CHAT ABOUT REEL
# =========================================================

def chat_about_reel(
    user_id: str,
    reel_url: str,
    user_message: str = "",
    reel_title: str = ""
):

    temp_dir = None

    try:

        # -------------------------------------------------
        # DOWNLOAD REEL
        # -------------------------------------------------

        print("[REEL] Downloading Reel.")

        video_path = download_reel(
            reel_url
        )

        temp_dir = video_path.parent

        print(
            "[REEL] Download completed:",
            video_path
        )

        # -------------------------------------------------
        # ANALYZE REEL
        # -------------------------------------------------

        result = chat_about_video(
            user_id=user_id,
            video_path=str(video_path),
            user_message=user_message,
            caption=reel_title
        )

        video_analysis = result[
            "video_analysis"
        ]

        reply = result[
            "reply"
        ]

        # -------------------------------------------------
        # SAVE HISTORICAL REEL
        # -------------------------------------------------

        save_reel_context(
            user_id=user_id,
            reel_url=reel_url,
            reel_title=reel_title,
            video_analysis=video_analysis
        )

        print(
            "[REEL] Complete multimodal context saved."
        )

        # -------------------------------------------------
        # SET ACTIVE MEDIA CONTEXT
        # -------------------------------------------------

        save_active_media_context(
            user_id=user_id,
            media_type="reel",
            media_url=reel_url,
            media_title=reel_title,
            analysis=video_analysis,
            web_research=""
        )

        print(
            "[MEDIA] Active context set to the newly shared Reel."
        )

        # -------------------------------------------------
        # RETURN RESULT
        # -------------------------------------------------

        return {
            "success": True,
            "reel_url": reel_url,
            "reel_title": reel_title,
            "video_analysis": video_analysis,
            "reply": reply
        }

    except Exception as exc:

        print(
            "[REEL] Analysis failed:",
            repr(exc)
        )

        return {
            "success": False,
            "reel_url": reel_url,
            "reply": (
                "I couldn't analyze that Reel properly. "
                "Please try sharing it again."
            )
        }

    finally:

        # -------------------------------------------------
        # CLEAN TEMPORARY FILES
        # -------------------------------------------------

        if temp_dir and temp_dir.exists():

            shutil.rmtree(
                temp_dir,
                ignore_errors=True
            )