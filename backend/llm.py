"""Single provider boundary for structured, schema-validated model responses."""

import json
from functools import lru_cache
from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from .config import Settings

Result = TypeVar("Result", bound=BaseModel)
Provider = Callable[[str, str, dict], str]


def _mock(model: str, prompt: str, schema: dict) -> str:
    if schema.get("title") == "Candidates":
        return '{"pairs":[]}'
    if schema.get("title") == "Suggestions":
        return '{"terms":[]}'
    if schema.get("title") == "CitedDraft":
        first = json.loads(prompt.split("\n", 1)[1])["chunks"][0]
        quote = first["candidate"]
        return json.dumps({"claims": [{"citation": 1, "text": quote, "quote": quote}]})
    return "{}"


@lru_cache(maxsize=1)
def _judge_model(name: str):
    from transformers import AutoModelForCausalLM, AutoTokenizer

    return (AutoTokenizer.from_pretrained(name, trust_remote_code=False),
            AutoModelForCausalLM.from_pretrained(name, use_safetensors=True,
                                                 trust_remote_code=False).eval())


def _binary_judge(model: str, prompt: str, schema: dict) -> str:
    import torch

    if schema.get("title") != "Verdict":
        return "{}"
    tokenizer, network = _judge_model(model)
    messages = [{"role": "user", "content": prompt}]
    inputs = tokenizer.apply_chat_template(messages, add_generation_prompt=True,
                                           return_tensors="pt", return_dict=True)
    # Constrained decoding over the two legal one-token responses.
    choices = [tokenizer.encode(word, add_special_tokens=False) for word in ("No", "Yes")]
    if any(len(tokens) != 1 for tokens in choices):
        return "{}"
    with torch.inference_mode():
        scores = network(**inputs).logits[0, -1, [tokens[0] for tokens in choices]]
    return json.dumps({"correct": bool(scores.argmax().item())})


PROVIDERS: dict[str, Provider] = {"mock": _mock, "binary_judge": _binary_judge}


class LLM:
    """Select a provider by configuration without importing it in application code."""

    def __init__(self, settings: Settings) -> None:
        if settings.llm_provider not in PROVIDERS:
            raise ValueError("Unknown LLM_PROVIDER")
        self.provider = PROVIDERS[settings.llm_provider]
        self.model = settings.llm_model

    def generate(self, prompt: str, schema: type[Result]) -> Result | None:
        """Validate JSON strictly, retry once and return no result on failure."""
        for _ in range(2):
            try:
                raw = self.provider(self.model, prompt, schema.model_json_schema())
                return schema.model_validate_json(raw, strict=True)
            except (ValidationError, TimeoutError, ConnectionError):
                continue
        return None
