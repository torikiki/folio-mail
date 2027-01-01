// Contacts leaves out newsletters and automated senders, and lists all mail from and to one person.
const {JSDOM}=require('jsdom'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path')
const app=path.resolve(__dirname,'../app'),wait=(ms=40)=>new Promise(r=>setTimeout(r,ms))
const dom=new JSDOM(fs.readFileSync(path.join(app,'index.html'),'utf8'),{url:'http://localhost/#key',runScripts:'outside-only',pretendToBeVisual:true})
const w=dom.window,$=q=>w.document.querySelector(q),$$=q=>[...w.document.querySelectorAll(q)],now=1797900000
w.HTMLElement.prototype.scrollIntoView=()=>{}
const messages=[]
const add=(address,extra={})=>messages.push({id:messages.length+1,acct:2,folder:'Inbox',title:'Mail '+messages.length,files:[],name:address.split('@')[0],address,recipients:'me@example.test',cc:'',body:'Text',stamp:now-messages.length*3600,unread:false,...extra})
const sent=(recipients,extra={})=>add('me@example.test',{folder:'Sent',recipients,...extra})
const robots=['noreply','no-reply','donotreply','do-not-reply','do_not_reply','notification','github-notifications','notifiche','non-rispondere','nonrispondere','mailer-daemon','postmaster','alerts','avvisi','bounces+42']
const humans=['anna.rossi','nino.replyman','albert','ordini','info','talbert']
for(const x of robots)add(x+'@robots.test')
for(const x of humans)add(x+'@people.test')
add('nicolo@people.test',{name:'Nicolò Bianchi',folder:'Archive'})
add('offers@shop.test',{news:true})
add('list@club.test',{news:true});sent('Club <LIST@club.test>')
add('away@people.test',{automated:true})
add('cc@shop.test',{news:true});sent('anna.rossi@people.test, albert@people.test',{cc:'Shop <cc@shop.test>'})
sent('only.sent@people.test')
const accounts=[{id:1,name:'Local',address:'',kind:'local'},{id:2,name:'Me',address:'me@example.test',boxes:[],selected:[]}]
const state=()=>({instance:'x',cursor:1,full:true,deleted:[],messages:structuredClone(messages),settings:{},pending:0,accounts})
w.fetch=async(_,o)=>{
 const r=JSON.parse(o.body)
 return {ok:true,json:async()=>({result:r.opName==='state'?state():r.opName==='calendar'?{events:[],servers:[],calendars:[],warnings:[]}:[]})}
}
const ui=fs.readFileSync(path.join(app,'ui.js'),'utf8')
w.eval(ui.slice(0,ui.lastIndexOf('start().catch('))+'\nwindow.t={reload,action}})()')
const local=list=>list.map(x=>x.split('@')[0]).sort()
const listed=()=>local($$('.contact').map(n=>n.querySelector('.grow').lastChild.textContent))
const type=async v=>{$('#contactSearch').value=v;$('#contactSearch').dispatchEvent(new w.Event('input'));await wait(5)}
const key=k=>$('#contactSearch').dispatchEvent(new w.KeyboardEvent('keydown',{key:k,bubbles:true,cancelable:true}))
;(async()=>{
 await w.t.reload(true);w.t.action('mode:2')
 // Archived mail counts. Newsletters are listed only after an email to them.
 const all=[...humans,'nicolo','list','cc','only.sent'].sort()
 assert.deepEqual(listed(),all);assert.equal($('.contactHead .count').textContent,String(all.length))
 await type('nicolo bianchi');assert.deepEqual(listed(),['nicolo'])
 await type('ROSSI people.test');assert.deepEqual(listed(),['anna.rossi'])
 // New mail keeps the field, the text and the filter.
 const field=$('#contactSearch');field.focus();add('maria.rossi@people.test');await w.t.reload(true)
 assert.equal($('#contactSearch'),field);assert.equal(w.document.activeElement,field);assert.deepEqual(listed(),['anna.rossi','maria.rossi'])
 // Letters that are shortcuts elsewhere are only text here.
 key('c');await wait();assert(!$('.modal'),'typing C does not open the composer')
 await type('offers');assert.equal(listed().length,0);assert.match($('#contactList').textContent,/No matching contacts/)
 key('Escape');assert.equal(field.value,'');assert.equal(listed().length,all.length+1);assert($('#app').classList.contains('other'))
 // One person: mail from every folder except Trash and Drafts, both ways and without second copies.
 add('Anna.Rossi@people.test',{title:'Filed',folder:'Archive',mid:'<1@x>'});add('anna.rossi@people.test',{title:'Filed',mid:'<1@x>'})
 add('anna.rossi@people.test',{title:'Deleted',folder:'Trash'});sent('anna.rossi@people.test',{title:'Unsent',folder:'Drafts',key:'d'})
 sent('Luca <luca@people.test>',{title:'Copied',cc:'Anna <anna.rossi@people.test>'});sent('xanna.rossi@people.test',{title:'Longer address'})
 await w.t.reload(true);await type('rossi anna')
 $$('.contact').find(n=>n.textContent.includes('anna.rossi')&&!n.textContent.includes('xanna')).click()
 assert(!$('#app').classList.contains('other'));assert.equal($('aside h2').textContent,'anna.rossi')
 const titles=$$('aside .entry .subject').map(n=>n.textContent)
 assert.deepEqual(titles.filter(x=>!x.startsWith('Mail ')),['Filed','Copied']);assert.equal(titles.length,4)
 assert.match($('.followTools').textContent,/anna\.rossi@people\.test/);$('.followTools [data-act^="write:"]').click()
 assert.equal($('#to').value,'anna.rossi@people.test');w.t.action('close');await wait()
 // Back keeps the search.
 $('[data-act="contacts"]').click();assert($('#app').classList.contains('other'));assert.equal($('#contactSearch').value,'rossi anna')
 await type('nicolo');$('.contact').click();assert.equal($('aside h2').textContent,'Nicolò Bianchi')
 w.t.action('mode:0');w.t.action('mode:2');assert.equal($('#contactSearch').value,'')
 w.t.action('mode:1');w.t.action('mode:2');assert.equal(listed().length,all.length+3)
 console.log('Contacts passed');w.close()
})().catch(e=>{console.error(e);process.exit(1)})
