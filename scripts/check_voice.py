"""Use simulated Web Speech events with the real Genie API and MCP server."""
import os

from playwright.sync_api import expect, sync_playwright

SPEECH = """
window.spoken = [];
class Recognition {
  start() {window.mic=this;window.starts=(window.starts||0)+1;}
  abort() {this.onend?.();}
}
window.SpeechRecognition=Recognition;
window.SpeechSynthesisUtterance=class {constructor(text){this.text=text;}};
Object.defineProperty(window,'speechSynthesis',{value:{
  speak(line){window.spoken.push(line.text);window.line=line;if(!window.hold)line.onend();},
  cancel(){window.interrupted=true;}
}});
window.dictate=(text,final=true)=>{
 const result=[{transcript:text}]; result.isFinal=final;
 window.mic.onresult({results:[result]});
};
"""


def open_chat(page):
    page.goto(os.getenv("TWIGGY_TEST_ORIGIN", "http://127.0.0.1:8000"), timeout=90000)
    expect(page.locator(".card").first).to_be_visible()
    page.click("#ask button")
    expect(page.locator("#listen")).to_be_visible()


def check(page):
    calls = []
    page.on("request", lambda r: calls.append(r.url) if r.url.endswith("/api/genie/stream") else None)
    page.add_init_script(SPEECH)
    open_chat(page)
    draft = page.locator(".chatbar input")
    mic = page.locator("#listen")
    submit = page.locator(".chatbar button")
    page.select_option("#language", "hi-IN")
    mic.click()
    assert page.evaluate("mic.lang") == "hi-IN"
    page.evaluate("dictate('हाँ',false)")
    expect(submit).to_be_disabled()
    expect(page.locator("#speech-status")).to_contain_text("हाँ")
    mic.click()
    page.evaluate("dictate('हाँ')")
    expect(draft).to_have_value("")
    mic.click()
    page.evaluate("mic.onerror({error:'not-allowed'})")
    expect(page.locator("#speech-status")).to_contain_text("permission denied")
    draft.fill("dosa")
    mic.click()
    expect(draft).to_have_value("dosa")
    draft.fill("")
    expect(page.locator("#readback")).to_have_text("Audio off")
    page.click("#wake")
    expect(page.locator("#readback")).to_have_text("Audio off")
    page.click("#wake")
    assert page.evaluate("spoken.length") == 0
    page.click("#readback")
    expect(page.locator("#readback")).to_have_text("Audio on")
    page.select_option("#language", "en-IN")
    assert not calls
    mic.click()
    page.evaluate("dictate('mujhe 300 ke andar veg dosa dikhao');dictate('duplicate')")
    expect(page.locator(".pick").first).to_be_visible()
    assert len(calls) == 1 and page.evaluate("spoken.length") == 1
    mic.click()
    page.evaluate("dictate('pehla wala')")
    expect(page.locator(".decision")).to_be_visible()
    expect(page.locator("#summary")).to_contain_text("Dosa")
    assert "city centre" not in page.evaluate("spoken.join(' ')")
    mic.click()
    page.evaluate("dictate('nahi')")
    expect(page.locator(".bubble").last).to_contain_text("Checkout stopped")
    expect(mic).to_be_enabled()
    mic.click()
    page.click('[data-act="close"]')
    page.evaluate("dictate('yes')")
    assert len(calls) == 3
    page.click('[data-id="wake"]')
    expect(page.locator("#wake")).to_have_text("Stop listening")

    def heard(text):
        before = page.evaluate("starts")
        page.evaluate("text=>dictate(text)", text)
        page.wait_for_function("n=>starts>n", arg=before, timeout=12000)

    heard("order something")
    page.evaluate("dictate('mic band karo')")
    expect(page.locator("#wake")).to_have_text("Hey Genie")
    assert len(calls) == 3
    page.click("#wake")
    heard("Hey Gennie")
    assert len(calls) == 3
    heard("preview")
    expect(page.locator(".decision")).to_be_visible()
    if os.getenv("VOICE_SCREENSHOT"):
        page.locator("#panel").screenshot(path=os.environ["VOICE_SCREENSHOT"])
    heard("yes")
    assert len(calls) == 4
    heard("Hey Genie, yes.")
    expect(page.locator(".bubble").last).to_contain_text("Simulated order placed")
    heard("Hey Geine ,, cancle the order")
    expect(page.locator(".bubble").last).to_contain_text("has been cancelled")
    page.evaluate("window.hold=true")
    heard("Hey Geine ,, order vada pav")
    expect(page.locator(".decision")).to_be_visible()
    expect(page.locator("#summary")).to_contain_text("Vada Pav")
    assert "Shall I place" in page.evaluate("spoken.at(-1)")
    page.evaluate("dictate('yes');dictate('ambient noise');dictate('Hey Genie',false)")
    assert len(calls) == 7
    page.evaluate("window.hold=false")
    heard("Hey Genie, make it two")
    expect(page.locator("#summary")).to_contain_text("2 × Vada Pav")
    assert page.evaluate("window.interrupted")
    heard("cancel the order")
    expect(page.locator(".bubble").last).to_contain_text("Checkout stopped")
    page.click("#wake")
    page.evaluate("dictate('Hey Genie, order fruit custard')")
    assert len(calls) == 9
    assert page.evaluate("document.body.scrollWidth<=innerWidth")


def unsupported(page):
    page.add_init_script("window.SpeechRecognition=window.webkitSpeechRecognition=undefined")
    open_chat(page)
    expect(page.locator("#listen")).to_be_disabled()
    expect(page.locator("#speech-status")).to_contain_text("keyboard dictation")
    field = page.locator(".chatbar input")
    expect(field).to_be_editable()
    field.fill("show me dosa")
    field.press("Enter")
    expect(page.locator(".bubble").last).to_contain_text("Dosa")


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            expect.set_options(timeout=20000)
            check(browser.new_page(viewport={"width": 390, "height": 850}))
            unsupported(browser.new_page(viewport={"width": 320, "height": 700}))
            print("VOICE CHECKS PASSED")
        finally:
            browser.close()
