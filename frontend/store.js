import { track, stopTracking } from "./tracking.js";
import { groupControls } from "./groups.js";
import { localReply, mountVoice, resetVoice, speakReply, voiceBar } from "./voice.js?v=audiooptin1";
import { menuMatches, dishMatches, swapOptions } from "./discovery.js";
import { api, stream, waitForService } from "./api.js?v=325dc206bf";
const $ = (s) => document.querySelector(s);
const esc = (value) =>
  String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const icon = (name) =>
  `<svg class="icon" aria-hidden="true"><use href="/icons.svg#${name}"/></svg>`;
document
  .querySelectorAll("[data-icon]")
  .forEach((i) => (i.outerHTML = icon(i.dataset.icon)));
const button = (act, label, id = "", style = "outline", accessibleName = "") =>
  `<button type="button" class="${style}" data-act="${act}" data-id="${esc(id)}"${accessibleName ? ` aria-label="${esc(accessibleName)}"` : ""}>${label}</button>`;
const panel = $("#panel"),
  content = $("#content"),
  actions = $("#actions");
const hour = Number(new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit", hourCycle: "h23", timeZone: "Asia/Kolkata",
}).format(new Date()));
$("#meal").textContent = hour < 5 ? "supper" : hour < 11 ? "breakfast" :
  hour < 16 ? "lunch" : hour < 19 ? "snacks" : "dinner";

const rail = $("#categories");
const previous = $('[data-id="prev"]'), next = $('[data-id="next"]');
function updateRail() {
  const end = rail.scrollWidth - rail.clientWidth;
  $(".rail-buttons").hidden = end <= 1;
  previous.disabled = rail.scrollLeft <= 1;
  next.disabled = rail.scrollLeft >= end - 1;
}
rail.addEventListener("scroll", updateRail, { passive: true });
new ResizeObserver(updateRail).observe(rail);
const cities = ["Bengaluru", "Hyderabad", "Delhi", "Mumbai", "Chennai", "Pune"];
const photos = {
  "South Indian": [0],
  "North Indian": [1, "extra0", "extra1", "extra2", "extra3"],
  Chinese: [2, "extra4", "extra5", "extra6", "extra7"],
  "Street Food": [3, "extra8", "extra9", "extra10", "extra11"],
  Desserts: [4, "extra12", "extra13", "extra14", "extra15"],
  Biryani: [5],
  Healthy: [6],
  Seafood: [7],
};
const sorts = {
  eta: "Fastest first",
  rating: "Top rated",
  price: "Lowest price",
  distance: "Nearest first",
};
const filters = {
  veg: "Veg only",
  max_price: "₹300 or less",
  max_eta: "Within 30 min",
  min_rating: "4.0+ rating",
  saved: "Saved",
};
const values = {
  veg: true,
  max_price: 300,
  max_eta: 30,
  min_rating: 4,
  saved: true,
};
let user,
  cart,
  menu,
  approval,
  view,
  noticeTimer,
  searchTimer,
  sequence = 0,
  busy = false;
let preferences = { sort: "eta" },
  saved = new Set(),
  restaurants = [],
  messages = [];
