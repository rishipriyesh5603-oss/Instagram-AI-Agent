from app.agent import run_agent
from app.video_analyzer import analyze_local_video


DEFAULT_REEL_MESSAGE = (
    "A user shared an Instagram Reel. "
    "Understand its main point, identify its humour or emotional context "
    "if present, and respond naturally in one or two sentences."
)


HUMOR_AND_MEME_RULES = """
HUMOR AND MEME UNDERSTANDING:

Your job is not just to describe what appears in the Reel.
Understand why someone would share it.

1. Identify the type of Reel:
   - Funny or a meme
   - Sarcastic
   - Relatable
   - A parody
   - An ironic comparison
   - A gaming joke
   - An unexpected visual punchline
   - Emotional or motivational
   - Informational or educational
   - Promotional or an advertisement

2. Understand the humour:
   - What is the setup?
   - What is the punchline?
   - What is being exaggerated?
   - What is the unexpected contrast?
   - Why might viewers find it funny?

3. Connect the caption, hashtags, audio and visual evidence.
   The caption can help explain the joke, but it is not
   automatically proof of what is visible.

4. Adapt your response to the Reel:
   - Funny Reel: respond with natural humour.
   - Relatable Reel: explain the relatable situation.
   - Sarcastic Reel: identify the sarcasm.
   - Gaming Reel: understand the gaming context and jokes.
   - Emotional Reel: respond appropriately.
   - Educational Reel: explain the information clearly.
   - Promotional Reel: explain what is being promoted.

5. Do not force humour into serious content.
6. Do not invent jokes or punchlines.
7. Do not mistake an ordinary visual for a joke without evidence.
8. Avoid formal phrases such as:
   "The video depicts..."
   "The Reel playfully compares..."
   "In conclusion..."

9. Sound like a person discussing a Reel with a friend,
   not a video-analysis report.

10. Keep the initial response concise, usually 1–3 sentences.
11. Use emojis naturally when appropriate.
12. Do not sacrifice factual accuracy to make a response funny.
"""


def chat_about_video(
    user_id: str,
    video_path: str,
    user_message: str = "",
    caption: str = ""
) -> dict:

    print("[REEL] Starting multimodal analysis.")

    # -----------------------------------------------------
    # STEP 1: ANALYZE VIDEO
    # -----------------------------------------------------

    media_analysis = analyze_local_video(
        video_path
    )

    question = (
        user_message or ""
    ).strip()

    if not question:
        question = DEFAULT_REEL_MESSAGE

    # -----------------------------------------------------
    # STEP 2: BUILD THE COMPLETE AGENT INSTRUCTIONS
    # -----------------------------------------------------

    request = f"""
You are an intelligent Instagram Reel analysis assistant.

Your task is to understand the Reel and respond naturally
to the user based on the available evidence.

=====================================================
USER QUESTION
=====================================================

{question}


=====================================================
HUMOR AND MEME UNDERSTANDING
=====================================================

{HUMOR_AND_MEME_RULES}


=====================================================
EVIDENCE SELECTION
=====================================================

For spoken dialogue:
Use the AUDIO TRANSCRIPT.

For visible text:
Use the VISUAL ANALYSIS and OCR results.

For Telugu or other regional-language text
written in English letters:

- Recognize that the text may be transliteration,
  not ordinary English.
- Preserve the exact Romanized wording.
- Translate the complete sentence.
- Preserve negation.
- Preserve tense and time references.
- Do not reverse the meaning.
- Keep the source wording and translation separate.
- If the wording is uncertain, say so rather than guessing.

For company names:
Use exact readable visual text or clearly transcribed speech.

For numbers:
Check both audio and visual evidence.

For objects:
Identify only what is sufficiently clear.

For actions:
Use chronological visual evidence.

For recipe questions:
Only list steps supported by the frames.
Do not invent missing ingredients or preparation steps.

For product questions:
Distinguish the product identified by the caption
from objects actually visible in the video.


=====================================================
IMPORTANT ACCURACY RULES
=====================================================

1. Do not invent facts.
2. Do not invent dialogue.
3. Do not guess unreadable text.
4. Do not confuse audio with visual text.
5. Do not assume sampled frames show every moment.
6. Do not treat an uncertain object identification as fact.
7. Do not use previous incorrect AI answers as evidence.
8. If the answer is unavailable, say what is unclear.
9. Answer the actual question directly.
10. Distinguish verified observations from interpretations.
11. Do not present an inferred joke as an established fact.


=====================================================
TELUGU TRANSLATION EXAMPLE
=====================================================

Source:
"Ninnati gurinchi regret undodhu,
repati gurinchi bhayam undodhu."

Correct natural meaning:
"Don't regret the past, and don't fear the future."

Incorrect meaning:
"There is no regret about being born,
but there is fear of death."

Do not change the meaning of the original sentence.


=====================================================
RESPONSE STYLE
=====================================================

- Use simple English.
- Be direct and conversational.
- Be concise by default.
- Use bullet points when listing several items.
- Give detail when the question requires it.
- Match the tone of the Reel.
- If it is funny, make the response naturally funny.
- If it is serious, do not force jokes.
- Avoid sounding like a formal video-analysis report.

"""

    # -----------------------------------------------------
    # STEP 3: ADD INSTAGRAM CAPTION
    # -----------------------------------------------------

    if caption and caption.strip():

        request += f"""

=====================================================
INSTAGRAM CAPTION
=====================================================

{caption.strip()[:1500]}

CAPTION USAGE:

The caption can help identify the topic, joke, product,
meme context or intended message.

However:

- Do not claim something is visually visible just
  because it appears in the caption.
- Do not treat promotional claims as independently verified.
- Do not blindly repeat hashtags as facts.
- If the caption conflicts with the visual analysis,
  distinguish the two sources.
- Use the caption to understand the creator's intended
  context when supported by the video.
"""

    # -----------------------------------------------------
    # STEP 4: GENERATE ANSWER
    # -----------------------------------------------------

    print(
        "[REEL] Generating answer using current Reel evidence."
    )

    reply = run_agent(
        user_id=user_id,
        user_message=request,
        additional_context=media_analysis,
        use_history=False
    )

    # -----------------------------------------------------
    # STEP 5: RETURN RESULT
    # -----------------------------------------------------

    return {
        "success": True,
        "video_analysis": media_analysis,
        "reply": reply
    }