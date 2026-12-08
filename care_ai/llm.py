import json
import os
import re
import time
from base64 import b64encode

import litellm
from litellm.utils import supports_pdf_input
from django.conf import settings as dj_settings

from .settings import plugin_settings as settings

if dj_settings.DEBUG:
    litellm._turn_on_debug()


def encode_image(image) -> str:
    return f"data:{image.content_type};base64,{b64encode(image.read()).decode()}"

def encode_pdf(pdf) -> str:
    return f"data:application/pdf;base64,{b64encode(pdf.read()).decode()}"

_THINKING = re.compile(r"<think>.*?</think>\s*", re.DOTALL)


def model_options(model: str) -> tuple[str, dict]:
    """LiteLLM model id and extra completion kwargs for an allowed model name.

    CARE_AI_MODEL_CONFIG (JSON object, or a dict in PLUGIN_CONFIGS) maps the model name clients
    send to LiteLLM options, so OpenAI-compatible servers (llama.cpp, vLLM, LM Studio) work:

        {"medgemma": {"model": "openai/google/medgemma-2-26B-A4B-it",
                      "api_base": "https://host/v1", "api_key_env": "MEDGEMMA_API_KEY",
                      "timeout": 600,
                      "extra_body": {"chat_template_kwargs": {"enable_thinking": false}}}}

    "model" defaults to the name itself; "api_key_env" names an environment variable so keys
    never live in plugin config. Every other key is passed to litellm.completion unchanged.
    """
    config = settings.CARE_AI_MODEL_CONFIG or {}
    if isinstance(config, str):
        config = json.loads(config)
    options = dict(config.get(model) or {})
    key_env = options.pop("api_key_env", None)
    if key_env:
        options["api_key"] = os.environ.get(key_env, "")
    elif "api_base" in options and "api_key" not in options:
        options["api_key"] = "none"  # OpenAI-compatible servers without auth still need a value
    return options.pop("model", model), options


def ask_ai(
    model: str,
    text: str,
    images: list,
    pdfs: list,
    custom_prompt: str = None,
    response_format: dict = None,
    temperature: float = None,
) -> str:
    # Combine custom prompt with text if provided
    if custom_prompt:
        user_text = f"{custom_prompt}\n\n{text}" if text else custom_prompt
    else:
        user_text = text
    
    llm_model, options = model_options(model)
    model = llm_model
    message = [
        {
            "role": "user",
            "content": [{"type": "text", "text": user_text}],
        }
    ]
    if images:
        if not litellm.supports_vision(model=model):
            raise ValueError(f"Model {model} does not support image inputs")
        for image in images:
            message[-1]["content"].append(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": encode_image(image),
                        "format": image.content_type,
                    },
                }
            )
    
    if pdfs:
        if not supports_pdf_input(model, None):
            raise ValueError(f"Model {model} does not support document inputs")
        for pdf in pdfs:
            message[-1]["content"].append(
                {
                    "type": "file",
                    "file": {
                        "file_data": encode_pdf(pdf),
                    },
                }
            )

    start = time.time()
    if response_format:
        options["response_format"] = response_format
    if temperature is not None:
        options["temperature"] = temperature
    response = litellm.completion(
        model=model,
        messages=message,
        **{settings.CARE_AI_MAX_TOKENS_PARAM_NAME: settings.CARE_AI_MAX_TOKENS},
        **options,
    )
    end = time.time()

    # Some self-hosted servers omit usage; count it as zero rather than failing the request.
    usage_info = getattr(response, "usage", None)
    usage = {
        "input": getattr(usage_info, "prompt_tokens", 0) or 0,
        "output": getattr(usage_info, "completion_tokens", 0) or 0,
        "seconds": end - start,
    }

    try:
        output = response.choices[0].message.content
    except (KeyError, IndexError, AttributeError):
        raise ValueError("Invalid response from AI model")
    if not isinstance(output, str):
        raise ValueError("Invalid response from AI model")
    output = _THINKING.sub("", output)
    return output, usage
