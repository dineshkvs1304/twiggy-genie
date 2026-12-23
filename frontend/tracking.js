// Order streams are read-only. Never retry checkout or cancellation here.
const labels = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Preparing",
  OUT_FOR_DELIVERY: "Out for delivery",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};
const stages = Object.keys(labels).slice(0, 5);
const terminal = (status) => status === "DELIVERED" || status === "CANCELLED";
const stamp = (value) =>
  new Date(value).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
const controllers = new Set();

export function stopTracking() {
  for (const controller of controllers) controller.abort();
  controllers.clear();
}

export async function readStatuses(body, receive) {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) return false;
      pending += value;
      pending = pending.replaceAll("\r\n", "\n");
      let end;
      while ((end = pending.indexOf("\n\n")) !== -1) {
        const lines = pending.slice(0, end).split("\n");
        pending = pending.slice(end + 2);
        if (!lines.some((s) => /^event:\s*status$/.test(s))) continue;
        const payload = lines
          .filter((s) => s.startsWith("data:"))
          .map((s) => s.slice(5))
          .join("\n");
        const progress = JSON.parse(payload);
        receive(progress);
        if (terminal(progress.status)) return true;
      }
      if (pending.length > 65536) throw new Error("Oversized order event");
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

function draw(node, order, history) {
  const { status, order_id: id, total } = order;
  const events = new Map(
    order.timeline?.map((event) => [event.status, event.at]),
  );
  const steps = status === "CANCELLED" ? [...events.keys()] : stages;
  const active = steps.indexOf(status);
  const controls =
    history && terminal(status)
      ? '<button class="outline" data-act="reorder">Add to cart again</button>'
      : history && order.cancellable
        ? '<button class="outline" data-act="cancel">Cancel order</button>'
        : "";
  node.dataset.status = status;
  node.innerHTML = `<div class="row"><small>ORDER · ${id.slice(0, 8).toUpperCase()}</small><b>₹${Number(total)}</b></div>
 <div class="row delivery-title"><h3 role="status">${labels[status]}</h3><span class="eta"></span></div>
 <div class="delivery-meter" aria-hidden="true">${steps.map((_, i) => `<i class="${i <= active ? "passed" : ""}"></i>`).join("")}</div>
 <ol>${steps.map((step, i) => `<li class="${i <= active ? "passed" : ""}"><span>${labels[step]}</span><time>${events.has(step) ? stamp(events.get(step)) : "—"}</time></li>`).join("")}</ol>
 <div class="row"><small>Simulation · ${new Date(order.created_at).toLocaleDateString()}</small><small class="connection"></small></div>${controls}`;
  const button = node.querySelector("button");
  if (button) button.dataset.id = id;
}

// Use at most two long-lived connections per panel. Other active orders use snapshots.
export function track(node, initial, { history = false, poll = false } = {}) {
  const id = initial.order_id;
  if (!/^[0-9a-f-]{36}$/i.test(id)) return;
  const lifetime = new AbortController();
  controllers.add(lifetime);
  const signal = lifetime.signal;
  let deadline,
    ticker,
    retry,
    watchdog,
    request,
    failures = 0;
  function stop() {
    clearTimeout(retry);
    clearTimeout(watchdog);
    clearInterval(ticker);
    request?.abort();
    controllers.delete(lifetime);
  }
  signal.addEventListener("abort", stop, { once: true });
  function connection(text) {
    node.querySelector(".connection").textContent = text;
  }
  function tick() {
    const seconds = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
    node.querySelector(".eta").textContent = seconds
      ? seconds + "s left"
      : "Updating…";
  }
  function accept(order) {
    if (signal.aborted) return;
    if (order.order_id !== id || !Object.hasOwn(labels, order.status))
      throw new Error("Invalid event");
    clearInterval(ticker);
    draw(node, order, history);
    if (terminal(order.status)) {
      connection("Final");
      return;
    }
    if (Number.isFinite(order.remaining_seconds)) {
      deadline = Date.now() + order.remaining_seconds * 1000;
      tick();
      ticker = setInterval(tick, 1000);
    }
  }
  accept(initial);
  if (terminal(initial.status)) {
    stop();
    return;
  }
  connection("Connecting…");
  async function connect() {
    if (signal.aborted) return;
    const snapshot = poll || failures >= 3;
    const token = sessionStorage.token;
    if (!token) {
      connection("Sign in again");
      stop();
      return;
    }
    request = new AbortController();
    function arm() {
      clearTimeout(watchdog);
      watchdog = setTimeout(() => request.abort(), 16000);
    }
    try {
      arm();
      const response = await fetch(
        "/api/orders/" + id + (snapshot ? "/track" : "/events"),
        {
          headers: {
            Authorization: "Bearer " + token,
            Accept: snapshot ? "application/json" : "text/event-stream",
          },
          cache: "no-store",
          signal: request.signal,
        },
      );
      if (signal.aborted) return;
      if ([401, 403, 404].includes(response.status)) {
        node.textContent =
          response.status === 401
            ? "Sign in again to track this order."
            : "Order unavailable.";
        stop();
        return;
      }
      if (!response.ok) throw new Error("Order lookup failed");
      if (snapshot) {
        const order = await response.json();
        if (signal.aborted) return;
        accept(order);
        if (terminal(order.status)) {
          stop();
          return;
        }
        failures = 0;
        connection("Refreshing");
        retry = setTimeout(connect, 4000);
      } else {
        const finished = await readStatuses(response.body, (order) => {
          if (signal.aborted) return;
          accept(order);
          if (!terminal(order.status)) {
            arm();
            connection("Live");
          }
        });
        if (finished) {
          stop();
          return;
        }
        throw new Error("Stream ended early");
      }
    } catch {
      if (signal.aborted) return;
      failures++;
      connection("Reconnecting…");
      retry = setTimeout(
        connect,
        Math.min(8000, 1000 * 2 ** Math.min(failures - 1, 3)),
      );
    } finally {
      clearTimeout(watchdog);
    }
  }
  connect();
}
