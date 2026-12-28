// Exercise the real composer with a local transport stub. Nothing leaves this process.
const {JSDOM}=require('jsdom'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path')
const app=path.resolve(__dirname,'../app'),wait=(ms=0)=>new Promise(r=>setTimeout(r,ms))
const dom=new JSDOM(fs.readFileSync(path.join(app,'index.html'),'utf8'),{url:'http://localhost/#key',runScripts:'outside-only'})
const w=dom.window,$=q=>w.document.querySelector(q),requests=[]
let hold=null
w.HTMLElement.prototype.scrollIntoView=()=>{}
const received={id:1,acct:2,folder:'Inbox',stamp:1797900000,title:'Documenti allegati',body:'In allegato il file. See attached.',files:[],name:'Anna',address:'anna@example.test',recipients:'me@example.test',cc:'',mid:'<a@example.test>',refs:[]}
const state={instance:'x',cursor:1,full:true,deleted:[],messages:[received],settings:{},pending:0,
 accounts:[{id:2,address:'me@example.test',name:'Test',kind:'imap',smtp:'smtp.example.test',selected:['INBOX'],boxes:[],signature:'Sam\nAttachments are confidential.'},
  {id:3,address:'draft@example.test',name:'No SMTP',kind:'imap',smtp:'',selected:['INBOX'],boxes:[]}]}
w.fetch=async(_,o)=>{
 const r=JSON.parse(o.body);requests.push(r)
 if(r.opName==='draft'&&hold)await hold
 const result={state,draft:9,send:{id:10,refused:[]}}[r.opName]??[]
 return {ok:true,json:async()=>({result:JSON.parse(JSON.stringify(result))})}
}
const ui=fs.readFileSync(path.join(app,'ui.js'),'utf8')
w.eval(ui.slice(0,ui.lastIndexOf('start().catch('))+'\nwindow.t={reload,compose,close,addFiles,saveDraft,read,change}})()')
const sent=()=>requests.filter(r=>r.opName==='send')
function press(extra={}){
 const e=new w.KeyboardEvent('keydown',{key:'Enter',ctrlKey:true,bubbles:true,cancelable:true,...extra})
 ;(w.document.activeElement||w.document.body).dispatchEvent(e);return e
}
function write(kind,text,title){
 requests.length=0
 w.t.close();w.t.change('Inbox');w.t.read(1);w.t.compose(kind)
 $('#to').value='anna@example.test'
 if(title!==undefined)$('#title').value=title
 $('#body').insertBefore(w.document.createTextNode(text),$('#body').firstChild)
}
const asks=()=>!!$('#sure section')
async function direct(kind,text,title){
 write(kind,text,title);press();await wait(20)
 assert(!asks(),'Unexpected question: '+text);assert.equal(sent().length,1,text)
 assert.equal(sent()[0].confirmed,true);assert(!$('.modal'))
}
async function guarded(text,title='Hello'){
 write('compose',text,title);press();await wait(20)
 assert(asks(),'No question: '+text);assert.equal(sent().length,0)
}
;(async()=>{
 await w.t.reload(true)
 // The shortcut and the button both send at once. The signature and quoted mail do not count.
 await direct('compose','Ciao, a domani','Hello')
 await direct('compose','Un prodotto allegro','')
 await direct('reply','Grazie')
 write('compose','Hello','Hi');$('[data-act=send]').click();await wait(20)
 assert(!asks());assert.equal(sent().length,1)
 for(const text of ['See attached.','Two attachments','Ti allego il listino','Trovi in allegato','le foto allegate','Alleghiamo il preventivo','I wrote it. File attached'])await guarded(text)
 await guarded('Ecco','Listino allegato')
 // A held shortcut cannot answer the question. Cancel keeps the draft. A second try can go ahead.
 assert(press({repeat:true}).defaultPrevented);assert(press().defaultPrevented)
 await wait(20);assert(asks());assert.equal(sent().length,0)
 $('#sure .secondary').click();await wait(20)
 assert($('.modal'));assert(!$('.modal').inert);assert.equal(sent().length,0)
 press();await wait(20);$('#sure .primary').click();await wait(20)
 assert.equal(sent().length,1)
 // With a file there is nothing to ask.
 write('compose','See attached.','Hello');w.t.addFiles([new w.File(['A'],'a.csv')])
 press();await wait(60)
 assert(!asks());assert.deepEqual(sent()[0].files.map(f=>f.name),['a.csv'])
 // A reopened draft loses the signature marker, and its text still does not count.
 write('compose','Hello','Hi');$('#sigblock').removeAttribute('id');press();await wait(20)
 assert(!asks());assert.equal(sent().length,1)
 // Wait for a running autosave and send once, with the newest text.
 write('compose','First','Hello')
 let release;hold=new Promise(r=>release=r)
 const auto=w.t.saveDraft('auto');await wait(5)
 $('#body').firstChild.nodeValue='Second'
 press();press();await wait(20);assert.equal(sent().length,0)
 hold=null;release();await auto;await wait(20)
 assert.equal(sent().length,1);assert(sent()[0].body.startsWith('Second'))
 // No recipient, no SMTP account and plain Enter never send.
 write('compose','Hello','Hi');$('#to').value='';press();await wait(20)
 assert.equal(sent().length,0);assert.match($('#feedback').textContent,/recipient/)
 write('compose','Hello','Hi');$('#from').value='3';$('#from').onchange();press();await wait(20)
 assert.equal(sent().length,0);assert.match($('#toast').textContent,/SMTP/)
 write('compose','Hello','Hi')
 assert(!press({ctrlKey:false}).defaultPrevented);await wait(20);assert.equal(sent().length,0)
 console.log('Sending, shortcut and missing attachment check passed')
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>w.close())
