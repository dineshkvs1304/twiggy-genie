import assert from "node:assert/strict";
import { readStatuses } from "../frontend/tracking.js";

function bytes(...chunks) {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk);
      controller.close();
    },
  });
}
const encode = (text) => new TextEncoder().encode(text);
const frame = (status) =>
  "event: status\ndata: " + JSON.stringify({ status, note: "₹" }) + "\n\n";
const data = encode(
  ": heartbeat\n\n" + frame("PREPARING") + frame("DELIVERED"),
);
for (let offset = 1; offset < data.length; offset++) {
  const seen = [];
  const complete = await readStatuses(
    bytes(data.slice(0, offset), data.slice(offset)),
    (item) => seen.push(item),
  );
  assert.equal(complete, true);
  assert.deepEqual(seen, [
    { status: "PREPARING", note: "₹" },
    { status: "DELIVERED", note: "₹" },
  ]);
}
const seen = [];
assert.equal(
  await readStatuses(
    bytes(
      encode(frame("CANCELLED").replaceAll("\n", "\r\n") + frame("DELIVERED")),
    ),
    (o) => seen.push(o.status),
  ),
  true,
);
assert.deepEqual(seen, ["CANCELLED"]);
assert.equal(
  await readStatuses(
    bytes(encode(frame("PLACED") + "event: status\ndata: {")),
    () => {},
  ),
  false,
);
await assert.rejects(
  readStatuses(bytes(encode("event: status\ndata: x\n\n")), () => {}),
  SyntaxError,
);
await assert.rejects(
  readStatuses(bytes(encode("x".repeat(65537))), () => {}),
  /Oversized/,
);
console.log("TRACKING LOGIC PASSED");