function notify(message) {
  if (panel.open) {
    $("#notice").textContent = message;
    return;
  }
  clearTimeout(noticeTimer);
  $("#toast").textContent = message;
  noticeTimer = setTimeout(() => ($("#toast").textContent = ""), 4200);
}
async function run(fn) {
  if (busy) return;
  busy = true;
  // Streamed text may appear before the cart and confirmation state settle.
  const close = panel.querySelector('[data-act="close"]');
  close.disabled = true;
  panel.setAttribute("aria-busy", "true");
  $("#notice").textContent = "";
  try {
    await fn();
  } catch (e) {
    notify(e.message);
  } finally {
    busy = false;
    panel.removeAttribute("aria-busy");
    close.disabled = false;
  }
}
function openView(name, title, html, controls = "") {
  if (name !== "genie") resetVoice();
  stopTracking();
  view = name;
  panel.dataset.view = name;
  $("#title").textContent = title;
  content.innerHTML = html;
  actions.innerHTML = controls;
  $("#notice").textContent = "";
  if (!panel.open) panel.showModal();
  content.scrollTop = 0;
}
panel.onclose = () => {
  if (panel.open) return;
  group.stop();
  resetVoice();
  stopTracking();
  view = null;
  approval = null;
};
panel.oncancel = (e) => {
  if (busy) e.preventDefault();
};
function setCart(data) {
  cart = data;
  $("#count").textContent = cart.item_count;
  const basket = $("#basket");
  basket.hidden = !cart.item_count;
  basket.innerHTML =
    icon("shopping-bag") +
    "View cart · " +
    cart.item_count +
    " · ₹" +
    cart.total;
  if (mode === "dishes" && restaurants.length) renderResults();
}
async function reloadCart() {
  setCart(await api("cart"));
}
const favourites = new Set();
const recent = [];
const storageKey = kind => "twiggy-" + kind + "-" + user.id + "-" + user.city;
function remember(list, name) {
  if (!name) return;
  const next = [name, ...list.filter(x => x !== name)].slice(0, 8);
  list.splice(0, list.length, ...next);
  sessionStorage.setItem(storageKey("history"), JSON.stringify(next));
}
function completeSearch() {
  const choices = new Set(recent);
  for (const r of restaurants) {
    choices.add(r.name);
    for (const d of r.matching_dishes) choices.add(d.name.split(" (")[0]);
  }
  $("#catalogue-tips").replaceChildren(...Array.from(choices, name => new Option(name, name)));
}
function allergyPanel(d) {
  const tags = d.allergens || [];
  const flagged = tags.filter(tag => user.allergens.includes(tag));
  const label = flagged.length ? "Profile conflict" : "Allergen information";
  return '<details class="allergy-card"><summary>' + label + '</summary>' +
    '<p>Listed here · ' + esc(tags.join(", ") || "None listed") + '</p>' +
    '<p>Your exclusions · ' + esc(user.allergens.join(", ") || "None saved") + '</p>' +
    '<small>Cross-contact is unknown. Check with the restaurant for severe allergies.</small></details>';
}
async function start() {
  await waitForService();
  if (sessionStorage.token) {
    try {
      user = await api("profile");
    } catch (error) {
      if (sessionStorage.token) throw error;
      sessionStorage.removeItem("groupId");
      sessionStorage.removeItem("groupLink");
      notify("Your session expired. Sign in again to see your account.");
    }
  }
  if (!sessionStorage.token) {
    const guest = await api("eval/token", "POST", {
      city: "Bengaluru",
      diet: "nonveg",
      budget: 500,
      allergens: [],
    });
    sessionStorage.token = guest.token;
    user = await api("profile");
  }
  $("#city").textContent = user.city;
  $("#identity").textContent = user.email ? "Account" : "Sign in";
  $("#identity").parentElement.setAttribute("aria-label", $("#identity").textContent);
  saved = new Set(JSON.parse(localStorage.getItem("saved-" + user.id) || "[]"));
  recent.length = 0;
  favourites.clear();
  for (const id of JSON.parse(localStorage.getItem(storageKey("dishes")) || "[]")) favourites.add(id);
  recent.push(...JSON.parse(sessionStorage.getItem(storageKey("history")) || "[]"));
  await Promise.all([reloadCart(), search()]);
}
function chips() {
  if (!rail.children.length) {
    rail.innerHTML = Object.entries(photos).map(([name, pictures]) =>
      button("category", '<img alt="" src="/images/' + pictures[0] + '.webp">' + esc(name), name, "category")
    ).join("");
  }
  updateRail();
  for (const tab of rail.children)
    tab.setAttribute("aria-pressed", String(tab.dataset.id === preferences.cuisine));
  $("#filters").innerHTML =
    button("personal", icon("sparkles") + "For you") +
    button("groups", icon("utensils") + "Group order") +
    button("bookmarks", icon("heart") + "My dishes") +
    button(
      "cuisine",
      icon("sliders-horizontal") + esc(preferences.cuisine || "Cuisine"),
    ) +
    Object.entries(filters)
      .map(([key, label]) =>
        button(
          "filter",
          (key === "veg"
            ? icon("leaf")
            : key === "saved"
              ? icon("heart")
              : "") + label,
          key,
          preferences[key] ? "on" : "",
        ),
      )
      .join("") +
    button("genie", icon("sparkles") + "Ask Genie", "", "on");
  for (const chip of document.querySelectorAll('#filters [data-act="filter"]'))
    chip.setAttribute("aria-pressed", String(!!preferences[chip.dataset.id]));
  $("#sortText").textContent = sorts[preferences.sort];
}
async function search() {
  const current = ++sequence;
  chips();
  const { saved: onlySaved, ...params } = preferences;
  const results = $("#results");
  results.setAttribute("aria-busy", "true");
  let res;
  try {
    res = await api(
      "restaurants?" +
        new URLSearchParams({
          ...params,
          query: $("#query").value.trim(),
          limit: 20,
        }),
    );
  } catch (error) {
    if (current !== sequence) return;
    restaurants = [];
    $("#modes").replaceChildren();
    results.innerHTML = `<div class="empty">Couldn’t load restaurants.${button("retry", "Try again")}</div>`;
    throw error;
  } finally {
    if (current === sequence) results.removeAttribute("aria-busy");
  }
  if (current !== sequence) return;
  pageSize = 12;
  restaurants = res.restaurants;
  completeSearch();
  renderResults();
}
function renderResults() {
  const matches = restaurants.filter(
    (r) => !preferences.saved || saved.has(r.restaurant_id),
  );
  $("#heading").textContent = $("#query").value.trim()
    ? "Search results"
    : preferences.saved
      ? "Saved restaurants"
      : "Restaurants near you";
  if (renderListMode(matches)) return;
  const seen = {};
  $("#results").innerHTML =
    matches
      .map((r) => {
        const id = r.restaurant_id,
          list = photos[r.cuisine] || [8],
          index = seen[r.cuisine] || 0;
        seen[r.cuisine] = index + 1;
        const img = list[index % list.length];
        return `<article><button class="card" data-act="menu" data-id="${esc(id)}">
 <span class="photo"><img decoding="async" src="/images/${img}.webp" alt=""><strong>${icon("clock-3")}${r.eta_minutes} min</strong></span>
 <span class="row"><span class="name">${esc(r.name)}</span><b class="rating">★ ${r.rating.toFixed(1)}</b></span>
 <span class="meta"><span>${esc(r.cuisine)}</span><span>${r.distance_km.toFixed(1)} km</span></span>
 <span class="card-price">From ₹${r.min_price} ${icon("arrow-up-right")}</span></button>
 <button class="heart ${saved.has(id) ? "on" : ""}" aria-label="Save ${esc(r.name)}" aria-pressed="${saved.has(id)}" data-act="save" data-id="${esc(id)}">${icon("heart")}</button></article>`;
      })
      .join("") ||
    `<div class="empty">No matches here. Try another dish or change your filters.${button("reset", "Clear filters")}</div>`;
}
$("#query").oninput = () => {
  clearTimeout(searchTimer);
  sequence++;
  searchTimer = setTimeout(() => search().catch((e) => notify(e.message)), 220);
};
$("#query").onkeydown = async (event) => {
  if (event.key !== "Enter" || event.isComposing || !user) return;
  event.preventDefault();
  clearTimeout(searchTimer);
  remember(recent, event.target.value.trim());
  event.target.blur();
  await run(search);
  $(".heading").scrollIntoView({block: "start"});
};
function choose(type, options) {
  openView(
    type,
    type === "sort" ? "Sort restaurants" : "Choose cuisine",
    '<div class="stack">' +
      Object.entries(options)
        .map(([id, label]) =>
          button(
            "choose",
            esc(label),
            id,
            preferences[type] === id ? "on" : "outline",
          ),
        )
        .join("") +
      "</div>",
  );
}
function step({dish_id: id, name}) {
  const n = cart.items.find((i) => i.dish_id === id)?.quantity || 0;
  return n
    ? `<div class="step">${button("minus", "−", id, "", "Decrease " + name)}<span>${n}</span>${button("plus", "+", id, "", "Increase " + name)}</div>`
    : button("plus", "Add +", id, "on", "Add " + name);
}
const cartButton = () =>
  button(
    "cart",
    `View cart · ${cart.item_count} items · ₹${cart.total}`,
    "",
    "primary",
  );
