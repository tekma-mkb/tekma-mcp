"""Optional browser test with synthetic data. Run from repository root."""
from playwright.sync_api import sync_playwright
from pathlib import Path
import os
import base64
logo=base64.b64encode(Path("tekma_mcp/public/images/tekma-mcp.png").read_bytes()).decode("ascii")
html=Path("tekma_mcp/sales.html").read_text().replace("__TEKMA_MCP_LOGO__", "data:image/png;base64,"+logo)
payload={"structuredContent":{"company":"Tekma","from_date":"2026-11-01","to_date":"2026-11-30","customer":None,"exclude_sales_person":[],"interval":"day","currency":"IDR","net":"87320000","invoice_count":47,"customer_count":12,"trend":[dict(period=f'2026-11-{i+1:02}',net=str(n*100000)) for i,n in enumerate([11,4,18,20,10,6,14,21,-3,16,21,18,16,20,26,23,36,17,8,11])]},"_meta":{"dashboard":{"companies":["Tekma","Cabang"],"people":["Ayu","Budi","Dani"],"customers":["Alfa","Beta"],"ranking":[dict(customer=x,count=2,net=3000000) for x in ["Alfa","Beta","<img src=x onerror=alert()>","C","D","E","F"]]}}}
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
 p=b.new_page(viewport={"width":720,"height":900})
 errors=[]
 p.on('pageerror',lambda e: errors.append(str(e)))
 p.set_content("""<style>body{margin:0}iframe{width:100%;height:900px;border:none}</style><iframe></iframe><script>
 window.addEventListener('message',e=>{
 const m=e.data,send=d=>e.source.postMessage({jsonrpc:'2.0',...d},'*');
 if(m.method==='ui/initialize')send({id:m.id,result:{protocolVersion:'2026-01-26'}});
 if(m.method==='ui/notifications/initialized')send({method:'ui/notifications/tool-result',params:window.payload});
 if(m.method==='tools/call'){window.args=m.params.arguments;
 if(window.err)return send({id:m.id,result:{isError:true,content:[{text:'Izin ditolak'}]}});
 const data=structuredClone(window.payload); Object.assign(data.structuredContent,{customer:null},window.args);
 if(window.empty)Object.assign(data.structuredContent,{invoice_count:0,customer_count:0,net:0,trend:[]});
 send({id:m.id,result:data})}
 });</script>""")
 p.evaluate('([payload,html])=>{window.payload=payload;document.querySelector("iframe").srcdoc=html}',[payload,html])
 f=p.frame_locator("iframe")
 f.locator("#net").wait_for(timeout=4000)
 assert f.locator("#net").text_content()=="87.320.000"

 assert f.locator("img").count()==1
 assert f.locator("img.brand-icon").evaluate("img => img.complete && img.naturalWidth === 512")
 f.locator("#next").click();assert f.locator("#rows tr").count()==1
 f.locator("#prev").click()
 f.locator("#customer").fill("Alfa");f.locator("#start").fill("2026-11-05")
 f.locator("#summary").click()
 for i in [0,2]:f.locator("#choices input").nth(i).check()
 f.locator("#done").click();f.locator("button[type=submit]").click()
 f.locator("#net").wait_for();assert p.evaluate("window.args")==dict(company="Tekma",customer="Alfa",from_date="2026-11-05",to_date="2026-11-30",exclude_sales_person=["Ayu","Dani"])
 for w in [320,375,520,600,1024]:
  p.set_viewport_size({"width":w,"height":950})
  assert f.locator('body').evaluate('e=>e.scrollWidth<=innerWidth'),w
 p.evaluate("window.empty=true");f.locator("#reset").click()
 f.locator("#results").wait_for(state="visible"); f.locator("#analysis").wait_for(state="hidden");assert p.evaluate('window.args.exclude_sales_person')==[]
 p.evaluate("window.err=true");f.locator("button[type=submit]").click()
 f.locator('#status.error').wait_for();assert f.locator('#results').is_hidden()
 assert not errors,errors
 print("Chromium OK")
 b.close()
