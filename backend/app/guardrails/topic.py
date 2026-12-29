"""Pure deterministic off-topic detection to keep Genie focused on food ordering."""

from __future__ import annotations

import re

# If a message clearly mentions food-ordering intent (English or Roman-script Hinglish),
# never reject it as off-topic.
_FOOD_CONTEXT_PATTERN = re.compile(
    r"\b("
    r"food|order|orders|ordering|eat|eating|meal|dinner|lunch|breakfast|brunch|snack|"
    r"craving|hungry|dish|dishes|menu|restaurant|kitchen|cart|checkout|preview|delivery|"
    r"deliver|eta|track|cancel|reorder|budget|bill|price|rupee|rupees|inr|₹|spicy|spice|"
    r"mild|sweet|veg|vegetarian|nonveg|non-veg|jain|egg|eggetarian|vegan|allergen|"
    r"allergy|peanut|peanuts|dairy|gluten|soy|shellfish|nut|nuts|biryani|dosa|idli|"
    r"paneer|curry|naan|roti|paratha|thali|noodles|fried\s*rice|manchurian|chaat|"
    r"samosa|poha|upma|vada|lassi|coffee|tea|chai|dessert|cake|brownie|ice\s*cream|"
    r"address|pincode|replace|start\s*over|clear|"
    # Roman-script Hinglish food & ordering cues
    r"khana|khaana|khane|khao|khilao|bhook|bhookh|bhooka|bhooki|teekha|tikha|teekhi|"
    r"mirch|mirchi|masaledar|masala|namkeen|meetha|mitha|sabzi|subzi|dal|daal|chawal|"
    r"khichdi|pulao|raita|chutney|nashta|nasta|mangao|mangwao|mangwana|hata|hatao|hatana|"
    r"nikal|nikalo|daal\s*do|dal\s*do|shuru\s*se|rupaye|rupay|rs|andar|sasta|saste|"
    r"mehnga|jyada|zyada|kam|dikhana|dikhao|chahiye|pasand|favourite|favorite"
    r")\b",
    re.IGNORECASE,
)

# Clear non-food requests (coding, math homework, creative writing, general trivia).
_OFF_TOPIC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?<!\w)("
        r"python|javascript|typescript|c\+\+|rust|golang|html|css|sql|regex|"
        r"bash|shell\s*script|algorithm|binary\s*tree|linked\s*list|leetcode|"
        r"react\s*component|api\s*endpoint|dockerfile|kubernetes|terraform"
        r")(?!\w)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bjava\b.{0,24}\b(code|script|program|class|function|method|spring|jvm|bug|error|tutorial)\b"
        r"|\b(write|provide|give|generate|create|debug|fix|explain)\b.{0,20}\bjava\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(write|provide|give|generate|create|debug|fix|explain|solve|prove|compute|"
        r"likh|likho|bata|batao|banao|bana)\b.{0,30}"
        r"\b(code|script|program|function|class|query|essay|poem|story|resume|"
        r"cover\s*letter|homework|assignment|equation|integral|derivative|theorem|math)\b"
        r"|\b(code|script|program|function|essay|poem|story|resume|"
        r"cover\s*letter|homework|assignment|equation|integral|derivative|theorem|math)\b.{0,24}"
        r"\b(likh|likho|likh\s*do|bata|batao|banao|bana\s*do|solve\s*karo|debug\s*karo)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(add\s+\d+\s+numbers|prime\s+number|fibonacci|sort\s+an?\s+array|"
        r"stock\s+market|crypto|bitcoin|who\s+is\s+the\s+president|"
        r"weather\s+forecast|translate\s+this\s+paragraph)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:what\s+is\s+the\s+capital\s+of|who\s+won|capital\s+of\s+[a-z]+|"
        r"translate\s+(?:this|the)\b|explain\s+quantum|tell\s+me\s+a\s+joke)\b",
        re.IGNORECASE,
    ),
)

# Explicit response-language override phrases (checked before token heuristics).
_EXPLICIT_ENGLISH_RE = re.compile(
    r"\b("
    r"(?:reply|respond|answer|speak|talk|write|explain|type|tell\s+me|say(?:\s+it)?)"
    r"\s+in\s+english|"
    r"in\s+english\s+(?:please|only|pls)|"
    r"english\s+(?:mein|me|main)\s+(?:batao|bata|bolo|likho|reply|answer|baat)"
    r")\b",
    re.IGNORECASE,
)

_EXPLICIT_HINGLISH_RE = re.compile(
    r"\b("
    r"(?:reply|respond|answer|speak|talk|write|explain|type|tell\s+me|say(?:\s+it)?)"
    r"\s+in\s+(?:hinglish|hindi)|"
    r"in\s+(?:hinglish|hindi)\s+(?:please|only|pls)|"
    r"(?:hinglish|hindi)\s+(?:mein|me|main)\s+(?:batao|bata|bolo|likho|reply|answer|baat)"
    r")\b",
    re.IGNORECASE,
)

