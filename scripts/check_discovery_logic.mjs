import assert from "node:assert/strict";
import {
  menuMatches,
  dishMatches,
  swapOptions,
} from "../frontend/discovery.js";

const old = {
  dish_id: "D0001",
  restaurant_id: "R001",
  name: "Spicy rice",
  quantity: 3,
  price: 120,
  veg_type: "veg",
  spice_level: 4,
  eligible: true,
};
const cart = { items: [old], total: 360, remaining: 40 };
const choice = {
  ...old,
  dish_id: "D0002",
  name: "Lemon rice",
  price: 100,
  spice_level: 1,
};
const options = (changes, mode = "save") =>
  swapOptions(cart, old.dish_id, [{ ...choice, ...changes }], mode);
assert.equal(options({})[0].total, 300);
assert.equal(options({})[0].delta, -60);
assert.equal(options({ price: 133 }, "mild")[0].total, 399);
assert.equal(options({ price: 134 }, "mild").length, 0);
assert.equal(options({ spice_level: 4 }, "mild").length, 0);
for (const changes of [
  { eligible: false },
  { veg_type: "egg" },
  { restaurant_id: "R002" },
  { dish_id: old.dish_id },
  { price: 120 },
]) {
  assert.deepEqual(options(changes), []);
}
assert.deepEqual(
  swapOptions(
    { ...cart, items: [old, { ...choice, quantity: 97 }] },
    old.dish_id,
    [choice],
    "save",
  ),
  [],
);
assert.deepEqual(
  menuMatches([old, choice], { query: "RICE", sort: "price", mild: true }, 40),
  [choice],
);
assert.deepEqual(
  menuMatches([old, choice], { query: "", affordable: true }, 40),
  [],
);
assert.equal(
  dishMatches([{ name: "Cafe", matching_dishes: [old, choice] }], "price")[0]
    .name,
  "Lemon rice",
);
console.log("DISCOVERY LOGIC PASSED");
