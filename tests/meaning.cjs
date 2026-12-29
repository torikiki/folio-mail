// Exercise search by meaning in Ask mail and Settings with simulated answers.
const {JSDOM}=require('jsdom'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path')
const app=path.resolve(__dirname,'../app'),wait=(ms=20)=>new Promise(r=>setTimeout(r,ms))
const dom=new JSDOM(fs.readFileSync(path.join(app,'index.html'),'utf8'),{url:'http://localhost/#key',runScripts:'outside-only'})
const w=dom.window,$=q=>w.document.querySelector(q),requests=[]
w.HTMLElement.prototype.scrollIntoView=()=>{}
const mailOf=(id,name,body)=>({id,acct:2,folder:'Inbox',stamp:1797900000+id,title:'Mail '+id,body,files:[],name,address:name.toLowerCase()+'@example.test',recipients:'me@example.test',cc:'',mid:`<${id}@example.test>`,refs:[]})
const messages=[mailOf(1,'Lucia','La merce arriva in ritardo'),mailOf(2,'Mark','Hello later')]
const hit=m=>({id:m.id,acct:2,stamp:m.stamp,title:m.title,name:m.name,address:m.address,excerpt:m.body,likely:false,outgoing:false,related:[],score:.5})
const state={instance:'x',cursor:1,full:true,deleted:[],messages,settings:{model:'qwen3.5:9b',meaning:true,smartQuestions:[]},pending:0,accounts:[{id:2,address:'me@example.test',name:'Test',kind:'imap',selected:['INBOX'],boxes:[]}]}
let result={filters:[],requests:false,order:false,scanned:2,partial:0,hits:[hit(messages[1])],near:[hit(messages[0]),hit(messages[1])],near_error:''}
let info={state:'working',done:1200,total:5000,error:'',enabled:true,pull:{running:false,percent:0,error:''}}
w.fetch=async(_,o)=>{const r=JSON.parse(o.body);requests.push(r)
 const out={state,askSearch:result,askSummary:'Lucia [1]',meaning:info}[r.opName]??[]
 return {ok:true,json:async()=>({result:JSON.parse(JSON.stringify(out))})}}
const ui=fs.readFileSync(path.join(app,'ui.js'),'utf8')
w.eval(ui.slice(0,ui.lastIndexOf('start().catch('))+'\nwindow.t={reload,change,askDialog,askRun,close,aiSettings,get options(){return options}}})()')
const click=q=>{const el=$(q);assert(el,'Missing '+q);el.click()},last=op=>requests.filter(r=>r.opName===op).at(-1)
const names=()=>[...w.document.querySelectorAll('.askHit b')].map(x=>x.textContent.match(/\] (\w+)/)[1])
;(async()=>{
 await w.t.reload(true);w.t.change('Inbox')
 w.t.askDialog('who said it comes later?');await w.t.askRun(false);await wait()
 // Best matches come first and feed the answer. Exact words stay one click away.
 assert.deepEqual(requests.filter(r=>r.opName==='askSearch').map(r=>!!r.translate),[false,true])
 assert.equal(last('askSearch').near,true);assert.deepEqual(names(),['Lucia','Mark'])
 assert.deepEqual(last('askSummary').ids,[1,2]);assert.equal(last('askSummary').near,true)
 assert.match($('.askSummary').textContent,/Lucia \[1\]/);assert.match($('#askResults').textContent,/Closest in meaning first/)
 assert.match($('#nearNote').textContent,/1,200 of 5,000/)
 click('[data-act=askAll]');await wait();assert.deepEqual(names(),['Mark']);assert.equal(last('askSummary').near,false)
 click('[data-act=askNear]');await wait();assert.deepEqual(names(),['Lucia','Mark'])
 // Without an index, words still work and the reason is shown.
 result={...result,near:[],near_error:'Cannot reach local Ollama.'};await w.t.askRun(false);await wait()
 assert.deepEqual(names(),['Mark']);assert.match($('#nearNote').textContent,/exact words only/);assert(!$('[data-act=askNear]'))
 info={...info,enabled:false,state:'off'};w.t.options.meaning=false;result={...result,near_error:''};await w.t.askRun(false);await wait()
 assert.match($('#nearNote').textContent,/Only emails with all your words/);click('#nearNote button')
 // Settings show progress, start the download only on request and save the choice.
 await wait();assert($('#meaning'));assert(!$('#meaning').checked);assert(!requests.some(r=>r.pull))
 click('#meaningPull button')
 await wait();assert.equal(last('meaning').pull,true)
 $('#meaning').checked=true;click('[data-act=aimodel]');await wait();assert.equal(w.t.options.meaning,true)
 w.t.aiSettings();await wait();click('[data-act=aioff]');await wait();assert.equal(w.t.options.meaning,false)
 console.log('ok');process.exit(0)
})().catch(e=>{console.error(e);process.exit(1)})
