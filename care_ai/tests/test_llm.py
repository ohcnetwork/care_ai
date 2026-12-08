import json
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from care_ai import llm
from care_ai.settings import plugin_settings

CONFIG = {
    "medgemma": {
        "model": "openai/google/medgemma-2-26B-A4B-it",
        "api_base": "http://medgemma.test/v1",
        "timeout": 600,
        "extra_body": {"chat_template_kwargs": {"enable_thinking": False}},
    },
    "keyed": {"model": "openai/x", "api_base": "http://x.test/v1", "api_key_env": "X_KEY"},
}


def fake_response(content, usage=True):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=3, completion_tokens=5) if usage else None,
    )


class ModelOptionsTests(SimpleTestCase):
    def setUp(self):
        patcher = mock.patch.object(plugin_settings, "CARE_AI_MODEL_CONFIG", json.dumps(CONFIG))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_openai_compatible_options(self):
        model, options = llm.model_options("medgemma")
        self.assertEqual(model, "openai/google/medgemma-2-26B-A4B-it")
        self.assertEqual(options["api_base"], "http://medgemma.test/v1")
        self.assertEqual(options["api_key"], "none")  # no-auth server still needs a value
        self.assertEqual(options["extra_body"], CONFIG["medgemma"]["extra_body"])

    def test_api_key_from_env_only(self):
        with mock.patch.dict("os.environ", {"X_KEY": "secret"}):
            _, options = llm.model_options("keyed")
        self.assertEqual(options["api_key"], "secret")
        self.assertNotIn("api_key_env", options)

    def test_unconfigured_model_passes_through(self):
        self.assertEqual(llm.model_options("github/gpt-4o"), ("github/gpt-4o", {}))

    def test_ask_ai_forwards_options_and_strips_thinking(self):
        with mock.patch.object(llm.litellm, "completion", return_value=fake_response("<think>x</think>{\"a\": 1}", usage=False)) as completion:
            out, usage = llm.ask_ai(
                "medgemma", "note", [], [], "prompt",
                response_format={"type": "json_object"}, temperature=0,
            )
        kwargs = completion.call_args.kwargs
        self.assertEqual(kwargs["model"], "openai/google/medgemma-2-26B-A4B-it")
        self.assertEqual(kwargs["response_format"], {"type": "json_object"})
        self.assertEqual(kwargs["temperature"], 0)
        self.assertEqual(kwargs["timeout"], 600)
        self.assertEqual(out, '{"a": 1}')
        self.assertEqual((usage["input"], usage["output"]), (0, 0))  # server sent no usage
