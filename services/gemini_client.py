import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()

# 專案根目錄有 vertex.json 就自動走 Vertex AI
_KEY = Path(__file__).resolve().parent.parent / "vertex.json"
if _KEY.exists():
    os.environ.setdefault("GOOGLE_APPLICATION_CREDENTIALS", str(_KEY))
    os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "true")
    os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")  # Gemini 3 系列只在 global

DEFAULT_MODEL = "gemini-3.5-flash"


def get_llm(model: str = DEFAULT_MODEL, temperature: float = 0) -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(model=model, temperature=temperature)