let mode = "restaurants",
  pageSize = 12,
  menuFilter;
function renderListMode(matches) {
  const dishes = dishMatches(matches, preferences.sort);
  $("#modes").innerHTML =
    button(
      "mode",
      "Restaurants · " + matches.length,
      "restaurants",
      mode === "restaurants" ? "selected" : "",
    ) +
    button(
      "mode",
      "Dishes · " + dishes.length,
      "dishes",
      mode === "dishes" ? "selected" : "",
    );
  for (const tab of $("#modes").children)
    tab.setAttribute("aria-pressed", String(tab.dataset.id === mode));
  $("#results").classList.toggle("dish-grid", mode === "dishes");
  if (mode !== "dishes" || !dishes.length) return false;
  $("#results").innerHTML =
    dishes
      .slice(0, pageSize)
      .map(
        (d) => `<article class="dish-tile">
 <small>${esc(d.restaurant)} · ${d.eta_minutes} min</small><h3>${esc(d.name)}</h3>
 ${tags(d)}<div class="row"><b>₹${d.price}</b>${step(d)}</div></article>`,
      )
      .join("") +
    (pageSize < dishes.length
      ? button("more", "Show more dishes", "", "outline more")
      : "");
  return true;
}
function tags(d) {
  return `<div class="details"><span class="diet ${d.veg_type === "veg" ? "green" : ""}">${esc(d.veg_type)}</span>${d.jain_friendly ? " · Jain-friendly" : ""} · ★ ${d.rating} · Spice ${d.spice_level}/5</div><small class="allergens">Listed allergens · ${esc(d.allergens.join(", ") || "None")}</small>`;
}
function showMenu() {
  const r = menu.restaurant;
  openView(
    "menu",
    r.name,
    `<div class="restaurant-strip"><img alt="" src="/images/${(photos[r.cuisine] || [8])[0]}.webp">
    <div><b>${esc(r.cuisine)}</b><small>Menu hours · ${esc(r.open_hours)}</small><small>${menu.dishes.length} dishes match your filters</small></div></div>
    <div class="menu-head"><strong>${esc(r.cuisine)} · ★ ${r.rating}</strong><small>${menu.distance_km?.toFixed(1)} km · ₹${cart.remaining} left</small></div>
 <div id="menu-controls"><input id="find" type="search" placeholder="Find a dish on this menu" aria-label="Search menu" value="${esc(menuFilter.query)}">
 <div class="row"><select id="by" aria-label="Sort dishes"><option value="eta">Fastest</option><option value="price">Cheapest</option><option value="rating">Top rated</option></select>
 ${button("mild", "Mild", "", menuFilter.mild ? "on" : "outline")}${button("affordable", "Fits budget", "", menuFilter.affordable ? "on" : "outline")}</div></div>
 <div id="menu-list"></div>`,
    cartButton(),
  );
  $("#find").oninput = (e) => {
    menuFilter.query = e.target.value;
    drawMenu();
  };
  $("#by").value = menuFilter.sort;
  $("#by").onchange = (e) => {
    menuFilter.sort = e.target.value;
    drawMenu();
  };
  drawMenu();
}
function drawMenu() {
  const dishes = menuMatches(menu.dishes, menuFilter, cart.remaining);
  $("#menu-list").innerHTML =
    `<small>${dishes.length} matches · Active discovery filters apply</small>` +
    (dishes
      .map(
        (d) =>
          `<div class="row line"><div><b>${esc(d.name)}</b>${tags(d)}<strong>₹${d.price} · ${d.eta_minutes} min</strong>
          ${allergyPanel(d)}<button class="save-dish" aria-pressed="${favourites.has(d.dish_id)}" data-act="bookmark" data-id="${esc(d.dish_id)}">${favourites.has(d.dish_id) ? "♥ Saved" : "♡ Save dish"}</button></div>${step(d)}</div>`,
      )
      .join("") ||
      '<p class="empty">No match. Try another search or remove a filter.</p>');
}
let swap;
async function alternatives(id, kind) {
  const item = cart.items.find((i) => i.dish_id === id);
  const data = await api("restaurants/" + item.restaurant_id + "/menu");
  const options = swapOptions(cart, id, data.dishes, kind);
  swap = { id, version: cart.version, options };
  const heading = kind === "save" ? "Lower price" : "Less spicy";
  openView(
    "swap",
    heading,
    `<div class="swap-from">Replacing ${item.quantity} × ${esc(item.name)}<small>₹${item.line_total} · Spice ${item.spice_level}/5 · ${esc(data.restaurant.name)}</small></div>` +
      (options
        .map(
          (d) => `<div class="line"><b>${esc(d.name)}</b>${tags(d)}
 <small>${item.quantity} × ₹${d.price} · ${d.eta_minutes} min</small>
 <div class="row"><div><strong>Cart ₹${d.total}</strong><small>${d.delta < 0 ? "Save ₹" + -d.delta : d.delta ? "Add ₹" + d.delta : "Same total"}</small></div>${button("replace", "Swap", d.dish_id, "on")}</div></div>`,
        )
        .join("") ||
        '<p class="empty">No compatible swaps at this restaurant within your budget.</p>'),
    button("cart", "Back to cart"),
  );
}
async function replace(id) {
  if (view !== "swap" || !swap.options.some((o) => o.dish_id === id)) return;
  try {
    setCart(
      await api("cart/items/" + swap.id + "/replace", "POST", {
        expected_version: swap.version,
        replacement_id: id,
      }),
    );
    showCart();
  } catch (error) {
    await reloadCart();
    showCart();
    throw error;
  }
}
function swapLinks(i) {
  return (
    '<div class="swap-links">' +
    button("cheaper", "Lower price", i.dish_id, "") +
    (i.spice_level > 0 ? button("milder", "Less spicy", i.dish_id, "") : "") +
    "</div>"
  );
}
function lines(data, edit = false) {
  return data.items
    .map(
      (i) =>
        `<div class="row line"><div><b>${esc(i.name)}</b><small>${i.quantity} × ₹${i.price} · ₹${i.line_total}</small>${edit ? swapLinks(i) : ""}</div>${edit ? step(i) : ""}</div>`,
    )
    .join("");
}
function destination(address, minutes) {
  return `<section class="destination">${icon("map-pin")}<div>
    <small>Deliver to</small><strong>${esc(address)}</strong>
    <span>${icon("clock-3")} Estimated arrival in ${minutes} min</span>
  </div></section>`;
}

