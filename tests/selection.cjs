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
 confirm:()=>true,setTimeout(){},clearTimeout(){},console}
const ui=fs.readFileSync(path.join(__dirname,'../app/ui.js'),'utf8')
vm.runInNewContext(ui.slice(0,ui.lastIndexOf('start().catch('))+`
 globalThis.test={hydrate,render,action,ids:()=>Array.from(picked),getSel:()=>sel,drain:()=>pending}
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
 console.log('Selection handlers passed')
})().catch(err=>{console.error(err);process.exitCode=1})
