import json
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

from studio import CFG, required


class TransientFoundryError(OSError):
    """Retry only short server-requested waits within the existing attempt budget."""

    def __init__(self, message, delay):
        super().__init__(message)
        self.delay = delay


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def system_prompt(instructions, schema):
    return (instructions +
            "\nВерни только JSON-объект с результатом, соответствующий этой JSON Schema. "
            "Не возвращай саму схему, поля type, properties и required — это описание формата.\n" +
            json.dumps(schema, ensure_ascii=False))


def generate(role, instructions, inputs, schema, usage):
    cfg = {**CFG["foundry"], **CFG["foundry"]["roles"].get(role, {})}
    endpoint = required(cfg["base_url_env"]).rstrip("/")
    url = urlsplit(endpoint)
    if url.scheme != "https" or not url.hostname or url.query or url.fragment or not url.path.endswith("/openai/v1"):
        raise ValueError("Требуется HTTPS base URL ресурса Foundry, заканчивающийся /openai/v1")
    deployment = cfg.get("deployment") or required(cfg["deployment_env"])
    payload = {"model": deployment, "response_format": {"type": "json_object"},
               "messages": [{"role": "system", "content": system_prompt(instructions, schema)},
                            {"role": "user", "content": json.dumps(inputs, ensure_ascii=False)}]}
    if cfg.get("temperature") is not None:
        payload["temperature"] = cfg["temperature"]
    request = Request(endpoint + "/chat/completions", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", "api-key": required(cfg["key_env"])})
    usage("model_calls", 1)
    try:
        with build_opener(NoRedirect()).open(request, timeout=cfg["timeout_seconds"]) as response:
            result = json.load(response)
    except HTTPError as exc:
        message = f"Foundry HTTP {exc.code}, deployment {deployment}"
        if exc.code in (408,429,500,502,503,504):
            retry = exc.headers.get("Retry-After") if exc.headers else None
            if retry is None or (retry.isdigit() and int(retry)<=60):
                raise TransientFoundryError(message,int(retry or 0)) from None
        raise RuntimeError(message) from None
    if not isinstance(result,dict) or not result.get("choices"):
        raise ValueError(f"Foundry не вернул choices для роли {role}")
    usage("tokens", result.get("usage") or {})
    choice = result["choices"][0]
    if choice["finish_reason"] != "stop":
        raise ValueError(f"Foundry finish_reason={choice['finish_reason']}")
    content = (choice.get("message") or {}).get("content")
    if not isinstance(content,str):
        raise ValueError(f"Пустой ответ Foundry для роли {role}")
    return json.loads(content)
