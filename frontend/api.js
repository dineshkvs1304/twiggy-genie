export async function request(path, method = "GET", body) {
  const headers = { "Content-Type": "application/json" };
  if (sessionStorage.token)
    headers.Authorization = "Bearer " + sessionStorage.token;
  const options = {
    method,
    headers,
    body: JSON.stringify(body),
    cache: "no-store",
  };
  // A connection can close during a free-host wake. Never replay writes.
  let response;
  for (let attempt = 0; attempt < 3; attempt++) {
    const retry = method === "GET" && attempt < 2;
    try {
      response = await fetch("/api/" + path, options);
      if (!retry || ![502, 503, 504].includes(response.status)) break;
    } catch (error) {
      if (!retry) throw error;
    }
    await new Promise(resolve => setTimeout(resolve, 500 * 2 ** attempt));
  }
  if (response.status === 401 && sessionStorage.token) {
    sessionStorage.removeItem("token");
    throw new Error("Session expired. Reload this page.");
  }
  if (!response.ok) {
    const info = await response.json().catch(() => ({}));
    throw new Error(
      info.error?.replaceAll("_", " ") ||
        (typeof info.detail === "string"
          ? info.detail
          : "Check your entries and try again."),
    );
  }
  return response;
}
export async function api(...args) {
  const r = await request(...args);
  return r.status === 204 ? null : r.json();
}

export async function stream(message, receive) {
  const response = await request("genie/stream", "POST", { message });
  let buffer = "";
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done)
        throw new Error(
          "Stream interrupted. Check your cart and orders before retrying.",
        );
      buffer += value;
      let boundary;
      while ((boundary = buffer.indexOf("\n\n")) >= 0) {
        const frame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        if (frame.startsWith(":")) continue;
        const [event, line] = frame.split("\n");
        const data = JSON.parse(line.slice(6));
        const kind = event.slice(7);
        if (kind === "error") throw new Error(data.message);
        receive(kind, data);
        if (kind === "done") return data;
      }
    }
  } finally {
    reader.releaseLock();
  }
}
