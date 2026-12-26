"""Parse number words only in price and delivery expressions."""
import re

SMALL = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
VALUES = {word: n for n, word in enumerate(SMALL, 1)}
VALUES.update({word: n * 10 for n, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)})
VALUES.update(ek=1, do=2, teen=3, chaar=4, paanch=5, bees=20, tees=30, pachaas=50)
WORD = "|".join(VALUES)
NUMBER = rf"(?:{WORD})(?:[ -](?:{WORD}|hundred|sau|thousand|and(?= (?:{WORD})\b)))*"
LIMIT = re.compile(rf"\b(under|below|within|up to|in|budget is|less than|at most|no more than|budget of|within the next) (?:₹ *)?({NUMBER})\b")
UNITS = re.compile(rf"\b({NUMBER}) (?=minutes?\b|mins?\b|rupees?\b|rupaye\b|rs\b|ke andar\b|se kam\b)")


def number(phrase):
    words = phrase.replace("-", " ").split()
    total = 0
    if len(words) >= 2 and words[1] == "thousand" and VALUES.get(words[0], 10) < 10:
        total = 1000 * VALUES[words[0]]
        words = words[2:]
        if not words:
            return total
        if words[0] == "and":
            words = words[1:]
    if len(words) >= 2 and words[1] in ("hundred", "sau") and VALUES.get(words[0], 10) < 10:
        total += 100 * VALUES[words[0]]
        words = words[2:]
        if not words:
            return total
        if words[0] == "and":
            words = words[1:]
    digits = [VALUES.get(word, 0) for word in words]
    if len(digits) == 1 and digits[0]:
        return total + digits[0]
    if len(digits) == 2 and digits[0] >= 20 and 0 < digits[1] < 10:
        return total + sum(digits)
    raise ValueError("Ambiguous number")


def render_limit(match):
    prefix, words = match.groups()
    tail = match.string[match.end():].lstrip()
    # "under two hundred and two idlis" has two possible readings.
    if " and " in words and tail and not re.match(
        r"^(?:rupees?|rs|rupaye|and|in|within|without|no|under|below|with)\b|^[,.?!]", tail
    ):
        raise ValueError("Unclear amount or quantity")
    return f"{prefix} {number(words)}"


def normalize_limits(text):
    text = re.sub(r"\b(?:within the next|in the next)\b", "within", text)
    text = re.sub(r"\b(?:in|within|under) half an hour\b", "within 30 minutes", text)
    text = re.sub(r"\b(?:in|within|under) (?:an|one) hour\b", "within 60 minutes", text)
    try:
        text = LIMIT.sub(render_limit, text)
        return UNITS.sub(lambda m: str(number(m[1])) + " ", text)
    except ValueError:
        return "unsupported number"
