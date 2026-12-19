"""Turns a free-text winter-relief report (Hindi / English / Hinglish) into structured data.

Uses Amazon Bedrock when MODEL_ID is set; otherwise, or if Bedrock fails, a free keyword parser.
"""
import json
import os
import re

import boto3

from .categories import CATEGORIES, NEEDS

MAX_PEOPLE = 500
_bedrock = None


def bedrock():
    global _bedrock
    if _bedrock is None:
        _bedrock = boto3.client("bedrock-runtime")
    return _bedrock


PROMPT = (
    "You extract facts from a winter-relief request written in Hindi, English or Hinglish. "
    "Reply with ONLY one JSON object, no explanation, no markdown, with keys: "
    "people (integer, number of people who need help, 0 if unknown), "
    "needs (list of everything asked for, each one of: " + ", ".join(NEEDS) + "), "
    "amounts (object: for each need that comes with a number in the text, how many; "
    "leave a need out when no number is given), "
    "area (neighbourhood or landmark as text, empty if unknown), "
    "pin (6-digit PIN code as text, empty if unknown).\n"
    "Example: 'teen log hain, kambal chahiye, Malviya Nagar 302017' -> "
    '{"people": 3, "needs": ["blankets"], "amounts": {}, "area": "Malviya Nagar", "pin": "302017"}\n'
    "Example: 'ek budhe baba ko garam kapde chahiye' -> "
    '{"people": 1, "needs": ["warm_clothes"], "amounts": {}, "area": "", "pin": ""}\n'
    "Example: '4 log bhookhe hain Sindhi Camp ke paas, kambal bhi chahiye' -> "
    '{"people": 4, "needs": ["food", "blankets"], "amounts": {}, "area": "Sindhi Camp", "pin": ""}\n'
    "Example: '8 log hain, 5 kambal aur 8 khane ke packet chahiye' -> "
    '{"people": 8, "needs": ["blankets", "food"], "amounts": {"blankets": 5, "food": 8}, "area": "", "pin": ""}\n'
    "Example: 'teen log thand me hain' -> "
    '{"people": 3, "needs": ["blankets"], "amounts": {}, "area": "", "pin": ""}\n'
    "Request: "
)

NUMBER_WORDS = {
    "ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "tin": 3, "three": 3,
    "char": 4, "chaar": 4, "four": 4, "paanch": 5, "panch": 5, "five": 5,
    "chhe": 6, "chhah": 6, "che": 6, "six": 6, "saat": 7, "seven": 7, "aath": 8, "eight": 8,
    "nau": 9, "nine": 9, "das": 10, "dus": 10, "ten": 10, "gyarah": 11, "eleven": 11,
    "barah": 12, "twelve": 12, "pandrah": 15, "fifteen": 15, "bees": 20, "twenty": 20,
    "pachees": 25, "tees": 30, "thirty": 30, "pachaas": 50, "fifty": 50,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7,
    "आठ": 8, "नौ": 9, "दस": 10, "बीस": 20,
}
NEED_WORDS = {k: v["words"] for k, v in CATEGORIES.items()}
FILLER = re.compile(r"\b(hain|hai|chahiye|need|needs|log|logon|people|ko|ki|ke|ka|me|mein|"
                    r"please|plz|help|urgent|jaldi|aur|and|bhi|bahut|bahar|so|rahe|raha|rahi|"
                    r"the|is|are|very|ek|koi)\b", re.I)
# words about the cold itself: they describe the need, never the place ("teen log thand me hain")
COLD = re.compile(r"thand|thandi|sardi|cold|freez|kaanp|kanp|ठंड|सर्दी", re.I)


PERSON_WORDS = {"log", "logon", "logo", "people", "persons", "person", "bachche", "bacche", "bachhe", "baccha",
                "children", "kids", "aadmi", "admi", "aurat", "auratein", "women", "men", "budhe", "buzurg",
                "family", "families", "parivar", "parivaar", "members", "jan", "लोग", "बच्चे"}
# words that may sit between a number and the thing: "5 garam kambal", "8 khane ke packet"
BETWEEN = {"garam", "warm", "extra", "aur", "more", "packet", "packets", "plate", "plates", "set", "sets",
           "ke", "ki", "ka", "naye", "new", "pair", "pairs", "kit", "kits", "dabba", "box"}


def number(word):
    if word.isdigit() and len(word) <= 3:
        return int(word)
    return NUMBER_WORDS.get(word, 0)


