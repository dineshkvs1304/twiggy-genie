"""Recognize conversational requests without expanding the checkout vocabulary."""
import re

from .spoken_limits import normalize_limits


GREETING = re.compile(
    r"^(?:hey|hi|hello|हे|हाय)[\s,]+(?:genie|geine|gennie|geni|jeannie|jini|जीनी|जिनी|जिन्नी)"
    r"(?:[\s,!.?।]+|$)"
)
CANCEL = re.compile(
    r"(?:cancel|cancle) (?:(?:the|my|this|that|my last|the last) )?order"
    r"|(?:mera |ye )?order (?:cancel|cancle) (?:karo|kar do|kardo)"
    r"|(?:मेरा )?ऑर्डर कैंसिल (?:करो|कर दो)"
)
TRACK = re.compile(
    r"(?:track|where is|where's|what happened to) (?:my |the )?(?:order|food|delivery)"
    r"|(?:what is |what's )?(?:my |the )?order status"
    r"|(?:when will|when does) (?:my |the )?(?:order|food) (?:arrive|get here)"
    r"|(?:mera )?order (?:kab aayega|kab ayega|kaha hai|kahan hai)"
)


def conversational(text):
    text = GREETING.sub("", text).replace("’", "'").rstrip(" ,?.!।")
    text = re.sub(r"^(?:please |pls |plz )?(?:(?:can|could|would) you (?:please )?)?", "", text)
    text = re.sub(r"[, ]+(?:please|pls|plz|for me|thanks|yaar|bhai)$", "", text)
    text = normalize_limits(text)
    text = re.sub(r"\b(?:a couple of|a pair of)\b", "two", text)
    text = re.sub(r"^(?:could i have|i'd love|let me have|could i get) ", "i want ", text)
    text = re.sub(r"^(?:actually|sorry|wait)[, ]+(?:just |only )?(" + COUNT + r")(?: instead)?$", r"make it \1", text)
    text = re.sub(r"^(?:let's go with|i'll go with|i'll have) (?:the )?(first|second|third) one$", r"add option \1", text)
    if CANCEL.fullmatch(text):
        return "cancel my order"
    if TRACK.fullmatch(text):
        return "track my order"
    if text in {"cancel it", "cancel that", "never mind", "nevermind", "forget it", "stop checkout"}:
        return "stop"
    if text in {"what's in my cart", "show my cart", "show me my cart", "what is in my cart"}:
        return "cart"
    if text in {"go with that", "add that", "add it to my cart", "i'll take it"}:
        return "add it"
    text = re.sub(r"^(?:order me|let me get|i'll have|i'll take|can i order|i'd like to order|i would like to order) ", "order ", text)
    text = re.sub(r"\b(?:v|w)ada[ -]?pa(?:v|w|o)s?\b|(?:वड़ा|वडा) पाव", "vada pav", text)
    text = DISH.sub(lambda m: ALIASES[m[0]], text)
    if re.fullmatch(r"(?:i'm |i am )?(?:really |very |so )?(?:hungry|starving)", text):
        return "recommend for me"
    text = re.sub(r"^(?:i'm |i am )?(?:really |very |so )?(?:hungry|starving)[, ]+", "", text)
    text = re.sub(r"^(?:i'm craving|i am craving|i feel like|i'm in the mood for) ", "show me ", text)
    text = re.sub(r"^(?:actually|wait|sorry)[, ]+(?=make (?:it|that) )", "", text)
    return correct_quantity(text)


# Match whole dish names so a transcription fix cannot rewrite a restriction.
DISH_NAMES = {
    "dosa": ("dosa", "dosai", "dosha", "dosey", "दोसा", "डोसा"),
    "masala dosa": ("masala dosai", "masala dosha", "masala dose"),
    "gulab jamun": ("gulaab jamun", "gulab jamoon", "गुलाब जामुन"),
    "paneer": ("panir", "पनीर"),
    "idli": ("idly", "idlis", "इडली"),
    "sambar": ("sambhar", "sambaar", "सांभर"),
    "biryani": ("biriyani", "briyani", "बिरियानी"),
    "chole bhature": ("chhole bhature", "chole bhatura", "choley bhature", "छोले भटूरे"),
    "pav bhaji": ("pao bhaji", "paw bhaji", "pav bhaji", "पाव भाजी"),
    "pani puri": ("gol gappe", "golgappa", "golgappe", "puchka", "phuchka", "पानी पूरी"),
    "rasmalai": ("ras malai", "रसमलाई"),
    "khichdi": ("khichadi", "khichri", "खिचड़ी"),
    "paratha": ("parantha", "पराठा"),
    "aloo": ("alu", "आलू"),
    "medu vada": ("medhu vada", "medu vadai", "मेदु वड़ा"),
}
ALIASES = {alias: name for name, aliases in DISH_NAMES.items() for alias in aliases}
DISH = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, ALIASES)) + r")(?!\w)")
COUNT = r"(?:one|two|three|four|[1-9]\d?)"
CORRECTION = re.compile(
    rf"((?:order|show me|add|get me|i want) )(?:{COUNT} |a )?(.+?)[, ]+"
    rf"(?:actually|sorry|wait|i mean|no i mean)[, ]+(?:make (?:it|that) |just )?({COUNT})(?: instead)?"
    r"(?: (under ₹?\d+))?"
)


def correct_quantity(text):
    """Resolve a single correction before any commerce tool sees the request."""
    match = CORRECTION.fullmatch(text)
    if match:
        action, dish, count, limit = match.groups()
        if re.search(r"\b(and|or|actually|sorry|wait|instead|make it|i mean)\b|^\d", dish):
            return "ambiguous correction"
        return f"{action}{count} {dish}" + (f" {limit}" if limit else "")
    if re.search(r" (?:actually|sorry|i mean|wait|make it|make that)\b", text) and re.match(
        r"^(order|show me|add|get me|i want) ", text
    ):
        return "ambiguous correction"
    return text
