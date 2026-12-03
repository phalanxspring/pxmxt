import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

BASE_URL = os.getenv("LLM_BASE_URL")
API_KEY = os.getenv("LLM_API_KEY", "lm-studio")
MODEL = os.getenv("LLM_MODEL")

client = OpenAI(
    base_url=BASE_URL,
    api_key=API_KEY,
    timeout=120.0,
)


def ask_model(prompt: str) -> str:
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are an analytical assistant for an options "
                    "trading research platform. Be precise, distinguish "
                    "facts from assumptions, and never invent market data. "
                    "Python calculations are authoritative for numerical "
                    "results. Do not recommend executing trades."
                ),
            },
            {
                "role": "user",
                "content": prompt + " /no_think",
            },
        ],
        temperature=0.2,
        max_tokens=500,
    )

    return response.choices[0].message.content or ""


if __name__ == "__main__":
    question = (
        "Explain the structure of a bull put credit spread. "
        "Identify which put has the higher strike."
    )

    print("\nConnecting to inference server...\n")

    answer = ask_model(question)

    print("Qwen3 response:")
    print("-" * 60)
    print(answer)
    print("-" * 60)
