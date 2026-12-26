"""One chat turn. Only exact approval messages can enter checkout."""
import os
import re

from . import dialogue, meals, planner, followups, recovery, contextual
from .speech import conversational
from .hinglish import normalize
from .genie_intent import Search, TAGS, WORDS, local_search, menu_choice, spoken_request, suggest


CUISINES = {"north indian", "south indian", "biryani", "chinese", "healthy",
            "seafood", "desserts", "street food"}
# The dataset has dish names but no portion weights or nutrition information.
CRAVINGS = {
    "lighter": ("idli", "salad", "upma", "sprouts"),
    "filling": ("thali", "biryani", "bhature", "paratha", "khichdi", "bowl"),
    "sweet": ("brownie", "jamun", "custard", "rasmalai", "chikki"),
    "crunchy": ("puri", "chikki", "chaat"),
    "comfort": ("khichdi", "dal makhani", "lemon rice", "idli"),
}
EDIT = re.compile(r"make it (one|two|three|four|\d{1,2})|(do|teen) kar do")


class Rejected(Exception):
    pass


def answer(status, reply, **data):
    return dict(status=status, reply=reply, **data)


def clarify(question="Which dish or cuisine would you like?"):
    return answer("clarify", question)


def compatible(item, request):
    return ((not request.nonveg or item["veg_type"] == "nonveg")
            and (not request.eggetarian or item["veg_type"] in {"veg", "egg"})
            and not set(item["allergens"]).intersection(request.avoid)
            and (not request.jain or item["jain_friendly"])
            and (not (request.veg or request.jain) or item["veg_type"] == "veg")
            and (not request.minutes or item["eta_minutes"] <= request.minutes))


def matches_query(query, restaurant, dish):
    # A chicken roll at Biryani Hub is not a match for "chicken biryani".
    terms = query.casefold().split()
    fields = [dish["name"], restaurant.get("cuisine", "")]
    # A partial store name like "Dosa" alone should not match the entire menu.
    if len(terms) > 1:
        fields.append(restaurant.get("name", ""))
    def contains(field):
        words = field.casefold().split()
        return all((term in words if term.isdigit() else term in field.casefold()) for term in terms)

    return any(contains(field) for field in fields)


async def matches_for(call, request, available, ceiling=5):
    if request.mild:
        ceiling = min(ceiling, 2)
    if request.spicy and ceiling < 3:
        return []
    price = available // request.quantity
    if price < 1 or ceiling < 0 or not set(request.avoid) <= TAGS:
        return []
    craving = CRAVINGS.get(request.query)
    query = "" if craving else request.query
    results = await call("search_restaurants", query=query, limit=20,
                         max_price=price, max_eta=request.minutes,
                         min_spice=3 if request.spicy else 0, max_spice=ceiling,
                         veg=True if request.veg or request.jain else False if request.nonveg else None)
    choices = [dict(dish, restaurant=restaurant.get("name", ""), cuisine=restaurant.get("cuisine", ""))
            for restaurant in results["restaurants"]
            for dish in restaurant["matching_dishes"]
            if matches_query(query, restaurant, dish) and compatible(dish, request)]
    if craving:
        choices = [dish for dish in choices if any(word in dish["name"].casefold() for word in craving)]
        choices.sort(key=lambda dish: (-dish["rating"], dish["price"]))
    if request.quick:
        choices.sort(key=lambda dish: (dish["eta_minutes"], dish["price"]))
    return choices


def offer(state, request, choices, version, source):
    # Keep the menu order for the primary match. Prefer distinct dishes on the cards.
    distinct = {}
    for item in choices:
        distinct.setdefault(item["name"].casefold(), item)
        if len(distinct) == 3:
            break
    options = list(distinct.values())
    state["proposal"] = dict(request=request.model_dump(), options=options, version=version)
    dish = options[0]
    return answer("suggestion", f'{request.quantity} × {dish["name"]} for '
                  f'₹{request.quantity * dish["price"]}. Reply “add it” for this pick or select an option.',
                  dish=dish, options=options, quantity=request.quantity, source=source)


def unavailable(state, request, version, available, explanation=None):
    if not explanation:
        target = request.query or "this request"
        explanation = (f'No eligible match for “{target}” within ₹{available} '
                       f'for {request.quantity} {"portion" if request.quantity == 1 else "portions"}.')
    if available < 1:
        return answer("no_match", "No budget left. Would you like to review your cart?")
    if request.quantity > 1 and available // request.quantity < 1:
        explanation += " The budget cannot cover even ₹1 per portion."
    elif request.quantity > 1:
        explanation += f" That allows ₹{available // request.quantity} per portion."
    if request.quantity > 1 and not request.budget:
        explanation += " The budget is a hard limit, even for a group order."
    state["retry"] = dict(request=request.model_dump(), version=version)
    return answer("no_match", explanation + " Show other dishes with the same limits?",
                  can_retry=True)


