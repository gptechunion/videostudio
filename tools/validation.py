import re
import wave
import xml.etree.ElementTree as ET

from jsonschema import Draft202012Validator

from studio import ROOT, read

NS = "http://www.w3.org/2001/10/synthesis"
MSTTS = "http://www.w3.org/2001/mstts"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
ET.register_namespace("", NS)
ET.register_namespace("mstts", MSTTS)
SILENCE_TYPES = {"Leading", "Leading-exact", "Tailing", "Tailing-exact", "Sentenceboundary",
                 "Sentenceboundary-exact", "Comma-exact", "Semicolon-exact", "Enumerationcomma-exact"}


def schema(name):
    return read(ROOT / "schemas" / (name + ".json"))


def validate(spec, data):
    Draft202012Validator(spec).validate(data)
    return data


def parse_ssml(raw):
    if re.search(r"<!DOCTYPE|<!ENTITY", raw, re.I):
        raise ValueError("DTD недопустим в SSML")
    root = ET.fromstring(raw)
    allowed = {"speak", "voice", "prosody", "break", "s", "p", "emphasis", "say-as", "sub", "phoneme"}
    if root.tag != f"{{{NS}}}speak" or root.find(f"{{{NS}}}voice") is None:
        raise ValueError("Требуется SSML speak с пространством имён W3C и voice")
    tags = {f"{{{NS}}}{name}" for name in allowed}
    for element in root.iter():
        if element.tag == f"{{{MSTTS}}}silence":
            if element.get("type") not in SILENCE_TYPES or not re.fullmatch(r"\d+ms", element.get("value", "")):
                raise ValueError("mstts:silence требует допустимые type и value в мс")
        elif element.tag not in tags:
            raise ValueError(f"Неподдерживаемый элемент SSML: {element.tag}")
    transcript = " ".join("".join(root.itertext()).split())
    if not transcript:
        raise ValueError("Пустой SSML")
    return transcript


def wav_info(path):
    with wave.open(str(path), "rb") as wav:
        seconds = wav.getnframes() / wav.getframerate()
        if seconds <= 0 or wav.getcomptype() != "NONE":
            raise ValueError("Требуется непустой PCM WAV")
        return {"seconds": seconds, "sampleRate": wav.getframerate(), "channels": wav.getnchannels(),
                "bits": wav.getsampwidth() * 8}
