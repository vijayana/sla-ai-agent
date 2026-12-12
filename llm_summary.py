import requests

def get_llm_summary(prompt):
    try:
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "qwen2.5:7b",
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
        return data.get("response", "No response from AI")
    except Exception as e:
        return f"Error connecting to Ollama: {e}"