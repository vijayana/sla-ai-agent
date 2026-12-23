import requests
from config import OLLAMA_MODEL, OLLAMA_URL
from llm_log import LLMCall
from prompts import DATA_RULE, clean_for_prompt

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

def breach_summary_prompt(breached_df):
    """Prompt for the Breach Explainer's AI summary."""
    top_teams = breached_df["assigned_team"].value_counts().head(3).to_dict() if "assigned_team" in breached_df.columns else {}
    top_prio = breached_df["priority"].value_counts().head(3).to_dict() if "priority" in breached_df.columns else {}
    top_teams = {clean_for_prompt(k): v for k, v in top_teams.items()}
    top_prio = {clean_for_prompt(k): v for k, v in top_prio.items()}
    return (f"Summarize in 3 short bullet points for an SLA manager. {DATA_RULE}\n"
            f"<data>\nTotal breached: {len(breached_df)}. Top teams by breaches: {top_teams}. "
            f"Top priorities by breaches: {top_prio}.\n</data>\nKeep it factual, no guessing.")
