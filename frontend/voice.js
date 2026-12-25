const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const canSpeak = !!(window.speechSynthesis && window.SpeechSynthesisUtterance);
let locale = "en-IN",
  enabled = false,
  active = null,
  speech = null,
  timer;
const mic = `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0014 0v-2M12 19v3M9 22h6"/></svg>`;
export const voiceBar = `<div class="voice-controls">
<button type="button" id="listen">${mic}<span>Speak</span></button>
<select id="language" aria-label="Dictation language"><option value="en-IN">English IN</option><option value="hi-IN">हिन्दी IN</option></select>
<button type="button" id="readback" aria-pressed="false">Audio off</button><button type="button" id="wake" aria-pressed="false">Hey Genie</button></div>
<div id="listening" hidden aria-hidden="true"><span>Mic on</span><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>
<div id="speech-status" role="status" aria-live="polite"></div>`;
const errors = {
  "not-allowed":
    "Microphone permission denied. Allow it in site settings or type below.",
  "service-not-allowed": "Speech service blocked. Type your request instead.",
  "audio-capture": "No microphone available. Check your input device.",
  network: "Speech service unavailable. Check your connection or type below.",
  "no-speech": "No speech detected. Try again or type below.",
  "language-not-supported": "Try another dictation language or type below.",
};
function status(text) {
  const node = document.querySelector("#speech-status");
  if (node) node.textContent = text;
}
let interruptMic;
function endInterrupts() {
  const rec = interruptMic;
  interruptMic = null;
  try { rec?.abort(); } catch {}
}
function stopAudio() {
  endInterrupts();
  if (speech) {
    speech = null;
    window.speechSynthesis.cancel();
  }
}
const supported = window.isSecureContext && !!Recognition;
const wake = /^(?:hey|hi|hello|हे|हाय)[\s,]+(?:genie|geine|gennie|geni|jeannie|jini|जीनी|जिनी|जिन्नी)(?=$|[\s,!.?।])/iu;
const consent = /^(?:yes|haan|ha|हाँ|हां)[.!।]*$/i;
let handsFree = false, followUntil = 0, restart, failures = 0;

function render() {
  const listen = document.querySelector("#listen");
  if (!listen) return;
  const hot = document.querySelector("#wake");
  hot.setAttribute("aria-pressed", String(handsFree));
  hot.textContent = handsFree ? "Stop listening" : "Hey Genie";
  document.querySelector("#listening").hidden = !active;
  const single = !!active && !handsFree;
  listen.querySelector("span").textContent = single ? "Stop" : "Speak";
  listen.classList.toggle("recording", single);
  listen.disabled = !supported || (handsFree && !speech);
  if (speech && supported) listen.querySelector("span").textContent = "Interrupt";
  hot.disabled = !supported || single;
  document.querySelector("#language").disabled = !supported || single || handsFree;
  document.querySelector(".chatbar input").readOnly = single;
  document.querySelector(".chatbar button").disabled = single;
  const read = document.querySelector("#readback");
  read.textContent = enabled ? "Audio on" : "Audio off";
  read.setAttribute("aria-pressed", String(enabled));
  read.disabled = !canSpeak;
}
function pause() {
  clearTimeout(timer);
  clearTimeout(restart);
  const previous = active;
  active = null;
  try { previous?.abort(); } catch {}
  stopAudio();
}
export function resetVoice() {
  handsFree = false;
  followUntil = 0;
  pause();
  render();
  status("Microphone off.");
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) resetVoice();
});
window.addEventListener("pagehide", resetVoice);

