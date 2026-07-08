import os
import threading
import logging
from ibm_watsonx_ai.foundation_models import ModelInference
from ibm_watsonx_ai.metanames import GenTextParamsMetaNames as GenParams
from ibm_watsonx_ai.credentials import Credentials
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

_model_instance = None
_model_lock = threading.Lock()

class TransientIBMError(Exception):
    pass

class PermanentIBMError(Exception):
    pass

def get_watsonx_model():
    """
    Initializes and authenticates the IBM watsonx.ai Model object.
    Pulls credentials securely from environment variables.
    Reuses the client instance across requests (Singleton pattern).
    """
    global _model_instance
    with _model_lock:
        if _model_instance is not None:
            return _model_instance

    api_key = os.getenv("WATSONX_API_KEY")
    project_id = os.getenv("WATSONX_PROJECT_ID")
    url = os.getenv("WATSONX_URL", "https://us-south.ml.cloud.ibm.com")
    
    from config import Config
    model_id = Config.GRANITE_MODEL_ID

    if not api_key or not project_id:
        raise ValueError("IBM Watsonx credentials (API KEY or PROJECT ID) are missing.")

    # Clean IAM Authentication
    credentials = Credentials(
        url=url,
        api_key=api_key
    )

    generate_params = {
        "max_tokens": 2000,
        "temperature": 0.0,
        "stop": ["}\n\n", "```\n"]
    }

    _model_instance = ModelInference(
        model_id=model_id,
        params=generate_params,
        credentials=credentials,
        project_id=project_id
    )
    return _model_instance

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type(TransientIBMError)
)
def _call_granite_with_retry(model, system_prompt, user_prompt):
    try:
        # Use chat() API instead of the deprecated generate_text() API
        messages = [{"role": "system", "content": system_prompt}]
        if user_prompt:
            messages.append({"role": "user", "content": user_prompt})
            
        logging.debug("=== DEBUG LOG ===")
        logging.debug(f"Model ID: {model.model_id}")
        logging.debug("API Method: chat")
        logging.debug(f"Messages: {messages}")
            
        response = model.chat(messages=messages)
        
        if 'choices' in response and len(response['choices']) > 0:
            extracted_text = response['choices'][0]['message']['content'].strip()
        else:
            raise PermanentIBMError("Unexpected response format from IBM Watsonx")
        
        logging.debug(f"Raw Response (first 300 chars): {extracted_text[:300]!r}")
        logging.debug("=================\n")
        
        return extracted_text
            
    except Exception as e:
        error_msg = str(e)
        if "401" in error_msg or "403" in error_msg:
            raise PermanentIBMError("IBM Watsonx Auth Error: Check your API Key.")
        elif "429" in error_msg or " 500" in error_msg or " 502" in error_msg or " 503" in error_msg or " 504" in error_msg or "timeout" in error_msg.lower():
            raise TransientIBMError(f"Transient IBM API error.")
        else:
            logging.error(f"Permanent IBM Error: {error_msg}")
            raise PermanentIBMError("AI Generation Error: Unable to process request.")

def generate_ai_response(system_prompt, user_prompt=None):
    """
    Sends the prompt to IBM Granite and handles API exceptions.
    Uses the chat-completion endpoint for proper role separation.
    Returns a tuple: (response_text, error_message)
    """
    try:
        model = get_watsonx_model()
        response_text = _call_granite_with_retry(model, system_prompt, user_prompt)
        return response_text, None
    except TransientIBMError as e:
        return None, "IBM Lite Tier Limit or Server Error: Please wait a moment and try again."
    except PermanentIBMError as e:
        return None, str(e)
    except Exception as e:
        logging.error(f"Unexpected Error: {str(e)}")
        return None, "Unexpected Error: Please try again."