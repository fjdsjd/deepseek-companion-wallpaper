"""Idle surprise integration, using test-only time advancement and real pointer input."""
import argparse
import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'test-results' / 'idle-easter-egg'


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def copyfile(self, source, outputfile):
        try:
            super().copyfile(source, outputfile)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--build', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(args.build.resolve())))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    results = []

    def check(name, passed):
        results.append(dict(name=name, passed=bool(passed)))
        print(('PASS ' if passed else 'FAIL ') + name, flush=True)
        assert passed, name

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
            for mode in ['webgl', 'fallback']:
                page = browser.new_page(viewport={'width':1280,'height':800})
                errors, requests = [], []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.on('request', lambda r: requests.append(r.url))
                page.add_init_script("""
                  localStorage.setItem('deepseek-room.standalone.settings.v1', JSON.stringify({idleEasterEggEnabled:true,idleEasterEggPreferenceVersion:1,idleEasterEggChance:100,voiceEnabled:false,showChatter:false,motion:0,mouseTracking:false}));
                  window.wallpaperRegisterAudioListener=cb=>window.sendAudio=cb;
                """)
                if mode == 'fallback':
                    page.add_init_script("const get=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(type,...args){return type==='webgl'?null:get.call(this,type,...args)};")
                else:
                    page.add_init_script("const get=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(type,options){return get.call(this,type,type==='webgl'?{...options,preserveDrawingBuffer:true}:options)};")
                page.goto(f'http://127.0.0.1:{server.server_port}/?test=1', wait_until='networkidle')
                page.wait_for_function('__deepseek?.ready && __deepseek.idleEasterEgg.nextInMs !== null')
                check(mode + ': surprise is not downloaded at startup', not any('idle_moss.png' in url for url in requests))
                if mode == 'webgl':
                    page.evaluate("""() => {
                      window.readAvatar=()=>{const c=document.querySelector('#avatar'),gl=c.getContext('webgl'),pixels=new Uint8Array(c.width*c.height*4);gl.readPixels(0,0,c.width,c.height,gl.RGBA,gl.UNSIGNED_BYTE,pixels);return pixels;};
                      window.basePixels=readAvatar();
                    }""")

                def trigger():
                    page.wait_for_function('__deepseek.idleEasterEgg.nextInMs !== null')
                    page.evaluate('__deepseek.advance(__deepseek.idleEasterEgg.nextInMs+1)')
                    page.wait_for_function("__deepseek.frame==='idle_moss'")

                trigger()
                page.wait_for_timeout(400)
                check(mode + ': calm idle shows the surprise with original idle base', page.evaluate("__deepseek.renderParams.portrait.base==='idle' && __deepseek.renderParams.portrait.face==='idle_moss' && __deepseek.renderParams.portrait.kind===1"))
                page.screenshot(path=str(OUT / (mode + '-surprise.png')))
                if mode == 'webgl':
                    pixels = page.evaluate("""() => {
                      const after=readAvatar(),c=document.querySelector('#avatar');let alphaChanged=0,bodyChanged=0,redBefore=0,redAfter=0;
                      for(let i=0;i<after.length;i+=4){const x=(i/4%c.width)/c.width,y=1-Math.floor(i/4/c.width)/c.height;
                        if(basePixels[i+3]!==after[i+3])alphaChanged++;
                        if(!(x>.35&&x<.69&&y>.36&&y<.51)&&after.slice(i,i+3).some((v,j)=>v!==basePixels[i+j]))bodyChanged++;
                        if(x>.54&&x<.68&&y>.37&&y<.49){
                          if(basePixels[i]>120&&basePixels[i]>basePixels[i+1]*1.5&&basePixels[i]>basePixels[i+2]*1.4)redBefore++;
                          if(after[i]>120&&after[i]>after[i+1]*1.5&&after[i]>after[i+2]*1.4)redAfter++;
                        }
                      }return {alphaChanged,bodyChanged,redBefore,redAfter};
                    }""")
                    (OUT/'pixels.json').write_text(json.dumps(pixels,indent=2),encoding='utf-8')
                    check('webgl: body and silhouette remain pixel-identical', pixels['alphaChanged']==0 and pixels['bodyChanged']==0)
                    check('webgl: mechanical eye appears red', pixels['redAfter']>pixels['redBefore']+20)
                if mode == 'fallback':
                    check('fallback: only the eye overlay is visible', page.locator('#fallback').get_attribute('src').endswith('/idle.png') and page.locator('#faceFallback').get_attribute('src').endswith('/idle_moss.png') and page.locator('#faceFallback').is_visible())
                page.evaluate('wallpaperPropertyListener.setPaused(true)')
                remaining = page.evaluate('__deepseek.idleEasterEgg.remainingMs')
                page.wait_for_timeout(400)
                check(mode + ': host pause freezes surprise duration', page.evaluate('__deepseek.idleEasterEgg.remainingMs') == remaining)
                page.evaluate('wallpaperPropertyListener.setPaused(false)')
                page.evaluate('__deepseek.advance(__deepseek.idleEasterEgg.remainingMs+1)')
                page.wait_for_function("!__deepseek.idleEasterEgg.active && ['idle','blink'].includes(__deepseek.frame)")
                check(mode + ': surprise expires back to normal idle', page.evaluate('__deepseek.idleEasterEgg.nextInMs>=179000'))

                for kind, x, y in [('head',.51,.20),('cheek',.39,.51)]:
                    trigger()
                    rect = page.locator('#character').bounding_box()
                    px, py = rect['x']+rect['width']*x, rect['y']+rect['height']*y
                    page.mouse.move(px,py)
                    page.mouse.down()
                    page.mouse.move(px+25,py+5,steps=5)
                    page.wait_for_function("!__deepseek.idleEasterEgg.active && __deepseek.frame!=='idle_moss'")
                    check(mode + ': ' + kind + ' touch interrupts surprise', page.evaluate("['petting','pinching'].includes(__deepseek.state.state)"))
                    page.mouse.up()
                    page.evaluate('__deepseek.advance(7000)')

                trigger()
                page.locator('#studyButton').click()
                page.wait_for_function("!__deepseek.idleEasterEgg.active && __deepseek.frame==='study'")
                check(mode + ': study takes priority', page.evaluate("__deepseek.state.state==='study'"))
                page.locator('#studyButton').click()
                trigger()
                page.evaluate('window.audioPump=setInterval(()=>sendAudio(Array(128).fill(.18)),33)')
                page.wait_for_function("__deepseek.music.listening && __deepseek.frame==='listening' && !__deepseek.idleEasterEgg.active")
                check(mode + ': music takes priority', True)
                page.evaluate('clearInterval(audioPump)')
                check(mode + ': no unhandled errors', not errors)
                page.close()
            page = browser.new_page()
            page.add_init_script("localStorage.setItem('deepseek-room.standalone.settings.v1',JSON.stringify({idleEasterEggEnabled:true,idleEasterEggPreferenceVersion:1,idleEasterEggChance:100,voiceEnabled:false,motion:0}));")
            page.route('**/idle_moss.png', lambda route: route.abort())
            page.goto(f'http://127.0.0.1:{server.server_port}/?test=1',wait_until='networkidle')
            page.wait_for_function('__deepseek?.ready && __deepseek.idleEasterEgg.nextInMs!==null')
            page.evaluate('__deepseek.advance(__deepseek.idleEasterEgg.nextInMs+1)')
            page.wait_for_function('__deepseek.idleEasterEgg.active')
            page.wait_for_timeout(500)
            check('missing optional image keeps normal portrait visible', page.evaluate("__deepseek.ready && __deepseek.frame==='idle'"))
            page.evaluate('__deepseek.advance(10000)')
            page.wait_for_function('!__deepseek.idleEasterEgg.active')
            page.close()
            page = browser.new_page()
            page.add_init_script("if(!localStorage.getItem('deepseek-room.standalone.settings.v1'))localStorage.setItem('deepseek-room.standalone.settings.v1',JSON.stringify({idleEasterEggEnabled:true,idleEasterEggPreferenceVersion:1,idleEasterEggChance:100,voiceEnabled:false,showChatter:false}));")
            page.goto(f'http://127.0.0.1:{server.server_port}/?test=1', wait_until='networkidle')
            page.wait_for_function('__deepseek?.ready && __deepseek.idleEasterEgg.nextInMs!==null')
            page.evaluate('__deepseek.advance(__deepseek.idleEasterEgg.nextInMs+1)')
            page.wait_for_function("__deepseek.frame==='idle_moss'")
            page.evaluate('wallpaperPropertyListener.applyUserProperties({idleeastereggenabled:{value:false}})')
            page.wait_for_function("!__deepseek.idleEasterEgg.active && ['idle','blink'].includes(__deepseek.frame)")
            page.evaluate('__deepseek.advance(1000000)')
            check('host toggle immediately cancels cameo and prevents later triggers', page.evaluate('__deepseek.idleEasterEgg.nextInMs===null'))
            page.locator('#settingsButton').click()
            check('settings toggle reflects host choice', not page.locator('[data-setting=idleEasterEggEnabled]').is_checked())
            page.locator('[data-setting=idleEasterEggEnabled]').check()
            slider = page.locator('[data-setting=idleEasterEggChance]')
            slider.press('Home')
            for _ in range(25): slider.press('ArrowRight')
            check('probability slider updates its percentage', page.locator('[data-value=idleEasterEggChance]').inner_text()=='25%')
            page.locator('#closeSettings').click()
            page.reload(wait_until='networkidle')
            page.wait_for_function('__deepseek?.ready')
            check('toggle and probability survive reload', page.evaluate('__deepseek.settings.idleEasterEggEnabled && __deepseek.settings.idleEasterEggChance===25'))
            page.evaluate('wallpaperPropertyListener.applyUserProperties({idleeastereggchance:{value:0}})')
            page.evaluate('__deepseek.advance(1000000)')
            check('zero probability disables scheduling', page.evaluate('!__deepseek.idleEasterEgg.active && __deepseek.idleEasterEgg.nextInMs===null'))
            page.close()
            for legacy in [False, True]:
                page = browser.new_page()
                if legacy:
                    page.add_init_script("if(!localStorage.getItem('deepseek-room.standalone.settings.v1'))localStorage.setItem('deepseek-room.standalone.settings.v1',JSON.stringify({idleEasterEggEnabled:true,idleEasterEggChance:35,voiceEnabled:false,voiceVolume:22,studyMinutes:40}));")
                page.goto(f'http://127.0.0.1:{server.server_port}/?test=1', wait_until='networkidle')
                page.wait_for_function('__deepseek?.ready')
                check(f'default off with legacy settings={legacy}', page.evaluate('!__deepseek.settings.idleEasterEggEnabled'))
                page.evaluate("wallpaperPropertyListener.applyUserProperties({idleeastereggenabled:{value:true},showconsole:{value:true},showclock:{value:true},showparticles:{value:true},showmusic:{value:true},musicmotion:{value:true},musiceffects:{value:true},mealeffects:{value:true}})")
                page.evaluate('__deepseek.advance(1000000)')
                check(f'old full host batch cannot re-enable default, legacy={legacy}', page.evaluate('!__deepseek.settings.idleEasterEggEnabled && __deepseek.idleEasterEgg.nextInMs===null'))
                if legacy:
                    check('migration preserves other preferences', page.evaluate('__deepseek.settings.voiceVolume===22 && __deepseek.settings.studyMinutes===40 && __deepseek.settings.idleEasterEggChance===35'))
                page.locator('#settingsButton').click()
                check('Halloween delay explanation appears in settings', '万圣节' in page.locator('#easterEggHelp').inner_text() and '默认关闭' in page.locator('#easterEggHelp').inner_text())
                page.locator('[data-setting=idleEasterEggEnabled]').check()
                page.reload(wait_until='networkidle')
                page.wait_for_function('__deepseek?.ready')
                check(f'new explicit opt-in survives reload, legacy={legacy}', page.evaluate('__deepseek.settings.idleEasterEggEnabled'))
                page.locator('#settingsButton').click()
                page.locator('#resetSettings').click()
                check('restore defaults turns cameo off', not page.locator('[data-setting=idleEasterEggEnabled]').is_checked())
                page.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        (OUT/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__ == '__main__':
    main()
