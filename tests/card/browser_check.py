"""カードの動きを偽の HA で試す。使い方: リポジトリの直下で python3 -m http.server 8769 を動かし、playwright 入りの python で browser_check.py <画面の保存先>"""
import sys
from urllib.parse import quote
from playwright.sync_api import sync_playwright
S=sys.argv[1]; ok=True
def check(name, cond, extra=""):
    global ok; ok&=bool(cond); print("OK " if cond else "NG ", name, extra)
with sync_playwright() as p:
    b=p.chromium.launch(args=["--disable-audio-output","--autoplay-policy=no-user-gesture-required"])
    def page(mic=True,doors="3"):
        c=b.new_context(viewport={"width":390,"height":560},device_scale_factor=2,permissions=["microphone"] if mic else [])
        g=c.new_page(); g.errs=[]; g.on("pageerror",lambda e:g.errs.append(str(e))); g.goto("http://localhost:8769/tests/card/index.html?doors="+quote(doors)); g.wait_for_timeout(200); return g
    g=page(); st=lambda: g.locator(".status").inner_text(); btn=lambda n:g.get_by_role("button",name=n,exact=True)
    check("開いただけでは映像を出さない", g.evaluate("log.length")==0, st()); g.screenshot(path=f"{S}/1-idle.png")
    btn("3 番").click(); g.wait_for_timeout(200); L=g.evaluate("log")
    check("3 番に切り替えて映像を開く", ["select","select_option","3"] in L and ["video","live"] in L and not any("talk" in str(x) for x in L), st()); g.screenshot(path=f"{S}/2-view.png")
    btn("閉じる").click(); check("閉じる", st()=="待機中" and any("unsub" in x for x in g.evaluate("log")))
    g.evaluate("log.length=0; ring(true)"); g.wait_for_timeout(200)
    check("呼び鈴で自動で開く・応答しない", "2 番 呼び出し中" in st() and not any("talk" in str(x) for x in g.evaluate("log")), st()); check("呼び出し中は切り替え不可", btn("1 番").is_disabled()); g.screenshot(path=f"{S}/3-ring.png")
    btn("応答して話す").click(); g.wait_for_timeout(1500); n=g.evaluate("sent.length")
    check("応答して声を送る", "通話中" in st() and 25<=n<=50, f"{st()} {n} frames"); f=g.evaluate("sent.at(-1)"); check("声の形", f[0]==5 and len(f)==641); check("無音でない", g.evaluate("sent.some(f=>f.slice(1).some(v=>v))"))
    g.evaluate("ring(false)"); g.wait_for_timeout(100); check("着信が終わっても 2 番との通話が続く","2 番と通話中" in st(), st()); g.screenshot(path=f"{S}/4-talk.png")
    btn("ミュート").click(); g.wait_for_timeout(100); g.evaluate("sent.length=0"); g.wait_for_timeout(300); check("ミュート中は無音を送る", g.evaluate("sent.length>3 && sent.every(f=>f.slice(1).every(v=>v===0))"))
    btn("終了").click(); g.wait_for_timeout(100); m=g.evaluate("sent.length"); g.wait_for_timeout(300)
    check("終了で切れる", st()=="待機中" and g.evaluate("sent.length")==m and g.evaluate("mic.getTracks().every(t=>t.readyState===\"ended\")") and any(x[0]=="unsub" and "talk" in x[1] for x in g.evaluate("log")))
    btn("1 番").click(); g.wait_for_timeout(100); check("終了直後は開かない","1 分" in g.locator(".msg").inner_text())
    check("エラーなし", not g.errs, str(g.errs))
    g=page(); g.evaluate("ring(true)"); g.wait_for_timeout(150); g.evaluate("ring(false)"); g.wait_for_timeout(100); check("他で応答されたら閉じる", st()=="待機中", g.locator(".msg").inner_text())
    g=page(); g.evaluate("ring(true)"); btn("応答して話す").click(); g.wait_for_timeout(500); g.evaluate("endCall()"); g.wait_for_timeout(100); check("親機側が切ったら終わる", "通話が終わりました" in g.locator(".msg").inner_text())
    g=page(); g.evaluate("navigator.mediaDevices.getUserMedia=async()=>{throw Object.assign(new Error,{name:'NotAllowedError'})}; ring(true)"); btn("応答して話す").click(); g.wait_for_timeout(200)
    check("マイク拒否なら応答しない", not any("talk" in str(x) for x in g.evaluate("log")), g.locator(".msg").inner_text())
    g=page(); g.evaluate("ring(true)"); btn("応答して話す").click(); g.wait_for_timeout(300); g.evaluate("card.remove()"); g.wait_for_timeout(100); check("画面を離れたら切る", any(x[0]=="unsub" and "talk" in x[1] for x in g.evaluate("log")))
    g=page(); g.evaluate("card._infoAt=0; rename()"); g.wait_for_timeout(200); btn("3 番").click(); g.wait_for_timeout(200); check("名前が変わったら読み直す", g.evaluate("card._info.entities.door_select")=="select.new" and "3 番" in st(), st()); check("エラーなし", not g.errs, str(g.errs))
    buttons=lambda: g.locator(".doors button").all_inner_texts()
    g=page(doors="null"); check("1 台: ボタンは 1 つ", buttons()==["映像を見る"], str(buttons())); g.screenshot(path=f"{S}/one-idle.png")
    btn("映像を見る").click(); g.wait_for_timeout(200); check("1 台: 映像を開く", ["select","select_option","1"] in g.evaluate("log") and st()=="映像を表示中", st())
    btn("閉じる").click(); g.evaluate("ring(true,1)"); g.wait_for_timeout(150); check("1 台: 呼び鈴で開く", st()=="呼び出し中", st()); g.screenshot(path=f"{S}/one-ring.png")
    btn("応答して話す").click(); g.wait_for_timeout(400); check("1 台: 通話", st()=="通話中", st()); check("1 台: エラーなし", not g.errs, str(g.errs))
    g=page(doors="2"); check("2 台: 番号のボタンが 2 つ", buttons()==["1 番","2 番"], str(buttons())); btn("2 番").click(); g.wait_for_timeout(200); check("2 台: 2 番を開く", st()=="2 番を表示中", st()); g.screenshot(path=f"{S}/two-view.png")
    g=page(doors='["A","B"]'); check("2 台: 名前のボタン", buttons()==["A","B"], str(buttons())); g.evaluate("ring(true,2)"); g.wait_for_timeout(150); check("2 台: 名前で呼び出し", st()=="B 呼び出し中", st())
    g=page(doors='["A","B","C"]'); check("3 台: 名前のボタン", buttons()==["A","B","C"], str(buttons()))
    g=page(doors="null"); g.evaluate("ring(true,2)"); g.wait_for_timeout(150); check("設定より多い番号でも呼び鈴で開く", st()=="2 番 呼び出し中" and g.locator(".video > :not(.hint)").count()==1, st())
    b.close()
print("ALL OK" if ok else "FAILED")
