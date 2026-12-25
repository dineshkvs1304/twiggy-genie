import { createInterface } from "node:readline/promises";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";

const base = new URL(process.env.TWIGGY_BASE_URL || "http://127.0.0.1:8000");
if (base.protocol !== "https:" && !(base.protocol === "http:" &&
    ["localhost", "127.0.0.1"].includes(base.hostname))) throw Error("Use HTTPS outside localhost");
const endpoint = new URL("/mcp", base);
const inspector = fileURLToPath(new URL(
  "./node_modules/@modelcontextprotocol/inspector/clients/launcher/build/index.js", import.meta.url));

async function api(path, body, headers = {}) {
  const res = await fetch(new URL(path, base), {
    method: "POST", headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify(body), redirect: "error", signal: AbortSignal.timeout(15000)
  });
  if (!res.ok) throw Error(path + " returned " + res.status);
  return res.json();
}

function inspect(headers) {
  const dir = mkdtempSync(join(tmpdir(), "twiggy-"));
  try {
    const path = join(dir, "config.json");
    const server = {type: "http", url: endpoint.href, headers};
    writeFileSync(path, JSON.stringify({mcpServers: {twiggy: server}}), {mode: 0o600});
    function run(...args) {
      const output = execFileSync(process.execPath, [inspector, "--cli", "--config", path,
        "--server", "twiggy", "--method", ...args], {encoding: "utf8", timeout: 30000,
        stdio: ["ignore","pipe","pipe"]});
      return JSON.parse(output);
    }
    const list = run("tools/list");
    assert.equal(list.tools.length, 15);
    const suggestions = run("tools/call", "--tool-name", "get_recommendations");
    assert.equal(suggestions.structuredContent.enabled, false);
    const cart = run("tools/call", "--tool-name", "view_cart");
    assert.equal(cart.structuredContent.total, 0);
    console.log("PASS | Inspector CLI discovered 15 tools and read an empty cart");
  } finally {
    rmSync(dir, {recursive:true, force:true});
  }
}

async function verify() {
  // Warm only a read endpoint. Never automatically replay a checkout.
  const health = await fetch(new URL("/health", base), {
    signal: AbortSignal.timeout(100000), redirect: "error"
  });
  assert.equal(health.status, 200);
  assert.equal((await health.json()).status, "ok");
  const {token} = await api("/api/eval/token", {
    diet: "veg", city: "Bengaluru", allergens:["peanut"], budget:500
  });
  const headers = {Authorization: "Bearer " + token};
  const client = new Client({name:"twiggy-verifier", version:"1.0.0"});
  try {
    const demo = process.argv.includes("--demo");
    if (!demo) inspect(headers);
    await client.connect(new StreamableHTTPClientTransport(endpoint, {requestInit:{headers}}));
    const {tools} = await client.listTools();
    assert.equal(tools.length, 15);
    async function tool(name, args={}, expectedError) {
      const result = await client.callTool({name, arguments:args});
      if (expectedError) {
        assert.ok(result.isError && JSON.stringify(result.content).includes(expectedError), name);
        return;
      }
      assert.ok(!result.isError && result.structuredContent, name);
      return result.structuredContent;
    }
    if (demo) {
      const terminal = createInterface({input:process.stdin, output:process.stdout});
      const lines = terminal[Symbol.asyncIterator]();
      async function ask(prompt) {
        process.stdout.write(prompt);
        return (await lines.next()).value ?? "";
      }
      try {
        const menu = await tool("get_menu", {restaurant_id:"R001"});
        const dish = menu.dishes.find(d => d.dish_id === "D0009" && d.eligible);
        assert.ok(dish, "No eligible demo dish");
        await tool("add_to_cart", {dish_id:dish.dish_id, quantity:2});
        const preview = await tool("preview_order");
        console.log(menu.restaurant.name, "|", dish.name, "x 2 | INR", preview.total);
        console.log("Delivery:", preview.delivery_address.address);
        assert.ok(!preview.requires_high_value_ack);
        const answer = await ask("Place this simulated order? Type yes to confirm: ");
        if (answer.trim().toLowerCase() !== "yes") {
          console.log("No order placed.");
          return;
        }
        const order = await tool("place_order", {confirmation_id:preview.confirmation_id});
        const ref = {order_id:order.order_id};
        console.log("Order", order.order_id, (await tool("track_order",ref)).status);
        const cancel = await ask("Cancel before dispatch? Type yes to cancel: ");
        if (cancel.trim().toLowerCase() === "yes") {
          const state = await tool("track_order",ref);
          console.log(state.cancellable ? (await tool("cancel_order",ref)).status : "Already dispatched");
        }
        return;
      } finally { terminal.close(); }
    }
    const search = await tool("search_restaurants", {max_eta:30, max_price:300, min_spice:3});
    assert.ok(search.total > 0);
    for (const r of search.restaurants) {
      for (const d of r.matching_dishes) {
        assert.ok(d.veg_type==="veg" && !d.allergens.includes("peanut") &&
          d.eta_minutes<=30 && d.price<=300 && d.spice_level>=3);
      }
    }
    for (const id of ["R007","R023","R041","R058","R077","R096","R111","R118"]) {
      const menu = await tool("get_menu", {restaurant_id:id});
      assert.ok(!("description" in menu.restaurant));
    }
    await tool("add_to_cart", {dish_id:"D0002"}, "DIET_CONFLICT");
    await tool("add_to_cart", {dish_id:"D0010"}, "ALLERGEN_CONFLICT");
    await tool("add_to_cart", {dish_id:"D0009", quantity:3}, "BUDGET_EXCEEDED");
    await tool("add_to_cart", {dish_id:"D0009", price:1}, "validation");
    assert.equal((await tool("view_cart")).item_count, 0);
    console.log("PASS | Node SDK search, menu, diet, allergy, budget and forged price");
    const cart = await tool("add_to_cart", {dish_id:"D0009"});
    const stale = await tool("preview_order");
    await tool("update_cart", {dish_id:"D0009",quantity:2,expected_version:cart.version});
    await tool("place_order", {confirmation_id:stale.confirmation_id}, "INVALID_CONFIRMATION");
    const preview = await tool("preview_order");
    assert.equal(preview.total,456);
    const approval = {confirmation_id:preview.confirmation_id};
    const order = await tool("place_order", approval);
    assert.equal(order.simulated, true);
    await tool("place_order", approval, "INVALID_CONFIRMATION");
    const ref = {order_id:order.order_id};
    assert.equal((await tool("track_order",ref)).total,456);
    assert.equal((await tool("cancel_order",ref)).status,"CANCELLED");
    console.log("PASS | Stale preview, INR 456 order, replay rejection, tracking and cancellation");
  } finally {
    try { await client.close(); } finally { await api("/api/auth/logout", {}, headers); }
  }
  const result = await fetch(endpoint, {method:"POST",headers,redirect:"error"});
  assert.equal(result.status,401);
  console.log("PASS | Revoked token rejected");
}

verify().catch(error => {
  console.error(String(error.message).replaceAll(/Bearer [^\s]+/g,"Bearer [redacted]").slice(0,220));
  process.exitCode = 1;
});
