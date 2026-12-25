"""Translate common food requests. Approval is handled before translation."""
import re


COMMANDS = {
    "dono compare karo": "compare them", "farak kya hai": "compare them",
    "sabse jaldi wala": "fastest", "sabse sasta wala": "cheapest",
    "pehla add karo": "add option 1", "dusra add karo": "add option 2",
    "kitna hua": "cart", "total kitna hai": "cart", "bill kitna hai": "cart",
    "aur dikhao": "show alternatives", "bilkul kam teekha": "mild",
    "kuch aur dikhao": "show alternatives", "कुछ और दिखाओ": "show alternatives",
    "dusre options dikhao": "show alternatives", "aur kya hai": "show alternatives",
    "sabse sasta": "cheapest", "सबसे सस्ता": "cheapest",
    "sabse jaldi": "fastest", "सबसे जल्दी": "fastest",
    "sirf ek": "just one", "सिर्फ एक": "just one",
    "sirf do": "for two", "सिर्फ दो": "for two",
    "cart dikhao": "cart", "mera cart dikhao": "cart", "कार्ट दिखाओ": "cart",
    "order dikhao": "preview", "bill dikhao": "preview", "ऑर्डर दिखाओ": "preview",
    "pehla wala": "add option 1", "dusra wala": "add option 2",
    "doosra wala": "add option 2", "teesra wala": "add option 3",
    "पहला वाला": "add option 1", "दूसरा वाला": "add option 2", "तीसरा वाला": "add option 3",
    "isko add karo": "add it", "ye add karo": "add it",
    "aur sasta": "cheaper", "kuch sasta dikhao": "cheaper", "और सस्ता": "cheaper",
    "kam teekha karo": "swap it for something less spicy",
    "kam tikha karo": "swap it for something less spicy",
    "कम तीखा करो": "swap it for something less spicy",
    "isko hata do": "remove it", "इसे हटा दो": "remove it",
    "order kahan hai": "track my order", "mera order kaha hai": "track my order",
    "mera order kahan hai": "track my order", "ऑर्डर कहाँ है": "track my order",
    "order track karo": "track my order", "mera order cancel karo": "cancel my order",
}
WORDS = {
    "मुझे": "mujhe", "दिखाओ": "dikhao", "चाहिए": "chahiye", "कुछ": "kuch",
    "वेज": "veg", "शाकाहारी": "veg", "जैन": "jain", "तीखा": "spicy",
    "डोसा": "dosa", "दोसा": "dosa", "मसाला": "masala", "पनीर": "paneer",
    "बिरयानी": "biryani", "चाइनीज": "chinese", "चाइनीज़": "chinese",
    "रुपये": "rupees", "रुपए": "rupees", "के": "ke", "अंदर": "andar",
    "मिनट": "minutes", "में": "mein", "बिना": "bina", "मूंगफली": "peanut",
    "मूँगफली": "peanut", "दूध": "milk", "ऑर्डर": "order", "करो": "karo",
    "एक": "ek", "दो": "do", "तीन": "teen", "चार": "chaar",
    "मिनटों": "minutes", "बजट": "budget", "है": "hai",
    "सस्ता": "cheap", "जल्दी": "jaldi", "दही": "dairy",
    "moongfali": "peanut", "mungfali": "peanut", "doodh": "milk",
    "shakahari": "veg", "teekhi": "spicy", "teekhe": "spicy",
}
NUMBERS = {"ek": "1", "do": "2", "teen": "3", "chaar": "4", "char": "4"}


def normalize(text):
    text = text.translate(str.maketrans("०१२३४५६७८९", "0123456789")).rstrip("?।")
    if text in COMMANDS:
        return COMMANDS[text]
    text = " ".join(WORDS.get(word, word) for word in text.replace(",", " ").split())
    text = re.sub(r"under (\d+) hai\b", r"under \1", text)
    text = re.sub(r"^(?:bhai|yaar|genie) ", "", text)
    text = re.sub(r"\b(?:mera )?budget (?:hai )?₹?(\d+)(?: rupees)?(?: hai)?\b", r"under \1", text)
    text = re.sub(r"\b(\d+) (?:rupaye |rupees )?(?:se kam|tak)\b", r"under \1", text)
    text = re.sub(r"\b(?:sirf|only) (veg|jain|vegetarian)\b", r"\1", text)
    text = re.sub(r"\b(peanut|milk|soy|egg|dairy|gluten) (?:nahi|mat) (?:dalna|chahiye)\b", r"without \1", text)
    text = text.replace("jaldi aana chahiye", "jaldi")
    text = re.sub(r"\b(?:mast sa|khane ka mann hai)\b", " ", text)
    if re.search(r"\b(?:nahi|nahin|mat|nhi|don't|never|not)\b|नहीं|मत ", text):
        return "unsupported negation"
    edit = re.fullmatch(r"(?:isko |quantity )?(ek|do|teen|chaar|char|\d{1,2}) (?:kar do|karo|कर do)", text)
    if edit:
        return "make it " + NUMBERS.get(edit[1], edit[1])
    text = re.sub(r"^(?:mujhe|mere liye) ", "", text)
    text = re.sub(r"₹?\s*(\d+)\s*(?:rs\.?|rupees|rupaye|rupay)?\s+ke (?:andar|under)\b", r" under \1 ", text)
    text = re.sub(r"(\d+)\s*(?:min|minutes?|mins) (?:mein|me)\b", r"in \1 minutes", text)
    text = re.sub(r"\bbina (\w+) (?:aur|and) (\w+)(?: ke)?\b", r"without \1 without \2", text)
    text = re.sub(r"\b(\w+) (?:aur|and) (\w+) ke bina\b", r"without \1 without \2", text)
    text = re.sub(r"\b(\w+) ke bina\b", r"without \1", text)
    text = re.sub(r"\bbina (\w+)(?: ke)?\b", r"without \1", text)
    text = re.sub(r"\b(?:dikhao|kuch|batao|khana)\b", " ", text)
    order = re.fullmatch(r"(.+?) (?:order|add) (?:karo|kar do)", text.strip())
    if order:
        text = order[1]
    text = " ".join(text.split())
    first, _, rest = text.partition(" ")
    if first in NUMBERS and rest:
        text = NUMBERS[first] + " " + rest
    return "order " + text if order else text
