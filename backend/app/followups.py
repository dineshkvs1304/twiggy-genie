"""Resolve references only against options visible in this conversation."""
import re
from .genie_intent import ALIASES, TAGS

SHORTCUTS = {
    "which one is the cheapest": "cheapest", "which one costs the least": "cheapest",
    "which one will arrive first": "fastest", "which one arrives first": "fastest",
    "which one is the fastest": "fastest", "which one is rated highest": "best rated",
    "which one is the mildest": "mildest", "which one is less spicy": "mildest",
    "which one is the spiciest": "spiciest", "sabse mild": "mildest",
    "kitna time lagega": "how long will it take",
    "does it have any allergens": "show allergens", "how much does it cost": "what is its price",
    "how much will it cost": "what is its price", "how long does delivery take": "how long will it take",
    "what's the difference": "compare them", "compare these": "compare them",
    "how much money do i have left": "what's my budget", "what did i choose": "what did i pick",
    "go with this one": "add it", "add that to my cart": "add it",
    "vegetarian obviously": "vegetarian", "something spicy": "spicy",
    "something mild": "mild", "a little less spicy": "mild",
    "what's the total": "cart", "okay show me the final bill": "preview",
    "how long does it take": "how long will it take", "how soon can i get it": "how long will it take",
    "what about the price": "what is its price", "add that one": "add it",
    "i want that one": "add it", "which one is fastest": "fastest", "which is the fastest": "fastest",
    "which one is cheapest": "cheapest", "which is the cheapest": "cheapest",
    "which is the best rated": "best rated", "which one is best": "best rated",
    "show me the final bill": "preview", "show me the bill": "preview",
    "what else do you have": "show alternatives", "anything else": "show alternatives",
    "how much is left": "what's my budget", "what were we looking at": "remind me",
    "what are my options": "remind me", "why did you pick this": "why this one",
    "show me cheaper options": "something cheaper", "something more affordable": "something cheaper",
}

ORDINAL = {"first": 0, "second": 1, "third": 2, "1": 0, "2": 1, "3": 2}
INFO = re.compile(
    r"what(?:'s| is| about) (?:its |the )?(?:rating|price|eta|spice level|delivery time|allergens)"
    r"|how (?:long will it take|much is it|spicy is it)|when will it arrive"
    r"|is it (?:veg|vegetarian|jain|spicy)|(?:show |check )?allergens"
    r"|does (?:it|this|that) (?:have|contain|include) (.+)"
)


RANK = {
    "cheapest": ("price", 1), "fastest": ("eta_minutes", 1),
    "best rated": ("rating", -1), "mildest": ("spice_level", 1),
    "spiciest": ("spice_level", -1),
}
REFERENCE = re.compile(r"\b(?:the )?(first|second|third|1|2|3) (?:one|option|dish)\b|\boption (1|2|3)\b")


def option_question(text):
    """Resolve a single named option only for read-only questions."""
    match = REFERENCE.search(text)
    if not match or REFERENCE.search(text, match.end()):
        return None
    question = text[:match.start()] + "it" + text[match.end():]
    question = SHORTCUTS.get(question, question)
    if INFO.fullmatch(question):
        return ORDINAL[match[1] or match[2]], question


def details(text, proposal):
    match = INFO.fullmatch(text)
    if not match:
        return None
    d = proposal["options"][proposal.get("selected", 0)]
    tags = d.get("allergens", [])
    count = proposal["request"]["quantity"]
    lines = [f'{count} × {d["name"]} · ₹{count*d["price"]} · {d["eta_minutes"]} min',
             f'Rating {d.get("rating", "unlisted")} · Spice {d["spice_level"]}/5 · {d["veg_type"]}']
    if "jain_friendly" in d:
        lines.append("Jain-friendly" if d["jain_friendly"] else "Not marked Jain-friendly")
    lines.append("Listed allergens: " + (", ".join(tags) or "none listed"))
    if match[1]:
        tag = ALIASES.get(match[1], match[1])
        if tag not in TAGS:
            lines.append("I can’t verify that ingredient from the catalogue.")
        elif tag in tags:
            lines.append(f"The catalogue lists {tag}.")
        else:
            lines.append(f"{tag.capitalize()} isn’t listed. Cross-contact is unknown.")
    return "\n".join(lines)


def cart_edit(text, items):
    keep = re.fullmatch(r"(?:keep only|only keep|(?:actually )?(?:remove|forget|drop) everything except) (?:the )?(.+)", text)
    cheaper = re.fullmatch(r"make (?:the )?(.+?) cheaper(?: and keep the rest)?", text)
    remove = re.fullmatch(r"(?:remove|delete|drop|take out) (?:the )?(.+?)(?: from (?:the |my )?cart)?", text)
    change = re.fullmatch(r"(?:make|set|change) (?:the )?(.+?) (?:to )?(one|two|three|four|[1-9]\d?)", text)
    if not (keep or cheaper or remove or change):
        return None
    target = (keep or cheaper or remove or change)[1]
    if cheaper and target in {"it", "that"} and len(items) == 1:
        return "cheaper line", items[0]
    if target in {"it", "that"}:
        return None
    ordinal = re.fullmatch(r"(first|second|third|1|2|3)(?: item| one)?", target)
    if ordinal:
        index = ORDINAL[ordinal[1]]
        choices = items[index:index + 1]
    else:
        words = set(target.split())
        choices = [d for d in items if words <= set(re.findall(r"\w+", d["name"].casefold()))]
    if len(choices) != 1:
        return "ambiguous", None
    if cheaper:
        return "cheaper line", choices[0]
    if keep:
        return "keep it", choices[0]
    return ("remove it" if remove else "make it " + change[2]), choices[0]
