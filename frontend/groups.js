import { api } from "./api.js";

export function groupControls({
  button,
  esc,
  openView,
  run,
  notify,
  isOpen,
  lines,
}) {
  let draft,
    approval,
    invite,
    choices = [],
    poll,
    search = "";
  const path = () => "groups/" + draft.id;
  function stop() {
    clearInterval(poll);
    approval = null;
  }
  function lobby() {
    openView(
      "groups",
      "Group order",
      `<div class="group-box"><h3>One delivery, separate picks</h3><p>Invite up to 11 friends in your city. Each person can edit their own portions. The host reviews the total and places one simulated order.</p></div><p class="line">The shared list must fit the host’s diet, allergies and budget. Your own restrictions also apply to your portions. Use Delivery preferences first.</p><label>Invitation link<input id="join-link" autocomplete="off" placeholder="Paste your invitation" value="${esc(sessionStorage.pendingInvite || "")}"></label>`,
      button("joinGroup", "Join group") +
        button("createGroup", "Start a group", "", "primary"),
    );
  }
  async function resume() {
    if (sessionStorage.pendingInvite || !sessionStorage.groupId) return lobby();
    try {
      draft = await api("groups/" + sessionStorage.groupId);
      invite = draft.host ? sessionStorage.groupLink : null;
      show();
    } catch (e) {
      lobby();
      throw e;
    }
  }
  async function enter(create) {
    let result;
    if (create) {
      result = await api("groups", "POST");
      invite = location.origin + "/#join=" + result.invite;
    } else {
      const match = document
        .querySelector("#join-link")
        .value.trim()
        .match(/#join=([\w-]{32,80})$/);
      if (!match) throw new Error("Paste the complete group invitation link.");
      result = await api("groups/join", "POST", { invite: match[1] });
      invite = result.host ? location.origin + "/#join=" + match[1] : null;
    }
    draft = result;
    search = "";
    choices = [];
    sessionStorage.groupId = draft.id;
    if (invite) sessionStorage.groupLink = invite;
    else sessionStorage.removeItem("groupLink");
    sessionStorage.removeItem("pendingInvite");
    show();
  }
  function counter(id, qty) {
    return qty
      ? `<div class="step">${button("groupMinus", "−", id, "")}<span>${qty}</span>${button("groupPlus", "+", id, "")}</div>`
      : button("groupPlus", "Add +", id, "on");
  }
  function mine(id) {
    return (
      draft.people.find((p) => p.mine).items.find((i) => i.dish_id === id)
        ?.quantity || 0
    );
  }
  function render() {
    const board = document.querySelector("#group-board");
    board.innerHTML = draft.people
      .map(
        (person) =>
          `<section class="line"><div class="row"><b>${esc(person.label)}${person.mine ? " · You" : ""}</b><b>₹${person.subtotal}</b></div>${person.items.map((i) => `<div class="row portion"><div>${i.quantity} × ${esc(i.name)}<small>₹${i.price} each · ${esc(i.veg_type)} · Allergens: ${esc(i.allergens.join(", ") || "none listed")}</small></div>${person.mine && !draft.ordered ? counter(i.dish_id, i.quantity) : ""}</div>`).join("") || "<small>Choosing food…</small>"}</section>`,
      )
      .join("");
    document.querySelector("#actions").innerHTML =
      `<div class="row"><strong>Group total</strong><strong>₹${draft.total}</strong></div>` +
      (draft.ordered
        ? '<p class="line">Order placed. The host can track it in Orders.</p>'
        : (draft.host && draft.total
            ? button("groupPreview", "Review group order", "", "primary")
            : "") + button("groupFood", "Choose my dishes", "", "outline")) +
      button("groupLobby", "Start or join another group", "", "clear");
  }
  function show() {
    stop();
    openView(
      "groups",
      "Group order",
      `<div class="group-box"><div class="row"><b>${esc(draft.city)}</b><small>${draft.host ? "Host" : "Guest"}</small></div>
 <p>Refreshes every 3 seconds. Closes at ${new Date(draft.expires_at).toLocaleTimeString()} local time.</p>
 ${invite && !draft.ordered ? `<label>Share only with friends<input readonly id="invite" value="${esc(invite)}"></label>${button("copyGroup", "Copy invitation")}` : ""}</div>
 <div id="group-board"></div>`,
    );
    render();
    if (draft.ordered) return;
    const id = draft.id;
    let loading = false;
    poll = setInterval(async () => {
      if (loading || !isOpen() || document.hidden) return;
      loading = true;
      try {
        const data = await api("groups/" + id);
        if (isOpen() && draft.id === id && data.version > draft.version) {
          draft = data;
          render();
          if (draft.ordered) stop();
        }
      } catch (e) {
        if (isOpen()) {
          stop();
          notify(e.message);
        }
      } finally {
        loading = false;
      }
    }, 3000);
  }
  async function food() {
    stop();
    const res = await api("restaurants?limit=20");
    choices = res.restaurants.flatMap((r) =>
      r.matching_dishes.map((d) => ({ ...d, restaurant: r.name })),
    );
    openView(
      "groupFood",
      "Choose my dishes",
      `<input type="search" id="group-search" aria-label="Search group menu" value="${esc(search)}" placeholder="Search dishes or restaurants"><small>Your profile filters apply. Group checks run when adding.</small><div id="group-results"></div>`,
      button("groupBack", "Back to group", "", "primary"),
    );
    const input = document.querySelector("#group-search");
    input.oninput = () => {
      search = input.value;
      draw();
    };
    draw();
  }
  function draw() {
    const words = search.toLowerCase().trim().split(/\s+/);
    const matches = choices.filter((i) =>
      words.every((w) =>
        (i.name + " " + i.restaurant).toLowerCase().includes(w),
      ),
    );
    document.querySelector("#group-results").innerHTML =
      matches
        .map(
          (i) =>
            `<div class="line row"><div><b>${esc(i.name)}</b><small>${esc(i.restaurant)} · ₹${i.price} · ${esc(i.veg_type)}</small><small>Allergens: ${esc(i.allergens.join(", ") || "none listed")}</small></div>${counter(i.dish_id, mine(i.dish_id))}</div>`,
        )
        .join("") || "<p>No dishes match.</p>";
  }
  async function edit(id, by) {
    try {
      draft = await api(path() + "/items", "PUT", {
        version: draft.version,
        dish_id: id,
        quantity: mine(id) + by,
      });
      if (document.querySelector("#group-results")) draw();
      else render();
    } catch (e) {
      await resume();
      throw e;
    }
  }
  async function preview() {
    stop();
    try {
      const p = await api(path() + "/preview", "POST", {
        version: draft.version,
      });
      approval = p.confirmation_id;
      openView(
        "groupPreview",
        "Review group order",
        lines(p) +
          `<p class="line">Deliver to ${esc(p.delivery_address.address)} · ${p.eta_minutes} min</p><p>Simulated delivery. No money is collected.</p>`,
        button(
          "groupConfirm",
          "Yes, place order · ₹" + p.total,
          "",
          "primary",
        ) + button("groupBack", "Go back"),
      );
    } catch (e) {
      await resume();
      throw e;
    }
  }
  async function place(high) {
    if (!approval) return;
    const confirmation_id = approval;
    approval = null;
    const r = await api(path() + "/orders", "POST", {
      version: draft.version,
      confirmation_id,
      acknowledge_high_value: high,
    });
    if (r.status === "HIGH_VALUE_CONFIRMATION_REQUIRED") {
      approval = r.confirmation_id;
      openView(
        "groupHigh",
        "Confirm again",
        "This group order exceeds ₹2,000.",
        button("groupHigh", "Confirm ₹" + r.total, "", "primary") +
          button("groupBack", "Go back"),
      );
    } else await resume();
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(invite);
      notify("Invitation copied.");
    } catch {
      document.querySelector("#invite").select();
      notify("Copy the selected invitation link.");
    }
  }
  return {
    stop,
    commands: {
      groups: resume,
      groupLobby: lobby,
      createGroup: () => enter(true),
      joinGroup: () => enter(false),
      copyGroup: copy,
      groupFood: food,
      groupBack: resume,
      groupPlus: (id) => edit(id, 1),
      groupMinus: (id) => edit(id, -1),
      groupPreview: preview,
      groupConfirm: () => place(false),
      groupHigh: () => place(true),
    },
  };
}
