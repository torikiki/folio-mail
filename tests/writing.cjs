// Exercise AI replies and polishing in the real composer with a simulated model.
const {JSDOM}=require('jsdom'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path')
const app=path.resolve(__dirname,'../app'),wait=(ms=10)=>new Promise(r=>setTimeout(r,ms))
const dom=new JSDOM(fs.readFileSync(path.join(app,'index.html'),'utf8'),{url:'http://localhost/#key',runScripts:'outside-only'})
const w=dom.window,$=q=>w.document.querySelector(q),requests=[]
let hold=null,answer={text:'Ciao Anna,\nva bene da [?].',cut:true},failing=''
w.HTMLElement.prototype.scrollIntoView=()=>{}
const base={acct:2,folder:'Inbox',title:'Ordine',files:[],name:'Anna',address:'anna@example.test',recipients:'me@example.test',cc:''}
const messages=[{...base,id:1,stamp:1797900000,body:'Primo',mid:'<a@example.test>',refs:[]},
 {...base,id:2,stamp:1797903600,body:'Secondo',mid:'<b@example.test>',refs:['<a@example.test>']},
 {...base,id:3,stamp:1797907200,body:'Terzo',mid:'<c@example.test>',refs:['<a@example.test>','<b@example.test>']}]
const state={instance:'x',cursor:1,full:true,deleted:[],messages,settings:{model:'qwen3.5:9b'},pending:0,
 accounts:[{id:2,address:'me@example.test',name:'Test',kind:'imap',smtp:'smtp.example.test',selected:['INBOX'],boxes:[],signature:'Sam Verdi'}]}
w.fetch=async(_,o)=>{
 const r=JSON.parse(o.body);requests.push(r)
 if(r.opName==='write'){if(hold)await hold;if(failing)return {ok:true,json:async()=>({error:failing})}}
 const result={state,draft:9,send:{id:10,refused:[]},write:answer}[r.opName]??[]
 return {ok:true,json:async()=>({result:JSON.parse(JSON.stringify(result))})}
}
const ui=fs.readFileSync(path.join(app,'ui.js'),'utf8')
w.eval(ui.slice(0,ui.lastIndexOf('start().catch('))+'\nwindow.t={reload,compose,close,read,change,polish,plainText,ownText,formatted}})()')
const click=q=>{const el=$(q);assert(el,'Missing '+q);el.click()}
const asked=()=>requests.filter(r=>r.opName==='write')
const shown=()=>$('#feedback')?.textContent+' '+$('.modal')?.textContent+' '+$('#toast').textContent
const text=()=>w.t.ownText()
;(async()=>{
 await w.t.reload(true);w.t.change('Inbox');w.t.read(3)
 // The dialog asks first. Nothing goes to the model until Write draft.
 click('[data-act=suggest]');await wait();assert($('#replyNote'));assert.equal(asked().length,0)
 $('#replyNote').value='Yes, from Tuesday'
 $('#replyNote').dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}))
 await wait(30)
 assert.deepEqual(asked()[0].ids,[3,2,1]);assert.equal(asked()[0].note,'Yes, from Tuesday');assert.equal(asked()[0].task,'reply')
 assert($('#sigblock'));assert.equal(text(),'Ciao Anna,\nva bene da [?].')
 assert.equal($('#to').value,'anna@example.test');assert.match($('#toast').textContent,/did not read all/)
 // An open gap is caught before sending.
 click('[data-act=send]');await wait(30)
 assert.match($('#sure').textContent,/\[\?\]/);assert(!requests.some(r=>r.opName==='send'))
 $('#sure .secondary').click();await wait();assert($('.modal'))
 // Polish sends only my text, and keeps the signature and the quoted mail.
 const quote=$('#body blockquote').outerHTML,sign=$('#sigblock').outerHTML
 answer={text:'Ciao Anna,\n\nva bene da martedì.',cut:false};requests.length=0
 click('[data-act=polish]');await wait(30)
 assert.equal(asked()[0].text,'Ciao Anna,\nva bene da [?].')
 $('#sure .primary').click();await wait()
 assert.equal(text(),answer.text);assert.equal($('#body blockquote').outerHTML,quote);assert.equal($('#sigblock').outerHTML,sign)
 // A reopened draft has no signature marker. The result must be the same.
 $('#body').innerHTML=w.t.formatted($('#body').innerHTML,null,true);assert(!$('#sigblock'));assert.equal(text(),answer.text)
 // Chromium can wrap the text, the signature and the quote in one new paragraph.
 for(const signed of [true,false]){
  $('#body').innerHTML='Uno<div><br></div><div>Due<br>Tre<br>'+(signed?'<div id="sigblock">Sam Verdi</div>':'<div>Sam Verdi</div>')+'<br><div>On 1/1, anna@example.test wrote</div>'+quote+'</div>'
  assert.equal(text(),'Uno\n\nDue\nTre')
  answer={text:'Uno, due e tre.'};click('[data-act=polish]');await wait(30);$('#sure .primary').click();await wait()
  assert.equal(text(),'Uno, due e tre.');assert.equal($('#body blockquote').outerHTML,quote)
  assert.equal($('#body').textContent.split('Sam Verdi').length,2);assert(!$('#body').textContent.includes('Tre'))
 }
 // Typing while the model works wins over its answer.
 let release;hold=new Promise(r=>release=r);answer={text:'Other'}
 click('[data-act=polish]');await wait();$('#body').prepend('New. ');release();hold=null;await wait(30)
 assert(!$('#sure section'));assert.match(text(),/^New\. Uno/)
 // An empty draft and a failed answer change nothing.
 failing='The model stopped before the end of the draft. Nothing was changed.'
 const before=$('#body').innerHTML;click('[data-act=polish]');await wait(30)
 assert.equal($('#body').innerHTML,before);assert.match(shown(),/Nothing was changed/)
 w.t.close();failing=''
 w.t.compose('reply');requests.length=0;click('[data-act=polish]');await wait(20)
 assert.equal(asked().length,0);assert.match(shown(),/Write your message first/);w.t.close()
 // Editor paragraphs become lines.
 const d=w.document.createElement('div');d.innerHTML='One<div>Two</div><div><br></div><div>Three</div><ul><li>a</li><li>b</li></ul>'
 assert.equal(w.t.plainText(d.childNodes),'One\nTwo\n\nThree\n- a\n- b')
 // The note is kept for another try. Closing the dialog cancels a running request.
 click('[data-act=suggest]');await wait();assert.equal($('#replyNote').value,'Yes, from Tuesday')
 hold=new Promise(r=>release=r);click('[data-act=replyDraft]');await wait();assert($('#replyNote').disabled);assert.match($('#replyState').textContent,/Writing/)
 w.t.close();release();hold=null;await wait(30);assert(!$('.modal'))
 failing='Cannot reach local Ollama';click('[data-act=suggest]');click('[data-act=replyDraft]');await wait(30)
 assert(!$('#replyNote').disabled);assert.match(shown(),/Cannot reach/);failing='';w.t.close()
 // Summaries say when part of the conversation was left out.
 answer={text:'- Uno',cut:true};click('[data-act=summary]');await wait(30)
 assert.match($('.summary').textContent,/did not read all/);assert.match($('.summary').textContent,/Uno/)
 console.log('ok');process.exit(0)
})().catch(e=>{console.error(e);process.exit(1)})
