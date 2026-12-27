"""One chat request to OpenRouter, with the waits free models need. Returns the raw response, unchanged."""

import os
import time

import requests


class ModelUnavailable(Exception):
    """The provider kept refusing. An infrastructure failure, never a wrong answer."""

    def __init__(self, failures: list):
        super().__init__(str(failures[-1])[:600])
        self.failures = failures


_last = 0.0


def chat(cfg: dict, model: str, messages: list, **extra) -> tuple[dict, list]:
    """(raw response, failed attempts before it)"""
    global _last
    body = {"model": model, "messages": messages, "max_tokens": cfg["max_tokens"], "temperature": 0, **extra}
    failures = []
    for wait in [*cfg["retry_waits"], None]:
        time.sleep(max(0, _last + cfg["seconds_between_requests"] - time.time()))
        _last = time.time()
        try:
            r = requests.post(cfg["base_url"] + "/chat/completions", json=body, timeout=cfg["request_timeout"],
                              headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"})
            data = r.json()
            error = data.get("error") or (data.get("choices") or [{"error": "no choices"}])[0].get("error")
            if not error:
                message = data["choices"][0]["message"]
                if message.get("content") or message.get("tool_calls"):
                    return data, failures
                error = {"message": "empty answer", "finish_reason": data["choices"][0].get("finish_reason")}
        except (requests.RequestException, ValueError) as e:
            error = {"message": repr(e)[:300]}
        failures.append({"error": error, "seconds": round(time.time() - _last, 1)})
        if isinstance(error, dict) and error.get("code") in (400, 401, 402, 403, 404):
            break
        if "free-models-per-day" in str(error):
            break
        if wait is not None:
            time.sleep(wait)
    raise ModelUnavailable(failures)
