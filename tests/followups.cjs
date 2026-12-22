// Synthetic mail only. Exercise the same handlers as the live list and reader.
const {JSDOM}=require('jsdom'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const source=file=>fs.readFileSync(path.join(__dirname,'../app',file),'utf8')
const dom=new JSDOM(source('index.html'),{url:'http://localhost',runScripts:'outside-only'})
const w=dom.window,errors=[],requests=[]
w.addEventListener('error',e=>errors.push(String(e.error)))
w.HTMLElement.prototype.scrollIntoView=()=>{}
w.fetch=async(_,o)=>{requests.push(JSON.parse(o.body));return {ok:true,json:async()=>({result:false})}}
w.eval(source('ui.js').replace('start().catch(e=>','window.test={hydrate,change,drain:()=>pending};false&&start().catch(e=>'))
const $=q=>w.document.querySelector(q),click=q=>{const el=$(q);assert(el,q);el.click()}
const ids=()=>Array.from(w.document.querySelectorAll('aside .entry'),n=>+n.dataset.act.split(':')[1])
const waiting='Waiting for reply',needs='Needs attention'
function view(name){w.test.change(name);return ids()}
const common={acct:1,body:'Review?',title:'Order 42',name:'Ada',files:[],unread:true,cc:'',address:'ada@example.test',recipients:'me@example.test'}
const mail=(id,changes={})=>({...common,id,mid:'<m'+id+'@example.test>',stamp:id*10,folder:'Inbox',...changes})
const sent=(id,changes={})=>mail(id,{folder:'Sent',address:common.recipients,recipients:'"Vale, Ada" <ADA@example.test>',unread:false,...changes})
const ref=id=>[mail(id).mid]
function load(...messages){
 w.test.hydrate({accounts:[1,2].map(id=>({id,address:common.recipients,name:'Test '+id})),messages:messages.sort((a,b)=>b.stamp-a.stamp||b.id-a.id)})
}
async function run(){
 load(sent(1),mail(2,{folder:'Archive',title:'Changed subject',refs:['<M1@EXAMPLE.TEST>'],stamp:5}))
 assert.deepEqual(view(waiting),[],'explicit headers override clocks and subjects')
 load(sent(1),sent(2,{refs:ref(1)}),mail(3,{refs:ref(2)}),sent(4,{refs:ref(3)}),sent(5,{mid:sent(4).mid,refs:ref(3)}))
 assert.deepEqual(view(waiting),[5])
 assert.deepEqual(view(needs),[])
 view(waiting);click('.dismissMail');await w.test.drain()
 assert.deepEqual(ids(),[])
 assert.deepEqual(requests.pop().ids.sort(),[4,5])
 click('#toast button');assert.deepEqual(ids(),[5])
 load(sent(1),sent(2,{refs:ref(1)}),mail(3,{refs:ref(2),folder:'Drafts'}))
 assert.deepEqual(view(waiting),[2],'server drafts do not count as replies')
 load(sent(1),mail(2,{title:' R: Re:  Order   42 ',folder:'box:1:orders'}))
 assert.deepEqual(view(waiting),[])
 load(sent(1,{mid:''}),mail(2,{title:'Re: Order 42',refs:['<lost@example.test>']}))
 assert.deepEqual(view(waiting),[])
 for(const other of [{acct:2},{address:'jo@example.test'},{title:'Fwd: Order 42'},{title:'Order 42'},{stamp:70*86400},{refs:ref(9)}]){
  load(sent(1),mail(2,{title:'RE: Order 42',...other}))
  assert.deepEqual(view(waiting),[1],JSON.stringify(other))
 }
 load(sent(1),mail(2,{acct:2,refs:ref(1)}))
 assert.deepEqual(view(waiting),[1])
 load(mail(1),sent(2,{title:'Rif: Order 42'}))
 assert.deepEqual(view(needs),[])
 load(mail(1),sent(2,{title:'R: Order 42'}),mail(3,{refs:ref(2)}))
 assert.deepEqual(view(needs),[3],'a later question must not revive the original')
 assert.deepEqual(view(waiting),[])
 load(mail(1,{answered:true}),mail(2,{muted:true}),mail(3,{dismissed:true}),mail(4,{refs:ref(3)}))
 assert.deepEqual(view(needs),[4],'new questions survive previous dismissals')
 load(mail(1),mail(2),mail(3))
 view(needs)
 click('[data-act="dismiss:1"]')
 assert.deepEqual(ids(),[3,2])
 assert.equal($('nav [data-act="view:Needs attention"] .count').textContent,'2')
 await w.test.drain()
 assert.deepEqual(requests.at(-1),{opName:'patchMany',ids:[1],values:{dismissed:true}})
 click('#toast button');await w.test.drain()
 assert.deepEqual(ids(),[3,2,1])
 assert.deepEqual(requests.at(-1).values,{dismissed:false})
 $('[data-act="read:2"]').dispatchEvent(new w.MouseEvent('click',{bubbles:true,shiftKey:true}))
 click('main [data-act="dismiss"]')
 assert.deepEqual(ids(),[1])
 await w.test.drain()
 assert.deepEqual(requests.at(-1),{opName:'patchMany',ids:[3,2],values:{dismissed:true}})
 const d=()=>w.document.dispatchEvent(new w.KeyboardEvent('keydown',{key:'d',bubbles:true}))
 d();assert.deepEqual(ids(),[])
 view('Inbox');assert(!$('.dismissRow'));d();assert(ids().length)
 click('[data-act="more"]');click('#menu [data-act="undismiss"]')
 assert.deepEqual(view(needs),[3])
 assert.deepEqual(errors,[])
 console.log('Follow-up matching, single and bulk dismissal, keyboard and undo passed')
}
run().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>w.close())
