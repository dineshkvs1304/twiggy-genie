"""Recognize conversational requests without expanding the checkout vocabulary."""
import re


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
    return text