# Lightweight Roman-script Hinglish token detector (strictly pure stdlib).
# Avoid bare English homographs like "do", "main", "the", "par", "ha" to prevent false positives.
_HINGLISH_MARKERS = re.compile(
    r"\b("
    r"mujhe|mujhko|mera|meri|mere|mai|hum|aap|tum|tera|teri|tere|uska|uski|"
    r"kuch|kya|kaise|kaisa|kaisi|kahan|kaha|kab|kyun|kyu|kaun|kaunsa|kaunsi|konsa|konsi|"
    r"kitna|kitne|kitni|hai|hain|hoga|hogi|karo|karna|kardo|"
    r"kar\s+do|kar\s+de|kar\s+dena|daal\s+do|dal\s+do|hata\s+do|nikal\s+do|"
    r"de\s+do|bata\s+do|dikha\s+do|bhej\s+do|laga\s+do|le\s+lo|"
    r"batao|bata|batana|dikhao|dikhana|bolo|samjhao|chahiye|chahie|pasand|"
    r"nahi|nhi|nahin|mat|haan|haanji|accha|achha|acha|badhiya|badiya|theek|thik|sahi|bilkul|"
    r"khana|khaana|khane|khao|bhook|bhookh|teekha|tikha|mirch|mirchi|kam|zyada|jyada|"
    r"andar|wala|wali|wale|yaar|bhai|ek|teen|char|chaar|paanch|yahi|wahi|yeh|woh|"
    r"aur|lekin|phir|abhi|thoda|thodi|bahut|bahot|bulao|mangao|mangwao|hata|hatao|"
    r"nikal|nikalo|rupaye|rupay|sasta|mehnga|likh|likho|pahuncha|chalega|hisaab|sirf|"
    r"do\s+(?:masala|dosa|idli|naan|roti|paratha|plate|plates|paneer|biryani|chai|coffee|piece)"
    r")\b",
    re.IGNORECASE,
)

OFF_TOPIC_REFUSAL = (
    "I can only help with Twiggy food ordering — finding restaurants, checking menus "
    "for your diet and allergies, managing your cart, placing orders, and tracking "
    "deliveries. What would you like to eat today?"
)

HINGLISH_OFF_TOPIC_REFUSAL = (
    "Main sirf Twiggy food ordering mein help kar sakta hoon — restaurants dhundhna, "
    "diet aur allergies ke hisaab se menu check karna, cart manage karna, order place "
    "karna aur delivery track karna. Aaj kya khane ka mann hai?"
)


def looks_like_hinglish(text: str | None) -> bool:
    """Return True when text contains clear Roman-script Hinglish markers."""
    if not text or not text.strip():
        return False
    matches = _HINGLISH_MARKERS.findall(text)
    if len(matches) >= 2:
        return True
    if len(matches) == 1:
        token = matches[0].lower()
        # Single distinctive Hindi words strongly signal Hinglish even in mixed sentences.
        return token in {
            "mujhe",
            "mujhko",
            "mera",
            "meri",
            "mere",
            "kuch",
            "kya",
            "kaise",
            "kahan",
            "kitna",
            "kitne",
            "kaunsa",
            "kaunsi",
            "konsa",
            "konsi",
            "karo",
            "kardo",
            "kar do",
            "daal do",
            "dal do",
            "hata do",
            "nikal do",
            "de do",
            "bata do",
            "dikha do",
            "batao",
            "dikhao",
            "bolo",
            "samjhao",
            "chahiye",
            "pasand",
            "nahi",
            "nhi",
            "nahin",
            "haan",
            "haanji",
            "accha",
            "achha",
            "badhiya",
            "theek",
            "khana",
            "khaana",
            "khane",
            "bhook",
            "bhookh",
            "teekha",
            "tikha",
            "mirch",
            "mirchi",
            "yahi",
            "mangao",
            "mangwao",
            "hatao",
            "bulao",
            "rupaye",
            "sasta",
            "chalega",
            "hisaab",
        } or token.startswith("do ")
    return False


def detect_response_language(text: str | None) -> str:
    """Return 'en' or 'hinglish' for the assistant reply to the user's latest message.

    Honors explicit user language requests first (even if phrased in the other language),
    then falls back to Roman-script Hinglish detection.
    """
    if not text or not text.strip():
        return "en"
    if _EXPLICIT_ENGLISH_RE.search(text):
        return "en"
    if _EXPLICIT_HINGLISH_RE.search(text):
        return "hinglish"
    if looks_like_hinglish(text):
        return "hinglish"
    return "en"


def get_off_topic_refusal(text: str | None) -> str:
    """Return the off-topic refusal in English or Hinglish matching the user's style."""
    if detect_response_language(text) == "hinglish":
        return HINGLISH_OFF_TOPIC_REFUSAL
    return OFF_TOPIC_REFUSAL


def is_off_topic_request(text: str | None) -> bool:
    """Return True when a user message is clearly unrelated to Twiggy food ordering."""
    if not text or not text.strip():
        return False
    cleaned = text.strip()
    if _FOOD_CONTEXT_PATTERN.search(cleaned):
        return False
    return any(pattern.search(cleaned) for pattern in _OFF_TOPIC_PATTERNS)
