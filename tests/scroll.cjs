// The mail list scrolls as one, with only the rows near the view in the page.
const {JSDOM}=require('jsdom'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path')
const app=path.resolve(__dirname,'../app'),wait=(ms=40)=>new Promise(r=>setTimeout(r,ms))
const dom=new JSDOM(fs.readFileSync(path.join(app,'index.html'),'utf8'),{url:'http://localhost/#key',runScripts:'outside-only',pretendToBeVisual:true})
const w=dom.window,$=q=>w.document.querySelector(q),$$=q=>[...w.document.querySelectorAll(q)],requests=[]
// jsdom has no layout. Every row is 70 pixels high and the pane shows 700.
const proto=w.HTMLElement.prototype,high=el=>el.style.height?parseFloat(el.style.height):el.querySelectorAll('.entry').length*70
proto.scrollIntoView=()=>{}
Object.defineProperty(proto,'clientHeight',{get(){return this.matches('.scroll')?700:0}})
Object.defineProperty(proto,'offsetHeight',{get(){return this.matches('.block')?high(this):0}})
Object.defineProperty(proto,'offsetTop',{get(){let y=0;for(let el=this.previousElementSibling;el;el=el.previousElementSibling)y+=high(el);return y}})
const total=1230,now=1797900000
const messages=Array.from({length:total},(_,i)=>({id:i+1,acct:1,folder:'Inbox',title:'Mail '+(i+1),files:[],name:'Anna',address:'anna@example.test',recipients:'',cc:'',body:'Text',stamp:now-i*3600,unread:false}))
w.fetch=async(_,o)=>{
 const r=JSON.parse(o.body);requests.push(r)
 const state={instance:'x',cursor:1,full:true,deleted:[],messages,settings:{},pending:0,accounts:[{id:1,name:'Local',address:'',kind:'local'}]}
 return {ok:true,json:async()=>({result:r.opName==='state'?state:r.opName==='calendar'?{events:[],servers:[],calendars:[],warnings:[]}:[]})}
}
const ui=fs.readFileSync(path.join(app,'ui.js'),'utf8')
w.eval(ui.slice(0,ui.lastIndexOf('start().catch('))+'\nwindow.t={reload,change,read,render,setup,calendars,ids:()=>visible.length}})()')
const pane=()=>$('aside .scroll'),shown=()=>$$('aside .entry').map(n=>+n.dataset.act.split(':')[1])
const scroll=async y=>{pane().scrollTop=y;pane().dispatchEvent(new w.Event('scroll'));await wait()}
;(async()=>{
 await w.t.reload(true);w.t.change('Inbox')
 assert.equal($('.pager'),null);assert.equal($('aside .count').textContent,String(total))
 assert(shown().length<200,'only nearby rows are drawn');assert.equal(shown()[0],1)
 // Reach every email by scrolling, in order and without repeats.
 const seen=new Set()
 for(let y=0;y<total*70;y+=600){
  await scroll(y)
  const ids=shown();assert(ids.length<400,'far rows are released: '+ids.length)
  assert.deepEqual(ids,[...ids].sort((a,b)=>a-b));assert.equal(new Set(ids).size,ids.length)
  const top=$$('.block').findLast(b=>b.offsetTop<=pane().scrollTop);assert(top.querySelector('.entry'),'rows in view are drawn')
  ids.forEach(i=>seen.add(i))
 }
 assert.equal(seen.size,total)
 // A day heading appears once, even where two blocks meet.
 await scroll(0);const days=$$('aside .group').map(n=>n.textContent);assert.equal(new Set(days).size,days.length)
 // Opening an email far down keeps the place.
 await scroll(40000);const y=pane().scrollTop,id=shown().at(-60)
 w.t.read(id);await wait();assert.equal(pane().scrollTop,y);assert($('aside .entry.chosen').dataset.act==='read:'+id)
 // The open email stays available when the list moves away from it.
 await scroll(0);assert($('aside .entry.chosen'));assert.equal(shown()[0],1)
 // Provider presets explain app passwords, and are chosen from the address.
 w.t.setup()
 const type=v=>{$('#address').value=v;$('#address').dispatchEvent(new w.Event('change'))}
 type('me@outlook.com');assert.match($('#serviceHelp').textContent,/cannot be added yet/);assert.equal($('#host').value,'')
 type('me@gmail.com');assert.equal($('#host').value,'imap.gmail.com');assert.match($('#serviceHelp').textContent,/app password/)
 assert.equal($('#serviceHelp a').target,'_blank')
 $('[data-act="mailService:icloud"]').click();assert.equal($('#host').value,'imap.mail.me.com');assert.equal($('#smtpPort').value,'587')
 // A calendar link is sent once and never shown again.
 await w.t.calendars();$('[data-act="calendarLink:google"]').click()
 assert.match($('.modal').textContent,/Secret address in iCal format/)
 $('[data-act=saveLink]').click();await wait();assert.match($('#feedback').textContent,/Paste the calendar link/)
 $('#linkUrl').value='https://calendar.example.test/private-1/basic.ics';$('[data-act=saveLink]').click();await wait(80)
 const sent=requests.filter(r=>r.op==='link');assert.equal(sent.length,1);assert.equal(sent[0].url,'https://calendar.example.test/private-1/basic.ics')
 assert(!w.document.body.innerHTML.includes('private-1'))
 console.log('Continuous list, provider help and calendar links passed');w.close()
})().catch(e=>{console.error(e);process.exit(1)})