async def alternatives(call, state, retry, cart):
    if not retry or retry["version"] != cart["version"]:
        return clarify("That search has expired. What should I look for?")
    original = Search.model_validate(retry["request"])
    available = min(cart["budget"], original.budget or cart["budget"]) - cart["total"]
    broader = original.model_copy(update={"query": ""})
    choices = await matches_for(call, broader, available)
    if not choices:
        state["retry"] = dict(request=broader.model_dump(), version=cart["version"])
        hint = "Review your cart"
        if original.quantity > 1:
            hint = "Try one portion"
        elif original.budget and original.budget < cart["budget"]:
            hint = "Try a different price limit"
        return answer("no_match", f'No eligible alternatives for {original.quantity} within ₹{available}. '
                      f'Your cart is unchanged. {hint}, or search for another dish?')
    words = set(original.query.casefold().split())
    old = {d["dish_id"] for d in retry.get("options", [])}
    choices = [d for d in choices if d["dish_id"] not in old]
    if not choices:
        return clarify("No other eligible dishes. What should I look for?")
    choices.sort(key=lambda d: recovery.alternative_rank(d, words, retry.get("similar_restaurant")))
    result = offer(state, broader, choices, cart["version"], "alternative")
    venue = result["dish"].get("restaurant")
    prefix = f"Another option from {venue}. " if venue else "Here’s a different option. "
    result["reply"] = prefix + result["reply"]
    return result


async def refine_search(call, state, previous, text, cart):
    """Refine pending suggestions without editing the cart."""
    quantity = EDIT.fullmatch(text) or re.fullmatch(r"(?:just |try |for )?(one|two|three|four|[1-9]\d?)(?: portions?)?", text)
    ceiling = re.fullmatch(r"(?:under|within|up to|budget of) ₹?([1-9]\d{0,5})", text)
    eta = re.fullmatch(r"(?:in |within |under )?([1-9]\d{0,2}) ?min(?:ute)?s?", text)
    extra = None
    has_count = False
    if not (quantity or ceiling or eta):
        filters = re.sub(r"^(?:also|and|make it|keep it) ", "", text)
        has_count = bool(re.match(r"^(?:one|two|three|four|[1-9]\d?) ", filters))
        if not has_count and not re.match(
            r"^(?:under |within |in |without |no |veg\b|vegetarian\b|jain\b|mild\b|spicy\b|.*[ -]free$)", filters
        ):
            return None
        try:
            extra = local_search(filters)
        except ValueError:
            return clarify("Which filters should I apply?")
        if not extra:
            return clarify("Which ingredients should I exclude?")
        if extra.query:
            return None
    if previous["version"] != cart["version"]:
        return clarify("Your cart changed. What should I look for now?")
    request = Search.model_validate(previous["request"])
    if quantity:
        word = next(value for value in quantity.groups() if value)
        count = WORDS.get(word) or int(word)
        if not count:
            return clarify("How many portions should I search for?")
        request.quantity = count
    elif ceiling:
        request.budget = min(int(ceiling[1]), cart["budget"])
    elif extra:
        if has_count:
            request.quantity = extra.quantity
        if request.nonveg and (extra.jain or extra.veg):
            return clarify("Should I start a fresh vegetarian search?")
        request.avoid = sorted(set(request.avoid + extra.avoid))
        request.veg |= extra.veg
        request.jain |= extra.jain
        if extra.spicy or extra.mild:
            request.spicy, request.mild = extra.spicy, extra.mild
        if extra.budget:
            request.budget = min(request.budget or cart["budget"], extra.budget)
        if extra.minutes:
            request.minutes = min(request.minutes or 300, extra.minutes)
    elif int(eta[1]) <= 300:
        request.minutes = int(eta[1])
    else:
        return clarify("What delivery time should I use (1–300 minutes)?")
    available = min(request.budget or cart["budget"], cart["budget"]) - cart["total"]
    choices = await matches_for(call, request, available)
    if choices:
        if not request.query and not request.quick:
            choices.sort(key=lambda d: (d["price"], d["eta_minutes"]))
        return offer(state, request, choices, cart["version"], "local")
    return unavailable(state, request, cart["version"], available)


def selection(text):
    match = re.fullmatch(r"(?:add|choose|pick) (?:the )?(?:option )?(first|second|third|[1-3])(?: one)?", text)
    if text == "add it":
        return 0
    if match:
        return {"first": 0, "second": 1, "third": 2, "1": 0, "2": 1, "3": 2}[match[1]]
    return None


async def preview(call, state, seal):
    cart = await call("preview_order")
    if state.get("total_limit") and cart["total"] > state["total_limit"]:
        return clarify(f'Your cart exceeds ₹{state["total_limit"]}. Which item should I change?')
    state["approval"] = seal(cart.pop("confirmation_id"))
    lines = ", ".join(f'{i["quantity"]} × {i["name"]}' for i in cart["items"])
    return answer("preview", f'{lines} · ₹{cart["total"]} · {cart["eta_minutes"]} min. '
                  'Place this simulated order? Reply yes or no.', cart=cart)


