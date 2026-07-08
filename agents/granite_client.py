import os
from ibm_watsonx_ai.foundation_models import ModelInference
from ibm_watsonx_ai.metanames import GenTextParamsMetaNames as GenParams
from ibm_watsonx_ai.credentials import Credentials
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

_model_instance = None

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
        GenParams.MAX_NEW_TOKENS: 1500,
        GenParams.MIN_NEW_TOKENS: 100,
        GenParams.DECODING_METHOD: "greedy",
        GenParams.REPETITION_PENALTY: 1.1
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
        messages = [{"role": "system", "content": system_prompt}]
        if user_prompt:
            messages.append({"role": "user", "content": user_prompt})
            
        try:
            # Use chat API for instruct models with proper role separation
            response = model.chat(messages=messages)
            return response['choices'][0]['message']['content'].strip()
        except AttributeError:
            # Fallback if chat() is unsupported by this specific model object
            prompt_text = f"<|system|>\n{system_prompt}\n"
            if user_prompt:
                prompt_text += f"<|user|>\n{user_prompt}\n"
            prompt_text += "<|assistant|>\n"
            
            response = model.generate_text(prompt=prompt_text)
            return response.strip()
            
    except Exception as e:
        error_msg = str(e)
        if "401" in error_msg or "403" in error_msg:
            raise PermanentIBMError("IBM Watsonx Auth Error: Check your API Key.")
        elif "429" in error_msg or "50" in error_msg or "timeout" in error_msg.lower():
            raise TransientIBMError(f"Transient IBM API error: {error_msg}")
        else:
            raise PermanentIBMError(f"AI Generation Error: {error_msg}")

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
        return None, f"Unexpected Error: {str(e)}"