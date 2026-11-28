# 🤖 Instagram AI Agent

An AI-powered Instagram assistant that understands messages and analyzes Instagram Reels using **Multimodal AI, Computer Vision, and Speech Recognition**.

## 🚀 Features

- **Instagram Automation:** Automatically processes Instagram messages and generates AI-powered replies.
- **Reel Analysis:** Understands video content through visual frame analysis.
- **Audio Transcription:** Extracts and transcribes Reel audio using Whisper.
- **Multimodal Understanding:** Combines visual and audio information to understand Reel content.
- **Context-Aware Conversations:** Answers follow-up questions about previously analyzed Reels.
- **Humour Detection:** Understands memes, sarcasm, punchlines, and relatable situations.
- **AI Provider Fallback:** Integrates Gemini and Groq with retry and rate-limit handling.
- **Conversation Memory:** Maintains contextual information using SQLite.

## 🛠️ Tech Stack

- **Language:** Python
- **Backend:** FastAPI
- **AI Models:** Google Gemini, Groq
- **Speech Recognition:** Whisper
- **Video Processing:** OpenCV, FFmpeg
- **Database:** SQLite
- **Integration:** Instagram Graph API, Meta Webhooks

## 🏗️ Architecture

```text
      Instagram Messages / Reels
                 |
                 v
           FastAPI Webhook
                 |
                 v
          Message Processing
                 |
          +------+------+
          |             |
          v             v
      Text Message   Instagram Reel
          |             |
          v             v
       AI Agent     Video Analysis
                        |
                 +------+------+
                 |             |
                 v             v
              Vision AI      Whisper
                 |             |
                 +------+------+
                        |
                        v
                Multimodal Context
                        |
                        v
                  AI Response
                        |
                        v
                   Instagram
```

## 🔮 Future Enhancements

- Advanced video scene detection and OCR.
- Improved multilingual audio understanding.
- RAG-based conversational memory.
- Asynchronous video processing.
- AI response evaluation and monitoring.

## 👨‍💻 Author

**Rishi Priyesh**  
Computer Science & Engineering | Generative AI & AI Engineering

---

<p align="center">
  <b>Making Instagram interactions smarter with Multimodal AI. 🚀</b>
</p>