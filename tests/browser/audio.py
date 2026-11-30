"""Intermittent host audio regression; simulated callbacks, not live game capture."""
import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'test-results/audio'


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def copyfile(self, source, outputfile):
        try:
            super().copyfile(source, outputfile)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass  # Closing a page may cancel its final asset request.


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(ROOT / 'dist')))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    results, errors = [], []

    def check(name, passed, **detail):
        results.append(dict(name=name, passed=bool(passed), **detail))
        print(('PASS ' if passed else 'FAIL ') + name, flush=True)
        assert passed, name

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
            page = browser.new_page(viewport={'width': 1280, 'height': 800})
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.add_init_script("""
              localStorage.setItem('deepseek-room.standalone.settings.v1',JSON.stringify({voiceEnabled:false,showChatter:false}));
              window.wallpaperRegisterAudioListener = callback => window.sendAudio = callback;
              window.wallpaperRegisterMediaPlaybackListener = callback => window.sendPlayback = callback;
            """)
            page.goto(f'http://127.0.0.1:{server.server_port}/?test=1', wait_until='networkidle')
            page.wait_for_function('window.__deepseek?.ready')
            # Seed one listening session, then observe the actual DOM throughout
            # repeated silence/packet loss. Checking only the final state misses flicker.
            page.evaluate("""async () => {
              window.pump = async (ms,value) => {
                const end=performance.now()+ms;
                while(performance.now()<end){
                  if(value!==null)sendAudio(Array(128).fill(value));
                  await new Promise(r=>setTimeout(r,33));
                }
              };
              window.seedAudio=setInterval(()=>sendAudio(Array(128).fill(.18)),33);
            }""")
            try:
                page.wait_for_function("__deepseek.music.listening && __deepseek.frame==='listening' && !document.querySelector('#musicPanel').hidden")
                check('sustained audio enters listening before observing interruptions', page.evaluate('__deepseek.music.listening'))
            finally:
                page.evaluate('clearInterval(seedAudio)')
            page.evaluate("""() => {
              window.flips={panel:0,portrait:0,caption:0};
              const watch=(selector,options,key)=>new MutationObserver(records=>flips[key]+=records.length)
                .observe(document.querySelector(selector),options);
              watch('#musicPanel',{attributes:true,attributeFilter:['hidden']},'panel');
              watch('#room',{attributes:true,attributeFilter:['data-listening']},'portrait');
              watch('#captionText',{childList:true,subtree:true,characterData:true},'caption');
            }""")
            for gap in [0, None]:
                page.evaluate("""async gap=>{for(let i=0;i<2;i++){await pump(1300,gap);await pump(700,.18);}}""", gap)
            flips = page.evaluate('flips')
            check('zero audio and missing callbacks do not flash panels, portrait or subtitle', all(v == 0 for v in flips.values()), flips=flips)
            check('subtitle still fades out during intermittent audio', page.locator('#caption').get_attribute('aria-hidden') == 'true')
            page.screenshot(path=str(OUT / 'intermittent.png'))
            page.evaluate('pump(2400,0)')
            check('sustained silence returns both panel and portrait to idle', page.locator('#musicPanel').is_hidden() and not page.evaluate('__deepseek.music.listening'))
            check('silent audio settles motion instead of inventing beats', page.evaluate('Math.abs(__deepseek.music.audio.sway)<.001 && __deepseek.music.audio.bob<.001'))
            page.evaluate('pump(700,.18)')
            check('audio restart does not revive faded subtitle', page.locator('#caption').get_attribute('aria-hidden') == 'true')
            page.evaluate("sendPlayback({state:'paused'})")
            page.wait_for_function('!__deepseek.music.listening')
            check('explicit pause immediately stops listening', not page.evaluate('__deepseek.music.listening'))
            page.locator('#studyButton').click()
            check('direct interaction still announces immediately', page.locator('#caption').get_attribute('aria-hidden') == 'false' and page.evaluate("__deepseek.state.state==='study'"))
            check('no unhandled browser errors', not errors, errors=errors)
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        (OUT / 'results.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
