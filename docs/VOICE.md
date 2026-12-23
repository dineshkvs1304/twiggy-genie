# Voice and hands-free mode

Run the seeded app on localhost or HTTPS. Use a browser with Web Speech recognition.
On the homepage press Speak for one request, or Enable “Hey Genie” to start
a hands-free session. Allow microphone access. Typing works without speech support.
Keep the chat visible. A new page starts with listening off.

## Try it

1. Say “Hey Genie, show me dosa”. Wait for the spoken response.
2. Say “compare them” or “add the cheapest” within 15 seconds of the response.
   After that, prefix the request with “Hey Genie” again.
3. Check the preview and the destination. In hands-free mode say “Hey Genie, yes”
   in one utterance. A plain yes is ignored in this mode. One-shot Speak accepts
   an explicit yes after you tap the microphone. Orders above ₹2,000 need
   another distinct approval. A saved spending limit still applies.
4. Say “Hey Genie, stop listening”, press Stop listening or close the chat.
   Hiding the tab also stops the session. Audio on its own only reads replies.

Saying just “Hey Genie” opens a 15-second command window. During this window and
after replies, nearby speech can be sent as chat. This is not speaker verification.
One-shot Speak sends the first complete result automatically. A typed draft must
be sent or cleared first. An interim transcript never submits. Stopping the mic
cannot retract a message already sent. Recognition pauses during playback.
The recognizer may restart after silent intervals. Repeated rapid failures stop it.

For Romanized Hinglish try “mujhe 300 ke andar veg dosa dikhao”, then “pehla wala”.
The Hindi selector also enables Hindi text and readback for previews, checkout,
cart totals and stopped orders. Other answers may remain in English. The browser
determines supported languages, voices and transcription accuracy.

## Privacy and limits

The browser may send microphone audio to its speech provider while listening,
including while waiting for the wake phrase. The wake phrase is matched on the
returned transcript. This is not an offline or operating-system wake service.
Twiggy receives accepted text and does not record raw audio. If configured, Groq
may receive unmatched text. Use simulated information. The delivery address is
excluded from readback. Avoid using this mode around private conversations.

Run python scripts/check_voice.py with the server running. Playwright simulates
recognition and synthesis events against real chat and MCP services. It checks
permission errors, drafts, stale callbacks, duplicates, wake gating, unprompted
yes, explicit approval, stop and text fallback. Also test a real device before
submission, including whether the microphone hears the speaker output.