async def turn(message, state, call, seal, unseal, *, emit=None):
    if state.get("total_limit"):
        original_call = call

        async def call(name, **args):
            cap = state.get("total_limit")
            if cap and name in {"add_to_cart", "add_bundle", "update_cart"}:
                args["max_total"] = min(cap, args.get("max_total") or cap)
            result = await original_call(name, **args)
            if cap and name == "view_cart":
                budget = min(cap, result["budget"])
                return dict(result, budget=budget, remaining=budget - result["total"])
            return result

    text = " ".join(message.casefold().split()).rstrip(".!।")
    approval = state.pop("approval", None)
    high = state.pop("high", False)
    proposal = state.pop("proposal", None)
    pending = state.pop("edit", None)
    meal = state.pop("meal", None)
    retry = state.pop("retry", None)
    if text in {"yes", "haan", "ha", "हाँ", "हां"}:
        if retry and not approval:
            cart = await call("view_cart")
            return await alternatives(call, state, retry, cart)
        if not approval:
            return clarify("There is no active preview. What would you like to order?")
        receipt = await call("place_order", confirmation_id=unseal(approval),
                             acknowledge_high_value=high)
        if receipt["status"] == "HIGH_VALUE_CONFIRMATION_REQUIRED":
            state.update(approval=seal(receipt["confirmation_id"]), high=True)
            return answer("confirm_again", f'₹{receipt["total"]} exceeds ₹2,000. '
                          'Reply yes again to place this order, or no to stop.')
        state.pop("total_limit", None)
        state["order"] = receipt["order_id"]
        state.pop("preferences", None)
        return answer("placed", f'Simulated order placed for ₹{receipt["total"]}.', order=receipt)
    # Only the literal replies above can authorize a purchase.
    # Strip acknowledgement prefixes only after the literal checkout consent check.
    text = re.sub(r"^(?:ok|okay)[, ]+(?=(?:change|set|make) )", "", text)
    text = conversational(text)
    interruption = dialogue.boundary(text)
    if interruption:
        if proposal and text in dialogue.SOCIAL:
            state["proposal"] = proposal
        return answer(*interruption)
    if text in {"light", "light meal", "something light", "a light meal"}:
        text = "show me lighter"
    if text in {"a filling meal", "filling meal"}:
        text = "show me filling"
    if text == "ambiguous correction":
        return clarify("Which dish and final quantity should I use?")
    if text == "start over":
        state.pop("total_limit", None)
    if text in {"start over", "forget my picks", "clear suggestions"}:
        return answer("stopped", "I’ve cleared the suggestions. Your cart is unchanged.")
    if not text or text in {"hey", "hi", "hello", "genie"}:
        return clarify("Hi! What would you like to eat?")
    if text == "cancel my order" and approval:
        return answer("stopped", "Checkout stopped. Your cart is unchanged. No earlier order was cancelled.")
    if text in {"stop", "cancel"} and not approval and state.get("order"):
        return clarify("Do you mean the last order in this chat? Say “cancel my order” to cancel it.")
    if text in {"no", "nahi", "stop", "cancel", "नहीं", "hold on", "not yet", "wait",
                "don't place it", "don't place the order", "don't order", "do not order", "abhi nahi"}:
        return answer("stopped", "Checkout stopped. Your cart is unchanged.")
    if re.search(r"\byesterday(?:'s)?\b", text):
        if not re.search(r"\b(?:cheaper|less expensive|for less|lower price)\b", text):
            return clarify("To compare prices, say “yesterday’s order for less”. Which dish did you have?")
        if re.search(r"\b(?:no|without|allergy|allergic|avoid|under|within|veg|jain|spicy|mild|minutes?)\b|₹", text):
            return clarify("Which dish from yesterday should I search for with those restrictions?")
        return await dialogue.yesterday(call, state, await call("view_cart"), matches_for, offer, clarify)
    pair = dialogue.shared_meal(text)
    if pair and not dialogue.simple_pair(text):
        return clarify("I won’t assume you both eat meat. Would two vegetarian portions work with both of your restrictions?")
    amount = dialogue.TOTAL.fullmatch(text)
    if pair or amount:
        cart = await call("view_cart")
        limit = min(int(amount[1]), cart["budget"]) if amount else cart["budget"]
        if amount:
            state["total_limit"] = limit
        request = Search(query="", veg=bool(pair), quantity=2 if pair else 1, budget=limit)
        choices = await matches_for(call, request, limit - cart["total"])
        if not choices:
            return clarify(f"I couldn’t fit that in ₹{limit} including your cart. Would you like to review the cart?")
        choices.sort(key=lambda d: (-d["rating"], d["price"]))
        result = offer(state, request, choices, cart["version"], "local")
        prefix = ("Here’s a vegetarian option for two. " if pair else
                  f"I’ll keep this pick and your cart within ₹{limit}. Twiggy adds no fees in this simulation. ")
        result["reply"] = prefix + result["reply"]
        return result
    text = normalize(spoken_request(text))
    text = followups.SHORTCUTS.get(text, text)
    if re.search(r"\b(?:or|ya)\b", text) and not re.search(r"\b(?:without|no|avoid|allergic|free)\b", text):
        return clarify("Which one would you prefer? I’ll wait before adding anything.")
    if text == "unsupported number":
        return clarify("What whole number of portions and rupee limit should I use?")
    if re.search(r"\bvegan\b", text):
        return clarify("I can filter by your saved diet, veg or Jain. Which specific dish should I search for?")
    if text == "unsupported negation":
        return clarify("I paused that request. Which dish or change do you want?")
    # Carry only the pending catalogue selection across side questions.
    # Checkout consent is always consumed at the start of a turn.
    if text in {"track", "track order", "track my order", "cart", "show cart", "view cart",
                "thanks", "thank you", "how much can i spend", "what's my budget"}:
        if proposal:
            state["proposal"] = proposal
        if meal:
            state["meal"] = meal
        if text in {"thanks", "thank you"}:
            return answer("clarify", "You’re welcome! What else would you like?")
    if text in {"track", "track order", "track my order", "cancel my order", "cancel order"}:
        if not state.get("order"):
            return clarify("I have no order in this chat. Which order do you mean?")
        tool = "cancel_order" if text.startswith("cancel") else "track_order"
        try:
            result = await call(tool, order_id=state["order"])
        except Rejected:
            if tool != "cancel_order":
                raise
            result = await call("track_order", order_id=state["order"])
            if result["status"] not in {"OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"}:
                raise
        replies = {
            "PLACED": "Your order is in. We’re waiting for the restaurant to accept it.",
            "ACCEPTED": "The restaurant accepted your order.",
            "PREPARING": "The kitchen is preparing your food.",
            "OUT_FOR_DELIVERY": "Your order is on its way.",
            "DELIVERED": "Your order has been delivered.",
            "CANCELLED": "Your order has been cancelled.",
        }
        reply = replies[result["status"]]
        if tool == "cancel_order" and result["status"] != "CANCELLED":
            reply += " I can’t cancel it after dispatch."
        return answer("order", reply, order=result)
    if re.search(r"\b(?:cancel|cancle)\b|कैंसिल", text):
        return clarify("Nothing was cancelled. Do you want to stop checkout or cancel a placed order?")

    cart = await call("view_cart")
    items, version = cart["items"], cart["version"]
    if cart.get("profile_diet") in {"veg", "jain", "eggetarian"} and re.fullmatch(r"(?:add|order|show me|find me|i want) (?:a |some )?(?:non[ -]?veg(?:etarian)?(?: food| dishes)?|(?:chicken|mutton|fish|prawn|beef|pork)(?: [a-z]+)?)", text):
        return clarify("Your saved diet does not allow non-vegetarian dishes. Your cart is unchanged. Would you like vegetarian alternatives?")
    edit_request = contextual.quantity_request(text)
    if edit_request is not None and not proposal:
        if len(items) != 1:
            if len(items) > 1 and edit_request > 0:
                state["edit"] = dict(command=f"make it {edit_request}", version=version)
            return clarify("Which cart item should I change? Give its name and quantity.")
        item = items[0]
        count = edit_request
        if count == -1:
            return clarify("How many portions would you like? Please specify the number.")
        if count == -2:
            count = item["quantity"] + 1
        if not 1 <= count <= 99:
            return clarify("Please choose a quantity from 1 to 99.")
        if item["price"] * count > cart["budget"] - cart["total"] + item["line_total"]:
            return clarify("That quantity would go over budget. How many should I use?")
        await call("update_cart", dish_id=item["dish_id"], quantity=count, expected_version=version)
        return await preview(call, state, seal)
    if proposal:
        reference = followups.option_question(text)
        if reference:
            index, text = reference
            if index >= len(proposal["options"]) or proposal["version"] != version:
                return clarify("That option is unavailable. What should I search for?")
            proposal["selected"] = index
        info = followups.details(text, proposal)
        if info:
            if proposal["version"] != version:
                return clarify("Your cart changed. What should I look for now?")
            state["proposal"] = proposal
            return answer("suggestion", info, dish=proposal["options"][proposal.get("selected", 0)],
                          quantity=proposal["request"]["quantity"], options=proposal["options"], source="local")
        choose = re.fullmatch(r"(?:tell me about|show me|what about|select) (?:the )?(first|second|third|1|2|3)(?: one| option)?", text)
        if choose:
            i = followups.ORDINAL[choose[1]]
            if i >= len(proposal["options"]) or proposal["version"] != version:
                return clarify("That option is unavailable. What should I search for?")
            proposal["selected"] = i
            state["proposal"] = proposal
            return answer("suggestion", followups.details("what is its rating", proposal),
                          dish=proposal["options"][i], quantity=proposal["request"]["quantity"],
                          options=proposal["options"], source="local")
        more = re.fullmatch(r"(?:give me|add|i'll take) (one|two|three|four|[1-9]\d?)(?: of (?:those|these|them))?(?: if they fit my budget)?", text)
        if more:
            qty = WORDS.get(more[1]) or int(more[1])
            dish = proposal["options"][proposal.get("selected", 0)]
            limit = min(cart["budget"], proposal["request"].get("budget") or cart["budget"]) - cart["total"]
            if proposal["version"] != version:
                return clarify("Your cart changed. What should I search for?")
            if qty * dish["price"] > limit:
                state["proposal"] = proposal
                return clarify(f'{qty} cost ₹{qty * dish["price"]}. You have ₹{limit} left. How many should I add?')
            proposal["request"]["quantity"] = qty
            text = "add it"
    if not proposal and len(items) == 1 and followups.INFO.fullmatch(text):
        info = followups.details(text, {"options": items, "request": {"quantity": items[0]["quantity"]}})
        return answer("cart", info + " Ask for a fresh preview to check out.", cart=cart)
    if text in {"how much can i spend", "what's my budget"}:
        limit = proposal["request"].get("budget") if proposal and proposal["version"] == version else None
        left = min(limit or cart["budget"], cart["budget"]) - cart["total"]
        return answer("cart", f"You have ₹{max(left, 0)} left within your current limit.", cart=cart)
    if text in {"remind me", "what were my options", "show those again", "what did i pick"}:
        if not proposal or proposal["version"] != version:
            return clarify("I don’t have current picks. What should I look for?")
        state["proposal"] = proposal
        selected = proposal["options"][proposal.get("selected", 0)]
        count = proposal["request"]["quantity"]
        return answer("suggestion", f'Your current pick is {count} × {selected["name"]} for ₹{count * selected["price"]}.',
                      dish=selected, options=proposal["options"], quantity=count, source="local")
    if proposal and text in {"why", "why this", "why this one", "explain this choice"}:
        if proposal["version"] != version:
            return clarify("Your cart changed. What should I look for now?")
        state["proposal"] = proposal
        selected = proposal["options"][proposal.get("selected", 0)]
        query = Search.model_validate(proposal["request"])
        cost = selected["price"] * query.quantity
        left = min(cart["budget"], query.budget or cart["budget"]) - cart["total"] - cost
        reply = (f'{query.quantity} × {selected["name"]} costs ₹{cost}, leaving ₹{left}. '
                 f'Estimated delivery is {selected["eta_minutes"]} min. '
                 f'Spice level is {selected["spice_level"]}/5.')
        if selected.get("rating") is not None:
            reply += f' Rated {selected["rating"]}/5.'
        others = proposal["options"]
        if len(others) > 1:
            cheapest = min(d["price"] for d in others)
            quickest = min(d["eta_minutes"] for d in others)
            premium = (selected["price"] - cheapest) * query.quantity
            extra = selected["eta_minutes"] - quickest
            reply += " Lowest cost among these picks." if not premium else f" ₹{premium} above the cheapest pick."
            reply += " Fastest of these options." if not extra else f" {extra} min slower than the fastest."
        if query.avoid:
            reply += " Excluded by catalogue tags: " + ", ".join(query.avoid) + "."
        return answer("suggestion", reply, dish=selected, quantity=query.quantity,
                      options=proposal["options"], source="local")
    if text in {"show alternatives", "other options", "show other dishes", "kuch aur", "aur options", "aur"}:
        return await alternatives(call, state, retry or proposal, cart)
    if proposal or retry:
        refined = await refine_search(call, state, proposal or retry, text, cart)
        if refined:
            return refined
    ranking = text.removeprefix("add the ")
    if proposal and ranking in followups.RANK:
        options = proposal.get("options", [])
        if options:
            metric, rank = followups.RANK[ranking]
            number = min(range(len(options)), key=lambda n: rank * options[n][metric])
            if not text.startswith("add "):
                if proposal["version"] != version:
                    return clarify("Your cart changed. What should I search for?")
                proposal["selected"] = number
                state["proposal"] = proposal
                return answer("suggestion", f'Option {number + 1}, {options[number]["name"]}, is the {text} pick.',
                              options=options, quantity=proposal["request"]["quantity"], dish=options[number], source="local")
            text = f"add option {number + 1}"
    if not items:
        state.pop("preferences", None)
    elif state.get("preferences"):
        present = {item["dish_id"] for item in items}
        state["preferences"] = {k: v for k, v in state["preferences"].items() if k in present}
    if re.search(r"\b(?:we are|we're|there are|my friends|of us)\b", text) and re.search(
        r"\b(?:allergy|allergic|vegetarians|one has|one is|friends|nonveg)\b", text
    ):
        return clarify("Can everyone share the same restrictions? Try “plan a veg dinner for four under 1200 without peanuts within 40 minutes”.")
    if meal and meal.get("group") and text in {"cheapest", "fastest", "best rated", "make it cheaper"}:
        group = meal["group"]
        spec = ("cheapest" if "cheap" in text else "fastest" if text == "fastest" else "best",
                group["size"], Search.model_validate(group["request"]))
        if meal["args"]["expected_version"] != version:
            return clarify("The cart changed. Please request a new plan.")
    else:
        try:
            spec = planner.parse_group(text)
        except ValueError:
            return clarify("How many people, what shared restrictions and what total budget should I use?")
    if spec:
        mode, size, request = spec
        limit = min(cart["budget"], request.budget or cart["budget"]) - cart["total"]
        options = await matches_for(call, request, limit)
        plan, floor = planner.optimise(options, mode, size, limit)
        if not plan:
            reason = f"{size} portions start at ₹{floor}." if floor else "No eligible mains found."
            return answer("no_match", f"{reason} You have ₹{limit} left. Would you prefer fewer portions?")
        state["meal"], reply = planner.describe(plan, size, mode, limit, request, version)
        return answer("meal", reply, count=size, group=True)
    if text in {"add both", "add all", "add the meal"}:
        if not meal or meal["args"]["expected_version"] != version:
            return clarify("That meal is no longer active. What should I find?")
        if len(meal["args"]["quantities"]) == 1:
            dish_id, quantity = next(iter(meal["args"]["quantities"].items()))
            await call("add_to_cart", dish_id=dish_id, quantity=quantity, expected_version=version,
                       max_total=meal["args"]["max_total"])
        else:
            await call("add_bundle", **meal["args"])
        state.setdefault("preferences", {}).update(meal["preferences"])
        return await preview(call, state, seal)
    try:
        spec = meals.plan(text)
    except ValueError:
        return clarify("Which dishes should I include? Give each dish and quantity separately.")
    if spec is not None:
        result = await meals.propose(spec, cart, lambda request, limit: matches_for(call, request, limit))
        if not result:
            return answer("no_match", "I couldn't fit all the items within your limits. Nothing changed.")
        args, preferences, reply = result
        state["meal"] = dict(args=args, preferences=preferences)
        return answer("meal", reply, count=len(args["quantities"]))
    usual = text in {"my usual", "order my usual", "the usual", "mera usual", "wahi mangao"}
    # Speech cleanup strips polite suffixes such as "for me". Match only
    # complete requests so dish names and allergy filters stay in search.
    if usual or text in {"recommend", "recommend for me", "recommend something",
                          "what should i eat", "suggest", "suggest something", "suggest karo"}:
        if usual and items:
            return clarify("Your cart already has items. Would you like to review it first?")
        data = await call("get_recommendations")
        if state.get("total_limit"):
            data["picks"] = [d for d in data["picks"] if d["price"] <= cart["remaining"]]
            if data.get("usual") and data["usual"]["price"] * data["usual"]["quantity"] > cart["remaining"]:
                return clarify("Your usual would exceed the total. Would you like a cheaper option?")
        if data["version"] != version:
            return clarify("Your cart changed. Can you ask again for fresh picks?")
        if usual:
            if not data["enabled"]:
                return clarify("Order memory is off. Enable it in For you, or tell me which dish to find.")
            pick = data["usual"]
            if not pick:
                return clarify("No eligible usual yet. Which dish should I look for?")
            if text in {"order my usual", "wahi mangao"}:
                await call("add_to_cart", dish_id=pick["dish_id"], quantity=pick["quantity"],
                           expected_version=version)
                return await preview(call, state, seal)
            return offer(state, Search(query=pick["name"], quantity=pick["quantity"]),
                         [pick], version, "memory")
        if not data["picks"]:
            return clarify("No matches within the remaining budget. Would you like to review the cart?")
        result = offer(state, Search(query=""), data["picks"], version, "meal")
        result["reply"] = data["meal"] + " suggestions based on your current preferences."
        return result
    if text in {"cart", "show cart", "view cart"}:
        return answer("cart", f'Cart total ₹{cart["total"]}.', cart=cart)
    if text in {"checkout", "preview", "place order", "place my order"}:
        return await preview(call, state, seal) if items else clarify()
    bounded_edit = re.fullmatch(r"make it (one|two|three|four|[1-9]\d?) (?:under|within|below) ₹?([1-9]\d{0,5})", text)
    if bounded_edit:
        if len(items) != 1:
            return clarify("Which single cart item should I change?")
        item = items[0]
        count = WORDS.get(bounded_edit[1]) or int(bounded_edit[1])
        cap = min(int(bounded_edit[2]), cart["budget"])
        total = item["price"] * count
        if total > cap:
            return clarify(f"{count} portions cost ₹{total}, above ₹{cap}. What quantity should I use?")
        await call("update_cart", dish_id=item["dish_id"], quantity=count,
                   expected_version=version, max_total=cap)
        return await preview(call, state, seal)
    if text in {"one more", "add one more", "add another one", "1 aur", "order 1 aur",
                "one less", "one fewer", "remove one", "1 kam karo"}:
        if proposal or len(items) != 1:
            return clarify("Which dish and final quantity should I use?")
        delta = -1 if text in {"one less", "one fewer", "remove one", "1 kam karo"} else 1
        quantity = items[0]["quantity"] + delta
        if quantity == 0:
            return clarify("That is the last portion. Say “remove it” to empty the cart. What would you like to do?")
        if quantity > 99:
            return clarify("How many portions should I use, up to 99?")
        text = f"make it {quantity}"
    targeted = None if EDIT.fullmatch(text) else followups.cart_edit(text, items)
    if targeted:
        text, line = targeted
        if not line:
            return clarify("Which cart item do you mean? Use its full name or position.")
        if text == "cheaper line":
            prefs = state.get("preferences", {}).get(line["dish_id"], {})
            base = line["name"].split(" (")[0]
            request = Search(query=base, quantity=line["quantity"], **prefs)
            choices = await matches_for(call, request, (line["price"] - 1) * line["quantity"])
            # A cheaper size or restaurant is fine. Never silently change the dish.
            options = [d for d in choices if d["name"].split(" (")[0] == base
                       and d["price"] < line["price"] and d["dish_id"] != line["dish_id"]]
            if not options:
                return clarify(f"I couldn’t find a cheaper {base}. Which other dish would you like?")
            replacement = min(options, key=lambda d: (d["price"], d["eta_minutes"]))
            await call("replace_cart_item", dish_id=line["dish_id"], replacement_id=replacement["dish_id"],
                       expected_version=version)
            state.setdefault("preferences", {})[replacement["dish_id"]] = prefs
            result = await preview(call, state, seal)
            saved = (line["price"] - replacement["price"]) * line["quantity"]
            result["reply"] = f'This saves ₹{saved} with {replacement["name"]}. ' + result["reply"]
            return result
        if text == "keep it":
            await call("keep_cart_item", dish_id=line["dish_id"], expected_version=version)
            return await preview(call, state, seal)
        pending = None
    edit = EDIT.fullmatch(text)
    swap = re.fullmatch(r"(?:swap|replace) (?:the )?(.+?) (?:for|with) (?:something )?less spicy", text)
    target = swap[1] if swap else "it"
    if pending and not edit and not swap and text != "remove it":
        if version != pending["version"]:
            return clarify("Your cart changed. Which edit should I make now?")
        if any(text in i["name"].casefold() for i in items) and len(text) > 1:
            target = text
            text = pending["command"]
            edit = EDIT.fullmatch(text)
            swap = text.startswith(("replace ", "swap "))
    if edit or swap or text == "remove it":
        matches = [i for i in items if target == "it" or target in i["name"].casefold()]
        if targeted:
            matches = [line]
        if len(matches) != 1:
            if len(matches) > 1:
                state["edit"] = dict(command=text, version=version)
                return clarify("Which dish should I change? " + " or ".join(i["name"] for i in matches))
            return clarify("Which dish should I change?")
        item = matches[0]
        args = dict(dish_id=item["dish_id"], expected_version=version)
        if edit:
            amount = edit[1] or edit[2]
            quantity = WORDS.get(amount) or int(amount)
            if not quantity:
                return clarify("Would you like to remove this item?")
            if "line_total" in item and item["price"] * quantity > cart["remaining"] + item["line_total"]:
                return clarify("That quantity would go over budget. How many should I use?")
            await call("update_cart", **args, quantity=quantity)
        elif swap:
            prefs = state.get("preferences", {}).get(item["dish_id"], {})
            request = Search(query="", quantity=item["quantity"], **prefs)
            choices = await matches_for(call, request, cart["remaining"] + item["line_total"],
                                        item["spice_level"] - 1)
            if not choices:
                return clarify("I found no milder match. Which dish should we try?")
            words = set(re.findall(r"[a-z]+", item["name"].casefold())) - {"special", "regular", "large", "combo"}
            def similarity(d):
                shared = words.intersection(re.findall(r"[a-z]+", d["name"].casefold()))
                return (len(shared), -abs(item["price"] - d["price"]), -d["eta_minutes"])
            dish = max(choices, key=similarity)
            await call("replace_cart_item", **args, replacement_id=dish["dish_id"])
            state.setdefault("preferences", {})[dish["dish_id"]] = prefs
        else:
            cart = await call("remove_from_cart", **args)
            if not cart["items"]:
                return answer("cart", "Your cart is empty.", cart=cart)
        return await preview(call, state, seal)

    if proposal and text in {"compare", "compare them", "why these", "why these options"}:
        if proposal["version"] != version:
            return clarify("Your cart changed. Which dish should I look for?")
        state["proposal"] = proposal
        options = proposal["options"]
        count = proposal["request"]["quantity"]
        cheapest = min(options, key=lambda d: d["price"])
        fastest = min(options, key=lambda d: d["eta_minutes"])
        reply = (f'Lowest price: {cheapest["name"]} at ₹{cheapest["price"] * count}. '
                 f'Fastest: {fastest["name"]} in {fastest["eta_minutes"]} min. '
                 'These picks fit your saved diet, allergen filters and remaining budget.')
        selected = options[proposal.get("selected", 0)]
        reply += f' Your current pick is {selected["name"]}.'
        return answer("suggestion", reply, options=options, quantity=count, dish=selected, source="local")
    index = proposal.get("selected", 0) if proposal and text == "add it" else selection(text)
    refine = text in {"something cheaper", "cheaper", "lower price", "show cheaper options"}
    if index is not None or refine:
        if not proposal or proposal["version"] != version:
            return clarify("Those picks are no longer active. What should I search for?")
        request = Search.model_validate(proposal["request"])
        options = proposal.get("options") or [proposal["dish"]]
        if refine:
            reference = options[proposal.get("selected", 0)]
            limit = min(cart["remaining"], (reference["price"] - 1) * request.quantity)
            choices = await matches_for(call, request, limit)
            if not choices:
                state["proposal"] = proposal
                return answer("suggestion", "No cheaper match. Your previous options are still available.",
                              options=options, dish=reference, quantity=request.quantity, source="local")
            return offer(state, request, sorted(choices, key=lambda d: d["price"]), version, "local")
        if index >= len(options):
            return clarify("That option is unavailable. What else should I look for?")
        dish = options[index]
    else:
        try:
            request = local_search(re.sub(r"^(?:show me|recommend|suggest|find me) ", "", text))
        except ValueError:
            return clarify("What quantity and budget should I use?")
        if not request:
            if re.search(r"\b(allergic|allergy|without|avoid|free|no)\b", text):
                return clarify("I can’t verify that restriction from the menu. Which listed allergen should I exclude?")
            return clarify()
        if cart.get("profile_diet") in {"veg", "jain", "eggetarian"} and (request.nonveg or re.match(r"^(?:chicken|mutton|fish|prawn|beef|pork)\\b", request.query)):
            return clarify("Your saved diet does not allow non-vegetarian dishes. I can suggest compatible alternatives instead. Your cart is unchanged.")
        available = min(cart["budget"], request.budget or cart["budget"]) - cart["total"]
        choices = await matches_for(call, request, available)
        read_only = not re.match(r"^(order|get me|add |i want )", text)
        source = "local"
        if text.startswith("order from "):
            choices = [d for d in choices if d["restaurant"].casefold() == request.query.casefold()]
            if not choices:
                result = unavailable(state, request, version, available,
                                     "I couldn’t match that restaurant to an eligible menu in your city.")
                if result.get("can_retry"):
                    state["retry"]["restaurant"] = True
                return result
        if not choices and request.query and available > 0 and request.quantity > 1:
            single = request.model_copy(update={"quantity": 1})
            units = await matches_for(call, single, available)
            if units:
                price = min(d["price"] for d in units)
                return unavailable(state, request, version, available,
                                   f'{request.quantity} portions start at ₹{price * request.quantity}. '
                              f'You have ₹{available} available.')
        # Exact catalogue requests should not turn into an unrelated model suggestion.
        specific = request.query in CRAVINGS or request.query in CUISINES or re.fullmatch(
            r"(?:[a-z]+ )?(?:vada pav|biryani|desserts?|dosa|idli|pizza|burger|paratha|curry|roll|fried rice)",
            request.query,
        )
        if not choices and request.query and available > 0 and not specific:
            usage = {}
            enabled = bool(os.getenv("GROQ_API_KEY"))
            names = []
            if enabled:
                broad = request.model_copy(update={"query": ""})
                eligible = await matches_for(call, broad, available)
                names = sorted({item["name"].split(" (", 1)[0] for item in eligible})
                if not names:
                    return unavailable(state, request, version, available)
            if enabled and emit:
                emit("model_start", {"provider": "groq"})
            parsed = await suggest(message, stream=emit is not None, usage=usage, names=names)
            if enabled:
                if not parsed:
                    usage["outcome"] = "no_valid_tool_call"
                else:
                    label = menu_choice(parsed.query, names)
                    if label:
                        parsed.query = label
                        usage["outcome"] = "menu_match"
                    else:
                        usage["outcome"] = "abstained" if not parsed.query.strip() else "unknown_label"
                        parsed = None
            if enabled and emit:
                emit("model_end", {"provider": "groq", "validated": parsed is not None, "usage": usage})
            if parsed and parsed.query.strip() and set(parsed.avoid) <= TAGS:
                parsed.avoid = sorted(set(parsed.avoid + request.avoid))
                parsed.nonveg = request.nonveg
                parsed.eggetarian |= request.eggetarian
                parsed.veg |= request.veg
                parsed.jain |= request.jain
                if request.mild or request.spicy:
                    parsed.spicy, parsed.mild = request.spicy, request.mild
                parsed.budget = min(parsed.budget or cart["budget"], request.budget or cart["budget"])
                if request.minutes:
                    parsed.minutes = min(request.minutes, parsed.minutes or request.minutes)
                parsed.quick |= request.quick
                parsed.quantity = request.quantity
                request, read_only, source = parsed, True, "groq"
                limit = min(available, request.budget - cart["total"])
                choices = await matches_for(call, request, limit)
                if names:
                    # A restaurant or cuisine name can also match a search. Require the
                    # exact menu base name and re-check the original candidate set.
                    original = {d["dish_id"] for d in eligible}
                    choices = [d for d in choices if d["dish_id"] in original
                               and d["name"].split(" (", 1)[0] == parsed.query
                               and d["price"] * request.quantity <= limit]
        if not choices:
            if items and not specific and not request.avoid and not request.nonveg and not request.veg and not request.jain and not request.eggetarian:
                hint = await contextual.interpret(message, items)
                if hint:
                    return clarify(hint)
            if available > 0 and request.query and specific:
                return unavailable(state, request, version, available,
                                   f'No open restaurant has an eligible “{request.query}” '
                                   f'for {request.quantity} within ₹{available}. Your cart is unchanged.')
            return unavailable(state, request, version, max(0, available))
        if request.query in CRAVINGS:
            result = offer(state, request, choices, version, source)
            result["reply"] = "I’d suggest " + result["reply"]
            return result
        if read_only:
            result = offer(state, request, choices, version, source)
            if source == "groq":
                result["reply"] = "My closest menu match is " + result["reply"]
            return result
        dish = choices[0]
    await call("add_to_cart", dish_id=dish["dish_id"], quantity=request.quantity,
               expected_version=version, max_total=request.budget)
    state.setdefault("preferences", {})[dish["dish_id"]] = request.model_dump(
        include={"avoid", "minutes", "veg", "jain", "nonveg", "eggetarian"})
    return await preview(call, state, seal)
