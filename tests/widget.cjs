// Offline bridge and DOM smoke test. Run with node tests/widget.cjs from repo root.
const assert = require("node:assert/strict");
const vm = require("node:vm");
const html = require("node:fs").readFileSync("tekma_mcp/sales.html","utf8");
const ids = {}, sent = [], events = {};
class Element {
  constructor(){this.children=[];this.value="";this.textContent=""}
  append(...children){this.children.push(...children)}
  replaceChildren(...children){this.children=children}
  insertRow(){const row=new Element();this.append(row);return row}
  insertCell(){return this.insertRow()}
  setAttribute(k,v){this[k]=v}
  querySelectorAll(q){return this.children.map(l=>l.children[0]).filter(x=>q==="input"||x.checked)}
  requestSubmit(){this.onsubmit({preventDefault(){}})}
}
for(const [,id] of html.matchAll(/\sid="(\w+)"/g))ids[id]=new Element();
const parent={postMessage:m=>sent.push(m)};
const context={parent,window:{addEventListener:(k,f)=>events[k]=f},
  document:{getElementById:k=>ids[k],createElement:()=>new Element(),
    createElementNS:()=>new Element(),createTextNode:s=>s,querySelector:()=>new Element()},
  Option:Element,ResizeObserver:class {observe(){}},setTimeout,clearTimeout};
vm.runInNewContext(html.split("<script>")[1].split("</script>")[0],context);
const receive=(data,source=parent)=>events.message({source,origin:"https://host.test",data:{jsonrpc:"2.0",...data}});
assert.equal(sent[0].method,"ui/initialize");
receive({id:1,result:{}},{});
assert.equal(sent.length,1);
receive({id:1,result:{}});
assert.equal(sent[1].method,"ui/notifications/initialized");
const data={company:"T",customer:null,exclude_sales_person:[],currency:"IDR",from_date:"2026-01-01",to_date:"2026-01-30",
  net:"10",invoice_count:2,customer_count:1,interval:"day",trend:[{period:"2026-01-01",net:"12"},{period:"2026-01-02",net:"-2"}]};
const options={companies:["T"],customers:["Alpha"],people:["Rina","Dani"],ranking:[{customer:"Alpha",net:"10",count:2}]};
const result={structuredContent:data,_meta:{dashboard:options}};
receive({method:"ui/notifications/tool-result",params:result});
assert.equal(ids.net.textContent,"10");
assert.equal(ids.chart.children.length,3);
ids.choices.children.forEach(l=>l.children[0].checked=true);
ids.start.value="2026-01-02";
ids.rows.children[0].children[0].children[0].onclick();
const call=sent.at(-1);
assert.equal(call.method,"tools/call");
assert.equal(call.params.name,"sales_dashboard");
assert.deepEqual(JSON.parse(JSON.stringify(call.params.arguments)),{company:"T",customer:"Alpha",from_date:"2026-01-02",
  to_date:"2026-01-30",exclude_sales_person:["Rina","Dani"]});
receive({id:call.id,result:{...result,structuredContent:{...data,net:"0",invoice_count:0,customer_count:0,trend:[]}}});
assert.equal(ids.analysis.hidden,true);
ids.reset.onclick();
assert.equal(sent.at(-1).params.arguments.exclude_sales_person.length,0);
receive({id:sent.at(-1).id,result:{isError:true,content:[{text:"Izin ditolak"}]}});
assert.equal(ids.status.textContent,"Izin ditolak");
assert.equal(ids.results.hidden,true);
console.log("Widget bridge OK");