function resume(delay = 350) {
  clearTimeout(restart);
  if (handsFree && !document.hidden && !speech)
    restart = setTimeout(() => {
      if (handsFree && !speech && !active) listen();
    }, delay);
}
function listen() {
  const input = document.querySelector(".chatbar input");
  if (!input || document.hidden || !supported) return;
  if (input.value.trim()) {
    resetVoice();
    status("Send or clear your typed draft before speaking.");
    return;
  }
  pause();
  let rec;
  try { rec = new Recognition(); }
  catch { resetVoice(); status("Voice unavailable. Type below."); return; }
  rec.lang = locale;
  rec.continuous = false;
  rec.interimResults = true;
  rec.maxAlternatives = 1;
  active = rec;
  render();
  const waiting = handsFree && Date.now() >= followUntil;
  status(waiting ? 'Mic on · Say “Hey Genie” and your request.' :
    handsFree ? 'Listening · Say “Hey Genie, yes” to confirm.' : "Listening… Final speech sends automatically.");
  const started = Date.now();
  function idle() {
    if (active !== rec) return;
    pause();
    render();
    if (!handsFree) return status(errors["no-speech"]);
    failures = Date.now() - started < 800 ? failures + 1 : 0;
    if (failures >= 3) {
      resetVoice();
      status("Microphone stopped. Tap Hey Genie to retry.");
    } else resume(650);
  }
  rec.onend = idle;
  rec.onerror = (e) => {
    if (active !== rec) return;
    if (e.error === "no-speech") return idle();
    resetVoice();
    status(errors[e.error] || "Speech stopped. Please try again.");
    input.focus();
  };
  rec.onresult = (e) => {
    if (active !== rec || document.hidden || !input.closest("dialog[open]")) return;
    const parts = Array.from(e.results);
    if (!parts.length) return;
    if (!parts.every(r => r.isFinal)) {
      const draft = parts.map(r => r[0].transcript.trim()).join(" ").trim();
      if (draft && (!handsFree || Date.now() < followUntil || wake.test(draft)))
        status("Hearing “" + draft.slice(0, 160) + "”");
      return;
    }
    let text = parts.map(r => r[0].transcript.trim()).join(" ").trim();
    failures = 0;
    const called = wake.test(text);
    if (called) text = text.replace(wake, "").replace(/^[\s,!.?।]+/u, "");
    pause();
    render();
    if (handsFree) {
      if (/^(?:stop listening|mic off|turn off the mic|mic band karo|माइक बंद करो)[.!।]*$/i.test(text))
        return resetVoice();
      if (called && !text) {
        followUntil = Date.now() + 15000;
        status("I'm listening. What would you like?");
        return resume();
      }
      if (!called && (Date.now() >= followUntil || consent.test(text))) {
        status('Say “Hey Genie, yes” to approve, or “Hey Genie” with your request.');
        return resume();
      }
    }
    if (!text || text.length > input.maxLength || input.value.trim()) {
      resetVoice();
      return status("No message sent. Clear any draft and try again.");
    }
    input.value = text;
    input.form.requestSubmit();
  };
  timer = setTimeout(idle, 30000);
  try { rec.start(); } catch {
    resetVoice();
    status("Unable to start the microphone. Type instead.");
  }
}

