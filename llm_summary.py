import requests
from config import OLLAMA_MODEL, OLLAMA_URL
from llm_log import LLMCall

def get_llm_summary(prompt):
    try:
        with LLMCall("breach_summary", OLLAMA_MODEL, prompt) as call:
            response = requests.post(
                f"{OLLAMA_URL}/api/generate",
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0.2,
                        "num_predict": 500
                    }
                },
                timeout=120
            )
            data = response.json()
            call.done(data)
        return data.get("response", "No response from AI")
    except Exception as e:
        return f"Error connecting to Ollama: {e}"