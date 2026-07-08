import os
from dotenv import load_dotenv
from ibm_watsonx_ai.foundation_models import ModelInference
from ibm_watsonx_ai.credentials import Credentials
import warnings

load_dotenv()

api_key = os.getenv("WATSONX_API_KEY")
project_id = os.getenv("WATSONX_PROJECT_ID")
url = os.getenv("WATSONX_URL", "https://us-south.ml.cloud.ibm.com")

credentials = Credentials(url=url, api_key=api_key)

generate_params = {
    "max_tokens": 1500,
    "temperature": 0.0,
    "stop": ["}\n\n", "```\n"]
}

model_id = "meta-llama/llama-3-3-70b-instruct"
print(f"\n--- Testing {model_id} ---")
try:
    model = ModelInference(
        model_id=model_id,
        credentials=credentials,
        project_id=project_id,
        params=generate_params
    )
    messages = [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "What is 2+2? Reply only with the number."}
    ]
    resp = model.chat(messages=messages)
    print("Success!")
    print(resp)
except Exception as e:
    print(f"Failed: {e}")