export function mountVoice(pending = false) {
  pause();
  render();
  const lang = document.querySelector("#language");
  lang.value = locale;
  lang.onchange = () => { locale = lang.value; };
  const read = document.querySelector("#readback");
  const hot = document.querySelector("#wake");
  const micButton = document.querySelector("#listen");
  if (pending) {
    document.querySelector(".chatbar input").disabled = true;
    for (const control of [micButton, hot, read, lang]) control.disabled = true;
    status("Thinking… Microphone paused while Genie replies.");
    return;
  }
  status(!supported ? "Type below or use keyboard dictation, then tap Send. On Windows, press Win + H." :
    "Speech auto-sends. Your browser may process audio online.");
  read.onclick = () => {
    enabled = !enabled;
    if (!enabled && speech) { stopAudio(); resume(); }
    render();
  };
  hot.onclick = () => {
    if (handsFree) return resetVoice();
    handsFree = true;
    failures = 0;
    enabled = canSpeak;
    listen();
  };
  micButton.onclick = () => {
    if (speech) followUntil = Date.now() + 15000;
    if (active) resetVoice();
    else listen();
  };
  document.querySelector(".chatbar input").oninput = () => {
    if (handsFree) resetVoice();
  };
}
export function localReply(result) {
  if (locale !== "hi-IN") return result.reply;
  if (result.status === "preview") {
    const lines = result.cart.items.map(i => i.quantity + " × " + i.name).join(", ");
    return lines + " · ₹" + result.cart.total + " · " + result.cart.eta_minutes +
      " मिनट। क्या यह सिम्युलेटेड ऑर्डर करें? हाँ या नहीं कहें।";
  }
  if (result.status === "confirm_again")
    return result.reply.split(" ")[0] + " का बिल ₹2,000 से ज़्यादा है। दोबारा हाँ कहें या नहीं कहकर रोकें।";
  if (result.status === "placed") return "सिम्युलेटेड ऑर्डर हो गया। कुल ₹" + result.order.total + "।";
  if (result.status === "stopped") return "ऑर्डर रोक दिया गया है। कार्ट में बदलाव नहीं हुआ।";
  if (result.status === "cart") return "कार्ट का कुल ₹" + result.cart.total + "।";
  return result.reply;
}
// During playback only listen for the wake phrase. Never submit an echo or
// approval from this recognizer. Normal dictation resumes on a fresh mic.
function allowInterruption(line) {
  if (!handsFree || !supported || speech !== line) return;
  status('Say “Hey Genie” to interrupt, or tap Interrupt.');
  try {
    const rec = new Recognition();
    interruptMic = rec;
    rec.lang = locale;
    rec.continuous = true;
    rec.interimResults = false;
    rec.onresult = event => {
      if (rec !== interruptMic || speech !== line || document.hidden) return;
      const result = event.results[event.results.length - 1];
      const words = result?.[0]?.transcript.trim() || "";
      if (!result?.isFinal || !wake.test(words)) return;
      const command = words.replace(wake, "").replace(/^[\s,!.?।]+|[\s,!.?।]+$/gu, "");
      if (/^(stop listening|mic off|mic band karo)$/i.test(command)) return resetVoice();
      // Only unambiguous final quantity edits can be sent in the same breath.
      const edit = /^(?:actually[, ]+)?make (?:it|that) (?:one|two|three|four|[1-9]\d?)$/i;
      const input = document.querySelector("dialog[open] .chatbar input");
      if (!input || input.value.trim()) return resetVoice();
      pause();
      render();
      followUntil = Date.now() + 15000;
      if (edit.test(command)) {
        input.value = command;
        input.form.requestSubmit();
      } else {
        status("I’m listening. Say your change now.");
        resume(200);
      }
    };
    rec.onerror = rec.onend = () => {
      if (interruptMic !== rec) return;
      interruptMic = null;
      status("Tap Interrupt to speak while Genie is talking.");
    };
    rec.start();
  } catch {
    endInterrupts();
    status("Tap Interrupt to speak while Genie is talking.");
  }
}

function spokenText(result) {
  if (locale === "hi-IN") return localReply(result);
  if (result.status === "preview") {
    const cart = result.cart;
    const items = cart.items.map(i => i.quantity + " " + i.name).join(", ");
    return "I’ve got " + items + " for ₹" + cart.total + ". Delivery should take about " +
      cart.eta_minutes + " minutes. Shall I place this simulated order?";
  }
  if (result.status === "suggestion" && result.dish && result.reply.includes("Reply “add it”")) {
    const n = result.quantity || 1;
    return "How about " + n + " " + result.dish.name + " for ₹" + (n * result.dish.price) +
      "? Say add it, or tell me what to change.";
  }
  if (result.status === "placed") return "Your simulated order is in. The total is ₹" + result.order.total + ".";
  return result.reply.replaceAll(" × ", " times ").replaceAll(" · ", ". ");
}

export function speakReply(result) {
  const text = spokenText(result);
  const approval = ["preview", "confirm_again"].includes(result.status);
  if (document.hidden) return;
  function next() {
    followUntil = handsFree ? Date.now() + 15000 : 0;
    resume(600);
  }
  if (!enabled || !canSpeak || !text) return next();
  try {
    const prompt = handsFree && approval ? " Use the wake word before confirming." : "";
    const line = new SpeechSynthesisUtterance(text.replace(/₹([\d,]+)/g, "$1 rupees") + prompt);
    line.lang = /[\u0900-\u097f]/.test(text) ? "hi-IN" : "en-IN";
    speech = line;
    line.onend = line.onerror = () => {
      if (speech !== line) return;
      endInterrupts();
      speech = null;
      render();
      clearTimeout(timer);
      status(handsFree ? "Listening will resume…" : "Ready to listen.");
      next();
    };
    timer = setTimeout(() => {
      if (speech === line) { resetVoice(); status("Audio timed out. Microphone off."); }
    }, 45000);
    render();
    status("Speaking… Tap Interrupt to make a change.");
    window.speechSynthesis.speak(line);
    allowInterruption(line);
  } catch {
    resetVoice();
    status("Audio unavailable. Microphone off.");
  }
}
