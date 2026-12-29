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
 console.log('Selection handlers passed')
})().catch(err=>{console.error(err);process.exitCode=1})