function showCart() {
  openView(
    "cart",
    "Your cart",
    cart.items.length
      ? destination(user.address || user.city, cart.eta_minutes) + lines(cart, true) +
          `<div class="budget"><div class="row"><b>₹${cart.total} of ₹${cart.budget}</b><span>₹${cart.remaining} left</span></div><progress value="${cart.total}" max="${cart.budget}"></progress><small>Budget for this order</small></div>${button("clear", "Empty cart", "", "clear")}`
      : '<div class="empty">Your cart is empty.</div>',
    cart.items.length
      ? button("preview", "Review order · ₹" + cart.total, "", "primary") +
          button("genie", "Edit with Genie")
      : button("close", "Explore restaurants"),
  );
}
async function edit(id, by) {
  const n = cart.items.find((i) => i.dish_id === id)?.quantity || 0;
  const version = cart.version;
  const path = "cart/items/" + id;
  const scroll = content.scrollTop;
  try {
    if (!n && by > 0)
      setCart(
        await api("cart/items", "POST", {
          dish_id: id,
          expected_version: version,
        }),
      );
    else if (n + by === 0)
      setCart(await api(path + "?expected_version=" + version, "DELETE"));
    else
      setCart(
        await api(path, "PUT", { quantity: n + by, expected_version: version }),
      );
  } catch (error) {
    await reloadCart();
    throw error;
  } finally {
    if (view === "menu") showMenu();
    else if (view === "cart") showCart();
    content.scrollTop = scroll;
  }
}
async function review() {
  const p = await api("orders/preview", "POST");
  approval = p.confirmation_id;
  openView(
    "preview",
    "Review your order",
    destination(p.delivery_address.address, p.eta_minutes) + lines(p) +
      `<div class="row checkout-total"><strong>Total</strong><strong>₹${p.total}</strong></div>
       <p class="simulation">Simulated delivery · No payment collected</p>`,
    button("confirm", "Yes, place order · ₹" + p.total, "", "primary") +
      button("cart", "Back to cart"),
  );
}
async function place() {
  if (!approval) return;
  const body = {
    confirmation_id: approval,
    acknowledge_high_value: view === "high",
  };
  approval = null;
  const result = await api("orders", "POST", body);
  if (result.status === "HIGH_VALUE_CONFIRMATION_REQUIRED") {
    approval = result.confirmation_id;
    openView(
      "high",
      "Confirm high-value order",
      `Your order costs ₹${result.total}, above ₹2,000. Confirm again to proceed.`,
      button("confirm", "Yes, confirm ₹" + result.total, "", "primary") +
        button("cart", "Go back"),
    );
  } else {
    await reloadCart();
    await orders();
  }
}
async function orders() {
  const data = await api("orders");
  openView("orders", "Your orders", data.length ? "" : "No orders yet.");
  let live = 0;
  for (const order of data) {
    const node = document.createElement("section");
    node.className = "delivery";
    content.append(node);
    const receipt = document.createElement("button");
    receipt.className = "save-dish";
    receipt.dataset.act = "receipt";
    receipt.dataset.id = order.order_id;
    receipt.textContent = "Download simulated receipt";
    content.append(receipt);
    track(node, order, { history: true, poll: live >= 2 });
    if (order.remaining_seconds > 0) live++;
  }
}
const select = (name, choices, current) =>
  `<select name="${name}">${choices.map((c) => `<option ${c === current ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>`;
function account(mode) {
  const auth = mode === "login" || mode === "signup";
  const title = {
    profile: "Delivery preferences",
    login: "Sign in",
    signup: "Create account",
  }[mode];
  const fields = auth
    ? `<label>Email<input name="email" required type="email" autocomplete="email"></label><label>Password<input type="password" required name="password" minlength="8" maxlength="128" autocomplete="${mode === "login" ? "current" : "new"}-password"></label>`
    : "";
  openView(
    mode,
    title,
    `<form class="stack" id="account">${fields}${
      mode === "login"
        ? ""
        : `
 <label>Delivery city${select("city", cities, user.city)}</label>
 <label>Address<input name="address" maxlength="300" placeholder="City centre" value="${esc(user.address)}"></label>
 <label>Diet${select("diet", ["veg", "nonveg", "eggetarian", "jain"], user.diet)}</label>
 <label>Budget in ₹<input name="budget" type="number" required min="1" max="100000" value="${user.budget}"></label>
 <label>Allergens, separated by commas<input name="allergens" placeholder="peanut, dairy" value="${esc(user.allergens.join(", "))}"></label>
 <small>Supported tags include peanut, dairy, soy, gluten, shellfish, egg and tree_nut. Check ingredients with the restaurant.</small>`
    }
 <button class="primary">${auth ? title : "Save preferences"}</button>
 ${auth ? button(mode === "login" ? "signup" : "login", mode === "login" ? "Create an account" : "Sign in instead") : user.email ? button("logout", "Sign out") : button("login", "Sign in")}
 <small>${auth ? "Use at least 8 characters for your password. Guest carts stay separate." : "Delivery times use the city centre. Empty the cart before changing your profile."}</small></form>`,
  );
  const form = $("#account");
  if (auth) {
    const password = form.elements.namedItem("password");
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "outline";
    toggle.textContent = "Show password";
    toggle.setAttribute("aria-pressed", "false");
    toggle.onclick = () => {
      password.type = password.type === "password" ? "text" : "password";
      toggle.setAttribute("aria-pressed", String(password.type === "text"));
      toggle.textContent = password.type === "text" ? "Hide password" : "Show password";
    };
    password.parentElement.after(toggle);
    form.elements.namedItem("email").focus();
  }
  if (form.city) form.city.onchange = () => (form.address.value = "");
  form.onsubmit = (e) => {
    e.preventDefault();
    run(async () => {
      const data = Object.fromEntries(new FormData(form));
      if (mode !== "login") {
        data.budget = Number(data.budget);
        data.allergens = data.allergens
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean);
      }
      if (auth) {
        data.email = data.email.trim();
        const submit = form.querySelector(".primary");
        submit.disabled = true;
        submit.textContent = mode === "signup" ? "Creating account…" : "Signing in…";
        let res;
        try {
          res = await api("auth/" + mode, "POST", data);
        } catch (error) {
          submit.disabled = false;
          submit.textContent = title;
          const password = form.elements.namedItem("password");
          password.value = "";
          password.focus();
          throw error;
        }
        sessionStorage.removeItem("groupId");
        sessionStorage.removeItem("groupLink");
        sessionStorage.token = res.token;
        location.reload();
      } else {
        await api("profile", "PUT", data);
        panel.close();
        preferences = { sort: "eta" };
        $("#query").value = "";
        await start();
      }
    });
  };
}
function cartSummary() {
  return cart.items
    .map(
      (item) =>
        `<div class="row"><span>${item.quantity} × ${esc(item.name)}</span><b>₹${item.line_total}</b></div>`,
    )
    .join("");
}
function suggestions(prompts) {
  return (
    '<div class="prompts">' +
    prompts
      .map(([label, value]) => button("answer", esc(label), value, "outline"))
      .join("") +
    "</div>"
  );
}
function activity(events) {
  if (!events?.length) return "";
  return `<details class="activity"><summary>${events.length} steps · View activity</summary>${events.map((t) => `<div class="trace">${esc(t)}</div>`).join("")}</details>`;
}
function picks(result) {
  const cost = Math.min(...result.options.map(d => d.price));
  const eta = Math.min(...result.options.map(d => d.eta_minutes));
  const labels = dish => [
    dish.price === cost && result.options.length > 1 && "Lowest price",
    dish.eta_minutes === eta && result.options.length > 1 && "Fastest",
    dish.rating && "★ " + dish.rating.toFixed(1)
  ].filter(Boolean).join(" · ");
  return (
    result.options
      .map(
        (dish, index) => `<div class="pick">
 <div class="pick-label">${esc(labels(dish))}</div>
 <small>0${index + 1} · ${esc(dish.restaurant)} · ${dish.eta_minutes} min</small>
 <h3>${esc(dish.name)}</h3>${dish.reason ? "<small>" + esc(dish.reason) + "</small>" : ""}${tags(dish)}${allergyPanel(dish)}
 <div class="row"><strong>${result.quantity} × ₹${dish.price}</strong>${button("answer", "Add · ₹" + result.quantity * dish.price, "add option " + (index + 1), "primary")}</div>
 </div>`,
      )
      .join("") + suggestions([["Compare", "compare them"], ["Why this pick?", "why this one"], ["Something cheaper", "something cheaper"], ["Other dishes", "show alternatives"], ["Allergens", "check allergens"]])
  );
}
function responses(result) {
  switch (result.status) {
    case "meal":
      return suggestions([["Add all", "add all"], ...(result.group ? [["Lowest price", "cheapest"], ["Fastest", "fastest"], ["Top rated", "best rated"]] : []), ["Skip", "no"]]);
    case "suggestion":
      return picks(result);
    case "preview":
    case "confirm_again":
      return (
        '<div class="decision">' +
        button(
          "answer",
          result.status === "preview"
            ? "Yes, place order"
            : "Yes, confirm again",
          "yes",
          "primary",
        ) +
        button("answer", "No", "no") +
        "</div>" +
        (result.cart?.items.length === 1
          ? suggestions([
              ["Make it two", "make it two"],
              ["Less spicy", "swap it for something less spicy"],
              ["Remove", "remove it"],
            ])
          : "")
      );
    case "placed":
      return suggestions([["Track order", "track my order"]]);
    case "blocked":
      return suggestions([
        ["Show my cart", "cart"],
        ["Fresh preview", "preview"],
      ]);
    case "no_match":
      return result.can_retry
        ? suggestions([["Show alternatives", "show alternatives"], ["View cart", "cart"]])
        : suggestions([["View cart", "cart"]]);
    case "clarify":
      if (result.reply.includes("cross-contact")) return "";
      if (result.reply.includes("light or a filling"))
        return suggestions([["Something light", "something light"], ["Something filling", "something filling"]]);
      if (result.reply.includes("memory is off"))
        return button("personal", "Review order memory");
      return suggestions([
        ["Show dosa", "show me dosa"],
        ["Find dessert", "show me dessert"],
      ]);
    case "cart":
      return result.cart.items.length
        ? suggestions([["Review order", "preview"]])
        : "";
    default:
      return "";
  }
}
async function forYou(action) {
  const data = action
    ? await api("preferences/memory", "POST", { action })
    : await api("recommendations");
  await reloadCart();
  if (action) messages = [];
  if (data.version !== cart.version)
    throw new Error("Your cart changed. Open For you again.");
  const controls = `<div class="memory">
 <div class="row"><b>Order memory · ${data.enabled ? "On" : "Off"}</b>
 ${button("memory", data.enabled ? "Pause" : "Enable", data.enabled ? "pause" : "enable")}</div>
 <p>Use up to 50 delivered orders for suggestions. Pausing stops this use. Clearing excludes earlier orders, keeping receipts.</p>
 <small>Changing memory resets chat suggestions and pending approvals.</small>
 ${button("forget", "Clear memory", "", "clear")}</div>`;
  const usual = data.usual;
  const favorite = usual
    ? `<div class="usual"><div class="eyebrow">YOUR USUAL</div>
 <h3>${usual.quantity} × ${esc(usual.name)}</h3><small>${esc(usual.restaurant)} · ₹${usual.price * usual.quantity} · ${usual.eta_minutes} min</small>
 ${tags(usual)}${cart.item_count ? "<p>Start with an empty cart to repeat your usual.</p>" : button("answer", "Review my usual", "order my usual", "primary")}</div>`
    : data.enabled
      ? '<p class="line">No eligible usual yet. Check back after delivery.</p>'
      : "";
  const picks = data.picks
    .filter((dish) => !usual || dish.dish_id !== usual.dish_id)
    .map(
      (
        d,
      ) => `<div class="line"><small>${esc(d.reason)} · ${d.eta_minutes} min</small>
 <strong>${esc(d.name)}</strong><small>${esc(d.restaurant)}</small>${tags(d)}
 <div class="row"><b>₹${d.price}</b>${button("pick", "Add to cart", d.dish_id, "on")}</div></div>`,
    )
    .join("");
  openView(
    "personal",
    "For you",
    controls +
      favorite +
      `<h3 class="meal">${esc(data.meal)} · IST</h3>` +
      (picks || "<p>No other matches within the remaining budget.</p>"),
    cartButton(),
  );
}

function chatPanel() {
  const intro = `<div class="welcome"><div class="eyebrow">${icon("sparkles")} GENIE</div><h3>What sounds good?</h3><p>${esc(user.city)} · ${esc(user.diet)} · ₹${cart.remaining} remaining</p><p>${user.allergens.length ? "Excluding " + esc(user.allergens.join(", ")) : "No allergens saved"}</p>
 ${suggestions([
   ["Help me choose", "help me choose"],
   ["For my meal", "recommend for me"],
   ["Build a meal", "build a meal under 400"],
   ["Dinner for two", "plan dinner for two"],
   ["My usual", "my usual"],
   ["Spicy under ₹300", "show me spicy food under 300"],
   ["Dosa", "show me dosa"],
   ["Chinese", "show me Chinese food"],
   ["View cart", "cart"],
 ])}</div>`;
  const latest = messages.findLastIndex((m) => m.result?.order?.order_id);
  const history = messages
    .map(
      (m, index) =>
        activity(m.events) +
        `<div class="bubble ${m.mine ? "mine" : ""}">${esc(m.text)}</div>` +
        (index === latest
          ? '<section class="delivery" id="chat-delivery"></section>'
          : "") +
        (index === messages.length - 1 && m.result && m.version === cart.version
          ? responses(m.result)
          : ""),
    )
    .join("");
  openView(
    "genie",
    "Twiggy Genie",
    "<small>Simulated orders · Unmatched requests may go to Groq. Avoid private details.</small>" +
      (history || intro),
    `<div class="foot"><small>Cart · ${cart.item_count} items · ₹${cart.total}</small>${button("cart", "View cart")}</div>
 <div id="summary">${cartSummary()}</div>${voiceBar}<form class="chatbar"><input aria-label="Message Genie" required maxlength="500" placeholder="Ask for a dish or edit your cart"><button class="primary" aria-label="Send">${icon("send-horizontal")}</button></form>`,
  );
  if (latest >= 0) track($("#chat-delivery"), messages[latest].result.order);
  mountVoice(messages.at(-1)?.mine);
  $(".chatbar").onsubmit = (e) => {
    e.preventDefault();
    if ($(".chatbar input").readOnly) return;
    const text = $(".chatbar input").value.trim();
    if (text) run(() => send(text));
  };
  content.scrollTop = content.scrollHeight;
  $(".chatbar input").focus();
}
async function send(text) {
  messages.push({ mine: true, text });
  chatPanel();
  $(".chatbar button").disabled = true;
  $(".chatbar input").readOnly = true;
  $(".chatbar input").placeholder = "Waiting for Genie…";
  $("#listen").disabled = true;
  const trace = document.createElement("div"),
    reply = document.createElement("div");
  trace.className = "live-steps";
  reply.className = "bubble";
  const progress = document.createElement("div");
  progress.className = "genie-progress";
  progress.setAttribute("role", "status");
  progress.textContent = "Checking your request…";
  content.append(trace, reply, progress);
  content.scrollTop = content.scrollHeight;
  try {
    const result = await stream(text, (event, data) => {
      if (event === "tool_start" || event === "model_start") {
        const line = document.createElement("div");
        line.className = "trace";
        line.textContent =
          event === "model_start"
            ? "Understanding your request"
            : data.tool.replaceAll("_", " ");
        progress.textContent = event === "model_start" ? "Matching your description to the menu…" : "Checking your request…";
        trace.append(line);
      }
      if (event === "tool_end")
        trace.lastChild.textContent +=
          " · " + (data.ok ? "✓" : "blocked") + " " + data.ms + " ms";
      if (event === "model_end")
        trace.lastChild.textContent += data.validated
          ? " · ✓"
          : " · unavailable";
      if (event === "delta") {
        progress.hidden = true;
        reply.textContent += data.text;
      }
      content.scrollTop = content.scrollHeight;
    });
    const spoken = localReply(result);
    let response = spoken;
    if (result.status === "preview")
      response += "\nDeliver to " + result.cart.delivery_address.address;
    const entry = {
      text: response,
      events: Array.from(trace.children, (node) => node.textContent),
    };
    messages.push(entry);
    await reloadCart();
    entry.version = cart.version;
    entry.result = result;
    chatPanel();
    $("#announcement").textContent = spoken;
    speakReply(result);
    const last = content.querySelectorAll(".bubble")[messages.length - 1];
    if (last)
      content.scrollTop = Math.max(0, last.offsetTop - content.offsetTop - 48);
  } catch (error) {
    resetVoice();
    messages.push({
      text: "Chat interrupted. Check your cart and orders before retrying.",
    });
    chatPanel();
    throw error;
  }
}
$("#ask").onsubmit = (e) => {
  e.preventDefault();
  if (!user || !cart) return location.reload();
  const input = $("#ask input");
  run(async () => {
    const text = input.value.trim();
    input.value = "";
    if (text) await send(text);
    else chatPanel();
  });
};
const group = groupControls({
  button,
  esc,
  openView,
  run,
  notify,
  lines,
  isOpen: () => view === "groups" && panel.open && !busy,
});
const commands = {
  ...group.commands,
  browse: () => $(".rail-head").scrollIntoView({block: "start"}),
  find: () => { $("#query").focus(); $("#query").scrollIntoView({block: "center"}); },
  assistant: chatPanel,
  scrollRail: (direction) => rail.scrollBy({
    left: (direction === "prev" ? -1 : 1) * rail.clientWidth * 0.8,
    behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
  }),
  reload: () => location.reload(),
  retry: () => user ? search() : location.reload(),
  personal: () => forYou(),
  memory: (action) => forYou(action),
  forget: () =>
    openView(
      "forget",
      "Clear order memory?",
      "Older purchases will no longer count toward your usual or suggestions. Receipts stay available in Orders.",
      button("memory", "Clear memory", "clear", "primary") +
        button("personal", "Keep memory"),
    ),
  pick: async (id) => {
    try {
      setCart(
        await api("cart/items", "POST", {
          dish_id: id,
          expected_version: cart.version,
        }),
      );
      showCart();
    } catch (error) {
      await forYou();
      throw error;
    }
  },

  close: () => { resetVoice(); panel.close(); },
  mode: (id) => {
    mode = id;
    pageSize = 12;
    renderResults();
  },
  more: () => {
    pageSize += 12;
    renderResults();
  },
  mild: () => {
    menuFilter.mild = !menuFilter.mild;
    showMenu();
  },
  affordable: () => {
    menuFilter.affordable = !menuFilter.affordable;
    showMenu();
  },
  cheaper: (id) => alternatives(id, "save"),
  milder: (id) => alternatives(id, "mild"),
  replace,
  clear: () =>
    openView(
      "clear",
      "Empty cart?",
      "Remove all " + cart.item_count + " items from your cart?",
      button("empty", "Remove all", "", "primary") +
        button("cart", "Keep items"),
    ),
  empty: async () => {
    setCart(await api("cart?expected_version=" + cart.version, "DELETE"));
    showCart();
  },
  menu: async (id) => {
    const group = restaurants.find((r) => r.restaurant_id === id);
    const ids = new Set(group.matching_dishes.map((d) => d.dish_id));
    menuFilter = { query: "", sort: "eta", mild: false, affordable: false };
    menu = await api("restaurants/" + id + "/menu");
    remember(recent, menu.restaurant.name);
    completeSearch();
    menu.dishes = menu.dishes.filter((d) => ids.has(d.dish_id));
    showMenu();
  },
  receipt: async id => {
    const r = await api("orders/" + id);
    const rows = ["Twiggy · Simulated order", r.order_id, r.status, r.created_at, "",
      ...r.items.map(i => i.quantity + " × " + i.name + "  ₹" + i.line_total),
      "", "Total ₹" + r.total, "No payment collected."];
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([rows.join("\n")], {type:"text/plain;charset=utf-8"}));
    a.download = "twiggy-" + r.order_id.slice(0, 8) + ".txt";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  },
  bookmark: id => {
    if (favourites.has(id)) favourites.delete(id);
    else favourites.add(id);
    localStorage.setItem(storageKey("dishes"), JSON.stringify([...favourites]));
    drawMenu();
  },
  bookmarks: () => {
    const rows = restaurants.flatMap(r => r.matching_dishes
      .filter(d => favourites.has(d.dish_id))
      .map(d => '<div class="row line"><div><b>' + esc(d.name) + '</b><small>' +
        esc(r.name) + ' · ₹' + d.price + ' · ' + d.eta_minutes + ' min</small>' +
        allergyPanel(d) + '</div>' + button("menu","View menu",r.restaurant_id,"outline") + '</div>'));
    openView("bookmarks","My dishes", "<small>Available within your current filters</small>" +
      (rows.join("") || '<p>Tap ♡ Save dish on a menu, or clear filters to see more.</p>') +
      (recent.length ? '<h3>Recent searches & restaurants</h3><div class="recent">' +
      recent.map((name, i) => button("recall",esc(name),String(i),"outline")).join("") +
      button("eraseRecent","Clear history","","plain") + '</div>' : ""));
  },
  recall: async index => {
    $("#query").value = recent[Number(index)];
    panel.close();
    await search();
  },
  eraseRecent: () => {
    recent.length = 0;
    sessionStorage.removeItem(storageKey("history"));
    completeSearch();
    commands.bookmarks();
  },
  save: (id) => {
    if (saved.has(id)) saved.delete(id);
    else saved.add(id);
    localStorage.setItem("saved-" + user.id, JSON.stringify([...saved]));
    renderResults();
  },
  filter: (key) => {
    if (preferences[key]) delete preferences[key];
    else preferences[key] = values[key];
    return search();
  },
  sort: () => choose("sort", sorts),
  cuisine: () =>
    choose("cuisine", {
      "": "All cuisines",
      ...Object.fromEntries(Object.keys(photos).map((c) => [c, c])),
    }),
  choose: (id) => {
    preferences[view] = id;
    panel.close();
    return search();
  },
  reset: () => {
    preferences = { sort: "eta" };
    $("#query").value = "";
    return search();
  },
  plus: (id) => edit(id, 1),
  minus: (id) => edit(id, -1),
  cart: async () => {
    await reloadCart();
    showCart();
  },
  preview: review,
  confirm: place,
  orders,
  cancel: async (id) => {
    await api("orders/" + id + "/cancel", "POST", {});
    await orders();
  },
  reorder: async (id) => {
    setCart(await api("orders/" + id + "/reorder", "POST"));
    showCart();
  },
  account: () => account(user.email ? "profile" : "login"),
  profile: () => account("profile"),
  login: () => account("login"),
  signup: () => account("signup"),
  logout: async () => {
    await api("auth/logout", "POST");
    sessionStorage.removeItem("groupId");
    sessionStorage.removeItem("groupLink");
    sessionStorage.removeItem("token");
    location.reload();
  },
  genie: chatPanel,
  microphone: (id) => {
    chatPanel();
    document.getElementById(id).click();
  },
  category: (id) => {
    preferences.cuisine = preferences.cuisine === id ? "" : id;
    $("#query").value = "";
    return search();
  },
  answer: send,
};
document.addEventListener("click", (event) => {
  const b = event.target.closest("[data-act]");
  if (!b) return;
  if ((!user || !cart) && b.dataset.act !== "reload") return location.reload();
  run(() => commands[b.dataset.act](b.dataset.id));
});
for (const element of document.querySelectorAll("main, header"))
  element.inert = true;
function captureInvite() {
  if (!/^#join=[\w-]{32,80}$/.test(location.hash)) return false;
  sessionStorage.pendingInvite = location.href;
  history.replaceState(null, "", location.pathname);
  return true;
}
window.addEventListener("hashchange", () => {
  if (captureInvite()) run(commands.groups);
});
captureInvite();
run(async () => {
  try {
    const waiting = setTimeout(() => {
      const message = $(".loading");
      if (message) message.textContent = "Waking up Twiggy. This first visit can take a moment…";
    }, 4000);
    try { await start(); } finally { clearTimeout(waiting); }
  } catch (error) {
    $("#results").innerHTML = `<div class="empty">${esc(error.message || "We couldn’t connect to Twiggy.")}${button("reload", "Reload storefront")}</div>`;
    throw error;
  }
}).finally(() => {
  if (user && sessionStorage.pendingInvite) run(commands.groups);
  for (const element of document.querySelectorAll("main, header"))
    element.inert = false;
});