def item_amounts(tokens):
    """{'blankets': 5} from '5 kambal' / 'paanch garam kambal' / '8 khane ke packet'."""
    out = {}
    for i, word in enumerate(tokens):
        n = number(word)
        if not n or (i + 1 < len(tokens) and tokens[i + 1] in PERSON_WORDS):
            continue
        for j in range(i + 1, min(i + 4, len(tokens))):
            hit = next((name for name, words in NEED_WORDS.items()
                        if any(tokens[j].startswith(w) for w in words if " " not in w)), None)
            if hit:
                out.setdefault(hit, n)
                break
            if tokens[j] not in BETWEEN:
                break
    return out


def keyword_parse(text):
    """Free, offline fallback parser. Good enough for the demo; Bedrock does it better."""
    low = (text or "").lower()
    pin_m = re.search(r"\b(\d{6})\b", low)
    pin = pin_m.group(1) if pin_m else ""
    no_pin = low.replace(pin, " ") if pin else low

    tokens = re.findall(r"[\w\u0900-\u097F]+", no_pin)
    amounts = item_amounts(tokens)
    people = 0
    for i, word in enumerate(tokens):  # "8 log", "teen bachche": a number right before a word for people
        if number(word) and any(t in PERSON_WORDS for t in tokens[i + 1:i + 3]):
            people = number(word)
            break
    if not people:  # otherwise the first number that is not an item count ("5 kambal")
        counted = list(amounts.values())
        for word in tokens:
            n = number(word)
            if n and n in counted:
                counted.remove(n)
            elif n:
                people = n
                break
    if people and re.search(r"\bfamil(y|ies)\b|parivaar|parivar", no_pin):
        people *= 4  # rough household size, the coordinator can correct it

    # every kind of help mentioned, in the order the words appear ("khana aur kambal" -> food, blankets)
    found = []
    for name, words in NEED_WORDS.items():
        hits = [low.find(w) for w in words if w in low]
        if hits:
            found.append((min(hits), name))
    needs = [name for _, name in sorted(found)]
    if not needs and COLD.search(low):
        needs = ["blankets"]

    area = ""
    near = re.search(r"\b(?:near|paas|pass|in|at)\s+([a-z][a-z .-]{2,40})", no_pin)
    parts = [p.strip(" .") for p in re.split(r"[,\n]", text or "") if p.strip(" .")]
    if near and not any(w in near.group(1) for ws in NEED_WORDS.values() for w in ws) \
            and not COLD.search(near.group(1)):
        area = near.group(1).strip(" .").title()
    elif len(parts) > 1:
        for part in reversed(parts):
            pl = part.lower()
            if any(w in pl for ws in NEED_WORDS.values() for w in ws) or COLD.search(pl):
                continue
            candidate = FILLER.sub(" ", re.sub(r"\d", " ", part))
            candidate = re.sub(r"\s+", " ", candidate).strip(" .")
            words = candidate.lower().split()
            if len(candidate) >= 3 and not all(w in NUMBER_WORDS for w in words):
                area = candidate
                break
    for name in amounts:  # "5 kambal" counts as asking for blankets even if found nowhere else
        if name not in needs:
            needs.append(name)
    return {"people": people, "need": needs[0] if needs else "other", "needs": needs, "amounts": amounts,
            "area": area, "pin": pin}


def normalise(p):
    try:
        people = int(p.get("people") or 0)
    except (TypeError, ValueError):
        people = 0
    raw = p.get("needs")
    if not isinstance(raw, list):
        raw = [p.get("need")]
    needs = []
    for n in raw:
        n = str(n or "").lower()
        if n in CATEGORIES and n not in needs:
            needs.append(n)
    pin = re.sub(r"\D", "", str(p.get("pin") or ""))
    amounts = {}
    if isinstance(p.get("amounts"), dict):
        for k, v in p["amounts"].items():
            try:
                n = int(v)
            except (TypeError, ValueError):
                continue
            if k in CATEGORIES and 0 < n <= MAX_PEOPLE:
                amounts[k] = n
    return {"people": max(0, min(people, MAX_PEOPLE)), "amounts": amounts,
            "need": needs[0] if needs else "other", "needs": needs[:4],
            "area": str(p.get("area") or "")[:80],
            "pin": pin if len(pin) == 6 else ""}


def parse_report(text):
    """Turn free text into {people, need, needs, area, pin}. Uses Bedrock if MODEL_ID is set."""
    model_id = os.environ.get("MODEL_ID", "").strip()
    if model_id:
        try:
            r = bedrock().converse(
                modelId=model_id,
                messages=[{"role": "user", "content": [{"text": PROMPT + text}]}],
                inferenceConfig={"maxTokens": 300, "temperature": 0})
            out = r["output"]["message"]["content"][0]["text"]
            parsed = json.loads(out[out.find("{"): out.rfind("}") + 1])
            return normalise(parsed), "bedrock"
        except Exception as e:  # never lose a report because the AI call failed
            print("bedrock parse failed, using keyword parser:", repr(e))
    return normalise(keyword_parse(text)), "keywords"
