from agents.clients.granite_client import generate_ai_response

def call_ibm_bob(system_prompt, user_prompt=None):
    """
    Acts as the IBM BOB client, passing code review prompts to the 
    underlying Granite LLM infrastructure.
    
    NOTE: "IBM BOB" is a prompt-engineered persona layered over the standard 
    ibm/granite-8b-code-instruct model. It is NOT a distinct service or model, 
    and does not require a separate API key or connection pool.
    """
    return generate_ai_response(system_prompt, user_prompt)