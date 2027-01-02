// Run the real mail list and input handlers with a minimal DOM and local transport stub.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict')
const handlers={},nodes={},requests=[]
function stub(){
 return {innerHTML:'',value:'',scrollTop:0,style:{setProperty(){}},classList:{add(){},remove(){},toggle(){},contains(){return false}},
  querySelector:node,contains:()=>false,scrollIntoView(){},closest:()=>null,getBoundingClientRect:()=>({left:0,bottom:0})}
}
function node(k){return nodes[k]??=stub()}
const env={location:{hash:''},sessionStorage:{getItem(){}},innerWidth:1350,innerHeight:900,window:{},
 document:{body:stub(),documentElement:stub(),querySelector:node,querySelectorAll:()=>[],addEventListener:(k,fn)=>handlers[k]=fn},
 fetch:async(_,init)=>{requests.push(JSON.parse(init.body));return {ok:true,json:async()=>({result:true})}},
 setTimeout(){},clearTimeout(){},console}
// This DOM has no layout. Answer yes here. interface.cjs uses the real confirmation.
const ui=fs.readFileSync(path.join(__dirname,'../app/ui.js'),'utf8').replace('function ask(','const ask=async()=>true;function realAsk(')
vm.runInNewContext(ui.slice(0,ui.lastIndexOf('start().catch('))+`
 globalThis.test={hydrate,render,action,replyAllCc,ids:()=>Array.from(picked),getSel:()=>sel,drain:()=>pending}
})()`,env)
const t=env.test, ids=()=>Array.from(t.ids()).sort((a,b)=>a-b)
function click(act,mods={}){
 const el=stub()
 el.dataset={act}
 el.classList.contains=k=>k==='entry'&&/^(read|bundle):/.test(act)
 el.closest=()=>el
 handlers.click({target:el,preventDefault(){},...mods})
}
function key(key,shiftKey=false){handlers.keydown({target:stub(),key,shiftKey,preventDefault(){}})}
function setup(grouped=false){
 t.hydrate({accounts:[{id:1,name:'Local',address:'me@test.local'}],messages:[1,2,3,4,5].map(id=>({
  id,acct:1,folder:'Inbox',stamp:2000000000-id,title:'Email '+(grouped&&id===3?2:id),body:'Body',files:[],name:'Chris',address:'chris@example.com',unread:true,flag:id%2===1
 }))})
 t.action('view:Inbox')
}
;(async()=>{
 setup()
 click('read:2');click('read:5',{shiftKey:true})
 assert.deepEqual(ids(),[2,3,4,5])
 assert.equal(node('aside').innerHTML.match(/aria-pressed="true"/g).length,4)
 assert.match(node('main').innerHTML,/4 messages selected/)
 key('ArrowUp',true);assert.deepEqual(ids(),[2,3,4])
 click('read:1',{shiftKey:true});assert.deepEqual(ids(),[1,2])
 click('read:5',{ctrlKey:true});click('read:2',{ctrlKey:true});assert.deepEqual(ids(),[1,5])
 click('bulk:Archive');await t.drain()
 assert.deepEqual(requests.at(-1),{opName:'patchMany',ids:[1,5],values:{folder:'Archive',wakeAt:0}})
 assert.deepEqual(ids(),[])
 setup();click('sort');click('read:5');key('ArrowDown',true);assert.deepEqual(ids(),[4,5])
 key('Escape');assert.equal(t.getSel(),4);assert.deepEqual(ids(),[])
 click('filterBy:Flagged');click('read:5');click('read:1',{shiftKey:true});assert.deepEqual(ids(),[1,3,5])
 click('read:3');assert.deepEqual(ids(),[])
 setup(true);click('read:1');click('read:4',{shiftKey:true});assert.deepEqual(ids(),[1,2,4])
 click('bundle:2');click('read:4',{shiftKey:true});assert.deepEqual(ids(),[2,3,4])
 click('view:Trash');assert.deepEqual(ids(),[])
 // Only the active conversation may be expanded. Preserve selection of its children.
 t.hydrate({accounts:[{id:1,name:'Local',address:'me@test.local'}],
  messages:['Design','Re: Design','Studio','Re: Studio','Dinner'].map((title,i)=>({
   id:i+1,acct:1,folder:'Inbox',stamp:2000000000-i,title,body:'Body',files:[],name:'Chris',address:'chris@example.com'
  }))})
 click('view:Inbox')
 const checkThread=(head,id)=>{
  const html=node('aside').innerHTML
  assert.equal((html.match(/aria-expanded="true"/g)||[]).length,head?1:0)
  assert.equal((html.match(/childMail/g)||[]).length,head?2:0)
  if(head)assert.equal((html.match(/class="avatar"/g)||[]).length,(html.match(/class="entry /g)||[]).length,'conversations and their emails show avatars')
  if(head)assert(html.includes('data-act="bundle:'+head+'" aria-expanded="true"'))
  assert.equal(t.getSel(),id)
  assert.equal((html.match(/aria-pressed="true"/g)||[]).length,1)
 }
 click('bundle:1');checkThread(1,1)
 click('read:2');checkThread(1,2)
 click('bundle:3');checkThread(3,3)
 click('read:4');checkThread(3,4)
 key('ArrowDown');checkThread(null,5)
 click('bundle:3');click('bundle:3');checkThread(null,3)
 click('bundle:1');click('read:5');checkThread(null,5)
 click('bundle:3');click('view:Trash');click('view:Inbox');checkThread(null,1)
 // Reply all removes exact addresses only, never longer ones that contain them.
 const cc=(recipients,cc,to)=>t.replyAllCc({recipients,cc},['','Max@x.test'],to)
 assert.equal(cc('max@x.test, climax@x.test, joe@x.test','','boss@x.test'),'climax@x.test, joe@x.test')
 assert.equal(cc('Max <max@x.test>, "Vale, Ada" <ada@x.test>','Bob <bob@x.test>, ADA@x.test','"Bob" <bob@x.test>'),'"Vale, Ada" <ada@x.test>')
 assert.equal(cc('max@x.test','','boss@x.test'),'')
 // Received mail leads a conversation in the inbox. Replies show when it is open, and never move it.
 const base=2000000000,mail=(id,title,extra={})=>({id,acct:1,folder:'Inbox',stamp:base+id,title,body:'Body',files:[],name:'Chris',address:'chris@example.test',recipients:'me@test.local',mid:'<'+id+'@example.test>',refs:[],...extra})
 const sent=(id,title,recipients,extra={})=>mail(id,title,{folder:'Sent',name:'Me',address:'me@test.local',recipients,...extra})
 const load=(...messages)=>t.hydrate({accounts:[{id:1,name:'Local',address:'me@test.local'}],messages:messages.sort((a,b)=>b.stamp-a.stamp)})
 const shown=()=>[...node('aside').innerHTML.matchAll(/data-act="((?:read|bundle):\d+)"/g)].map(x=>x[1])
 const inbox=(...messages)=>{load(...messages);click('view:Inbox');return shown()}
 const invoice=mail(1,'Invoice'),lunch=mail(2,'Lunch',{name:'Bea',address:'bea@example.test'})
 const reply=sent(3,'Re: Invoice','chris@example.test',{refs:['<1@example.test>']})
 assert.deepEqual(inbox(invoice,lunch,reply),['read:2','bundle:1'])
 assert.match(node('aside').innerHTML,/class="ell subject">Chris</)
 click('bundle:1');assert.deepEqual(shown(),['read:2','bundle:1','read:3','read:1']);assert.equal(t.getSel(),1)
 // An answer moves the conversation up and becomes its top line.
 const answer=mail(4,'Re: Invoice',{refs:['<1@example.test>','<3@example.test>']})
 assert.deepEqual(inbox(invoice,lunch,reply,answer),['bundle:4','read:2'])
 // A copy to yourself is in the inbox, but is not received mail either.
 assert.deepEqual(inbox(invoice,lunch,reply,{...reply,id:5,folder:'Inbox'}),['read:2','bundle:1'])
 assert.deepEqual(inbox(lunch,sent(3,'Holiday','me@test.local',{folder:'Inbox'})),['read:3','read:2'])
 // The same subject alone does not make a conversation.
 const other=mail(5,'Invoice',{name:'Dan',address:'dan@example.test'})
 assert.deepEqual(inbox(invoice,sent(3,'Invoice','dan@example.test')),['read:1'])
 assert.deepEqual(inbox(invoice,sent(3,'Invoice','chris@example.test')),['read:1'])
 assert.deepEqual(inbox(invoice,other),['read:5','read:1'])
 assert.deepEqual(inbox(invoice,{...other,title:'Re: Invoice',refs:['<1@example.test>']}),['bundle:5'])
 assert.deepEqual(inbox(invoice,{...other,title:'Parking',refs:['<1@example.test>']}),['read:5','read:1'])
 // Replies without usable headers go by the person, in both directions.
 assert.deepEqual(inbox(invoice,other,sent(6,'Re: Invoice','Chris <CHRIS@example.test>',{refs:['<gone@example.test>']})),['read:5','bundle:1'])
 assert.deepEqual(inbox(sent(1,'Question','dan@example.test, bea@example.test'),mail(2,'R: Question',{address:'Bea@example.test'}),mail(3,'Question')),['read:3','bundle:2'])
 // New mail can link a conversation to an older message. It stays open at the same message.
 const second=mail(3,'Re: Invoice',{refs:['<1@example.test>']})
 inbox(invoice,lunch,second);click('bundle:3');click('read:1')
 load(invoice,lunch,second,mail(4,'Re: Invoice',{refs:['<1@example.test>','<0@example.test>']}));t.render()
 assert.deepEqual(shown(),['bundle:4','read:4','read:3','read:1','read:2']);assert.equal(t.getSel(),1)
 console.log('Selection handlers passed')
})().catch(err=>{console.error(err);process.exitCode=1})
