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
)

# Lightweight Roman-script Hinglish token detector (strictly pure stdlib).
_HINGLISH_MARKERS = re.compile(
    r"\b("
    r"mujhe|mujhko|mera|meri|mere|mai|main|hum|aap|tum|tera|teri|tere|uska|uski|"
    r"kuch|kya|kaise|kaisa|kaisi|kahan|kaha|kab|kyun|kyu|kaun|kitna|kitne|kitni|"
    r"hai|hain|ho|tha|thi|the|hoga|hogi|karo|karna|kardo|kar\s+do|kar\s+de|kar\s+dena|"
    r"batao|bata|batana|dikhao|dikhana|chahiye|chahie|pasand|nahi|nhi|nahin|mat|"
    r"haan|haanji|ha|accha|achha|acha|badhiya|badiya|theek|thik|sahi|bilkul|"
    r"khana|khaana|khane|khao|bhook|bhookh|teekha|tikha|mirch|mirchi|kam|zyada|jyada|"
    r"andar|wala|wali|wale|yaar|bhai|ek|do|teen|char|chaar|paanch|yahi|wahi|yeh|woh|"
    r"aur|lekin|par|phir|abhi|thoda|thodi|bahut|bahot|bulao|mangao|mangwao|hata|hatao|"
    r"nikal|nikalo|rupaye|rupay|sasta|mehnga|likh|likho|pahuncha|kaisa"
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
            "karo",
            "kardo",
            "kar do",
            "batao",
            "dikhao",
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
        }
    return False


def get_off_topic_refusal(text: str | None) -> str:
    """Return the off-topic refusal in English or Hinglish matching the user's style."""
    if looks_like_hinglish(text):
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
