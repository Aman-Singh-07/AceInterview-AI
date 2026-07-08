from agents.granite_client import generate_ai_response

def call_ibm_bob(system_prompt, user_prompt=None):
    """
    Acts as the IBM BOB client, passing code review prompts to the 
    underlying Granite LLM infrastructure.
    """
    return generate_ai_response(system_prompt, user_prompt)