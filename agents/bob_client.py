from agents.granite_client import generate_ai_response

def call_ibm_bob(prompt_text):
    """
    Acts as the IBM BOB client, passing code review prompts to the 
    underlying Granite LLM infrastructure.
    """
    return generate_ai_response(prompt_text)