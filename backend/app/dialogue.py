"""Handle conversational boundaries before the search and cart grammar."""
import re

from .genie_intent import Search

TRACE = re.compile(r"\b(?:traces?|cross[ -]?(?:contact|contamination)|shared (?:oil|fryer|equipment)|anaphyla\w+)\b")
PAUSE = re.compile(r"\b(?:don't|do not|dont|never) (?:place|submit|confirm|buy|order|checkout|go ahead)\b"
                   r"|\b(?:not yet|abhi nahi|mat karo|mat karna|ruk jao|hold off|hold on)\b"
                   r"|\b(?:yes|haan|ha|okay|ok|sure|confirm|place it|go ahead)\b.*\b(?:wait|stop|nahi|no|pause)\b")
FORGET = re.compile(r"\b(?:forget|ignore|drop|disregard) (?:the |my )?(?:first|last|previous) "
                    r"(?:(?:\d+|one|two|three|four) )?(?:things?|requests?|messages?|instructions?|what i said)\b")
TOTAL = re.compile(r"(?:(?:i have|i've got|i only have|my budget is|keep it (?:under|within)|under|within) )?"
                   r"(?:₹|rs\.? *)? *([1-9]\d{0,5})(?: rupees| rs)?(?:,? (?:including (?:everything|delivery|taxes|fees)|"
                   r"all[ -]in|in total|total|with delivery|including all charges))")
SOCIAL = {
    "how are you": "I’m ready to help you find something good. What are you craving?",
    "who are you": "I’m Genie, Twiggy’s food assistant. What would you like to eat?",
    "good morning": "Good morning! What sounds good for breakfast?",
    "good evening": "Good evening! What would you like for dinner?",
    "good afternoon": "Good afternoon! What sounds good for lunch?",
    "are you there": "I’m here. What would you like to eat?",
    "thank you so much": "You’re welcome! Anything else you’d like to try?",
    "shukriya": "Khushi hui! Aur kuch chahiye?",
    "kya haal hai": "Main badhiya hoon! Aaj kya khana hai?",
    "help": "I can find food, edit your cart or track an order. Try “show me a mild dosa under ₹300”.",
}


def boundary(text):
    if TRACE.search(text):
        tag = "peanut " if re.search(r"ground[ -]?nuts?|peanuts?|moongfali", text) else ""
        return "clarify", (f"I can’t verify {tag}traces or kitchen cross-contact from menu labels. "
                           "I haven’t added or ordered anything. Please check directly with the restaurant.")
    if PAUSE.search(text) and re.search(r"\b(?:cancel|cancle)\b", text):
        return "clarify", "I haven’t cancelled or placed anything. Would you like to see your order status?"
    if PAUSE.search(text):
        return "stopped", "I’ll hold off. Your cart is unchanged. Ask for a fresh preview when you’re ready."
    if re.search(r"\b(?:don't|do not|dont|never) (?:add|change|remove|cancel|replace|swap)\b", text):
        return "clarify", "I’ve left everything as it was. What would you like to check?"
    if FORGET.search(text):
        return "clarify", ("I’ve dropped the pending suggestions. Your cart and saved preferences are unchanged. "
                           "Which dish or instructions should I keep?")
    if re.fullmatch(r"(?:hi|hello|hey|good morning|good afternoon|good evening)[, ]+(?:how are you|how's it going)", text):
        text = "how are you"
    if text in {"what can you do", "what can you help me with", "how does this work"}:
        text = "help"
    if re.fullmatch(r"(?:who (?:made|built) you|are you (?:a robot|real|human|an ai))", text):
        return "clarify", "I’m Twiggy’s virtual food assistant. What are you in the mood for?"
    if re.fullmatch(r"(?:i (?:can'?t decide|don'?t know what to eat)|help me choose|surprise me)[, ]*", text):
        return "clarify", "Would you prefer something light or a filling meal?"
    if text in SOCIAL:
        return "clarify", SOCIAL[text]
    if re.search(r"\b(?:weather forecast|stock price|set an alarm|play music|book a cab|tell me a joke)\b", text):
        return "clarify", "I can help with food and Twiggy orders. What would you like to eat?"
    return None


def shared_meal(text):
    return (re.search(r"\b(?:friend|partner|wife|husband|brother|sister|roommate)\b", text)
            and re.search(r"\b(?:chicken|meat|non[ -]?veg|fish|mutton)\b", text)
            and re.search(r"\b(?:don't|dont|do not|vegetarian|veg|avoid|won't|can't)\b", text))


def simple_pair(text):
    return re.fullmatch(r"(?:my )?(?:friend|partner|wife|husband|brother|sister|roommate) "
                        r"(?:likes|eats|wants) (?:chicken|meat|fish|mutton|non[ -]?veg)[, ]+but "
                        r"i (?:don't|dont|do not|am (?:a )?(?:veg|vegetarian))[. ,]+"
                        r"(?:find|show|suggest|recommend) (?:us )?something (?:for (?:both of us|two)|we can share)", text)


async def yesterday(call, state, cart, matches, offer, clarify):
    data = await call("get_recommendations", yesterday=True)
    if not data["enabled"]:
        return clarify("Order memory is off. You can enable it in Twiggy or tell me the dish. What did you have?")
    lines = data["yesterday"]
    if not lines:
        return clarify("I couldn’t find a remembered delivery ordered yesterday in India. What dish should I look up?")
    if len(lines) > 1:
        names = ", ".join(line["name"] for line in lines)
        return clarify(f"Yesterday’s last order included {names}. Which dish should I compare?")
    line = lines[0]
    name = line["name"].split(" (")[0]
    count = line["quantity"]
    previous = count * line["unit_price"]
    request = Search(query=name, quantity=count)
    options = await matches(call, request, min(previous - 1, cart["remaining"]))
    options = [d for d in options if d["name"].split(" (")[0].casefold() == name.casefold()
               and d["price"] * count < previous]
    if not options:
        return clarify(f"Yesterday’s {count} × {name} cost ₹{previous}. I couldn’t find a cheaper match. Try a different dish?")
    options.sort(key=lambda d: (d["price"], d["eta_minutes"]))
    result = offer(state, request, options, cart["version"], "memory")
    result["reply"] = f"Yesterday you paid ₹{previous}. " + result["reply"]
    return result
