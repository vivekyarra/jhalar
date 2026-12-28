from pathlib import Path
import threading,json,sys,time
from playwright.sync_api import sync_playwright
from jhalar.server import make_server
server=make_server(port=0,quiet=True); threading.Thread(target=server.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{server.server_address[1]}"
out=Path("results");out.mkdir(exist_ok=True)
checks=[];errors=[]
with sync_playwright() as p:
 browser=p.chromium.launch(executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",headless=True,args=["--disable-gpu","--no-first-run"])
 page=browser.new_page(viewport={"width":1440,"height":1050},reduced_motion="reduce")
 page.on("pageerror",lambda exc:errors.append(str(exc)))
 page.on("console",lambda msg:errors.append(msg.text) if msg.type=="error" else None)
 page.goto(url);page.evaluate("()=>{settings.open=true;auto.checked=false;auto.dispatchEvent(new Event('change'))}");page.locator("#chat").wait_for()
 page.locator("#chat").input_value(timeout=10000); time.sleep(.4); assert page.locator("#chat").input_value()
 page.screenshot(path=str(out/"JHALAR_HOME.png"),full_page=True)
 for name,role,kind,liars,defense in [("healthy","","auto",0,True),("reader","reader","skip",1,True),("calculator","calculator","move",1,True),("settler","settler","reverse",1,True),("one-liar","calculator","frame",1,True),("two-liar","calculator","frame",2,True),("three-liar","calculator","frame",3,True)]:
  try:
   page.select_option("#role",role);page.select_option("#kind",kind);page.locator("#liars").fill(str(liars));page.locator("#defense").set_checked(defense)
   with page.expect_response(lambda r:r.url.endswith("/api/run")) as r:page.click("#run")
   a=r.value.json(); assert r.value.ok,a
   page.locator("#inspect").wait_for();page.locator("#inspect").click(trial=True,timeout=10000)
   with page.expect_response(lambda r:r.url.endswith("/api/inspect")) as r:page.click("#inspect")
   b=r.value.json(); assert r.value.ok,b
   page.get_by_text("Inspection complete.",exact=False).wait_for(timeout=15000)
   assert a['job_id']==b['job_id']
   verdict=page.locator("#verdict").inner_text()
   if name=="healthy":
    href=page.locator("#exportEvidence").get_attribute("href"); assert href and a["job_id"] in href
    receipt=page.request.get(url+href); assert receipt.ok,receipt.text(); checks.append({"export":receipt.status,"bytes":len(receipt.body())})
   checks.append({"case":name,"diagnosis":b.get("diagnosis"),"verdict":verdict,"original":len(b.get("original_transfers",[])),"final":len(b.get("final_transfers",[]))})
   if name in ("healthy","reader","two-liar","appeal"):page.screenshot(path=str(out/f"JHALAR_{name.upper().replace('-','_')}.png"),full_page=True)
  except Exception as e:
   print("FAIL",name,repr(e),flush=True);checks.append({"case":name,"error":str(e)})
   break
 for attack in ["impersonation","replay","fake_reviews","bad_work","framing"]:
  try:
   with page.expect_response(lambda r:r.url.endswith("/api/attack")) as r:page.click(f'[data-attack="{attack}"]')
   checks.append({"attack":attack,"http":r.value.status})
  except Exception as e:checks.append({"attack":attack,"error":str(e)})
 examples=page.locator("#example option").count(); checks.append({"sample_options":examples}); assert examples>1
 page.select_option("#example",index=1); assert page.locator("#chat").input_value(); page.select_option("#example",index=0)
 mobile=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
 mobile.goto(url);time.sleep(.5);assert mobile.locator("#chat").input_value()
 mobile.screenshot(path=str(out/"JHALAR_MOBILE.png"),full_page=True)
 checks.append({"mobile_width":mobile.evaluate("document.documentElement.scrollWidth"),"viewport":390})
 browser.close()
server.shutdown();report={"checks":checks,"console_errors":errors}
(out/"browser_smoke.json").write_text(json.dumps(report,indent=2),encoding="utf-8");print(json.dumps(report,indent=2))

