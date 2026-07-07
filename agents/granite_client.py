import os
from ibm_watsonx_ai.foundation_models import ModelInference
from ibm_watsonx_ai.metanames import GenTextParamsMetaNames as GenParams
from ibm_watsonx_ai.credentials import Credentials

def get_watsonx_model():
    """
    Initializes and authenticates the IBM watsonx.ai Model object.
    Pulls credentials securely from environment variables.
    """
    api_key = os.getenv("WATSONX_API_KEY")
    project_id = os.getenv("WATSONX_PROJECT_ID")
    url = os.getenv("WATSONX_URL", "https://us-south.ml.cloud.ibm.com")
    
    model_id = os.getenv("GRANITE_MODEL_ID", "ibm/granite-8b-code-instruct")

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

    model = ModelInference(
        model_id=model_id,
        params=generate_params,
        credentials=credentials,
        project_id=project_id
    )
    return model

def generate_ai_response(prompt_text):
    """
    Sends the prompt to IBM Granite and handles API exceptions.
    Returns a tuple: (response_text, error_message)
    """
    try:
        model = get_watsonx_model()
        response = model.generate_text(prompt=prompt_text)
        return response.strip(), None
        
    except Exception as e:
        error_msg = str(e)
        if "401" in error_msg:
            return None, "IBM Watsonx Auth Error: Check your API Key."
        elif "429" in error_msg:
            return None, "IBM Lite Tier Limit Reached: Please wait a moment and try again."
        else:
            return None, f"AI Generation Error: {error_msg}"