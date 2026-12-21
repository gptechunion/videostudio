"""Optional Azure image generation for objects absent from the studio library."""
import base64
import io
import json
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from PIL import Image

from providers.azure_foundry import NoRedirect
from studio import CFG, required


def create_png(subject, usage):
    cfg = CFG["foundry"]
    base = required(cfg["base_url_env"]).rstrip("/")
    url = urlsplit(base)
    if url.scheme != "https" or not url.hostname or url.query or url.fragment or not url.path.endswith("/openai/v1"):
        raise ValueError("Для изображений нужен адрес Azure Foundry с окончанием /openai/v1")
    payload = dict(model=required("VS_IMAGE_DEPLOYMENT"), n=1, size="1024x1024",
                   background="transparent", output_format="png", quality="medium",
                   prompt="Single isolated studio product photograph. Centered, front three-quarter view, "
                          "full object with clear margins, soft light, rich natural colors, transparent "
                          "background. No labels, text, logos, people or props. Object: " + subject)
    request = Request(base + "/images/generations?api-version=preview",
                      data=json.dumps(payload).encode(), headers={"Content-Type": "application/json",
                      "api-key": required(cfg["key_env"])})
    usage("image_calls", 1)
    with build_opener(NoRedirect()).open(request, timeout=cfg["timeout_seconds"]) as response:
        data = base64.b64decode(json.load(response)["data"][0]["b64_json"], validate=True)
    with Image.open(io.BytesIO(data)) as image:
        if image.format != "PNG" or image.size != (1024, 1024) or "A" not in image.getbands():
            raise ValueError("Azure Images не вернул прозрачный PNG 1024 × 1024")
        alpha = image.getchannel("A")
        box = alpha.getbbox()
        if not box or alpha.getextrema() != (0, 255) or alpha.histogram()[0] < 50000:
            raise ValueError("У изображения нет видимого предмета или прозрачного фона")
    return data
