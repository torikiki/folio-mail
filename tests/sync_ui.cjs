// Exercise the real renderer and account / bulk action handlers with an isolated mailbox.
const fs0=require('node:fs')
let s=fs0.readFileSync(__dirname+'/selection.cjs','utf8').split('function click(act')[0]
 .replace('return {innerHTML','return {focus(){},innerHTML')
 .replace('hydrate,render,action','hydrate,render,action,setup,reload,close,reviewChanges,rows:()=>mail')
s+=`
;(async()=>{
 const state={instance:'test',cursor:3,full:true,deleted:[],windows:false,pending:0,settings:{},accounts:[
 {id:2,address:'me@demo.test',kind:'imap',name:'Test',twoWay:true,selected:['INBOX','Office'],boxes:[
 {id:'INBOX',role:'Inbox',name:'Inbox'},{id:'Office',role:'',name:'Office'}]}],messages:[1,2].map(id=>({
 id,acct:2,folder:'Inbox',stamp:2000000000-id,title:'Email '+id,body:'Body',files:[],name:'Chris',address:'chris@example.com',unread:true,remote:true
 }))}
 const replies=[state,{...state,cursor:4,full:false,deleted:[1],messages:[{...state.messages[1],flag:true}]}]
 env.fetch=async(_,init)=>{const r=JSON.parse(init.body);requests.push(r);return {ok:true,json:async()=>({result:r.opName==='state'?replies.shift():true})}}
 await t.reload(true)
 t.setup(2)
 assert.match(node('#shade').innerHTML,/Two-way IMAP sync/)
 assert.match(node('#shade').innerHTML,/id="verifiedMoves"/)
 assert.doesNotMatch(node('#shade').innerHTML,/id="verifiedMoves" checked/)
 assert.match(node('#shade').innerHTML,/id="twoWay" checked/)
 t.close()
 t.action('settings')
 assert.match(node('#shade').innerHTML,/Pending sync/)
 t.close()
 t.action('chooseMove')
 assert.match(node('#shade').innerHTML,/customMove:box:2:Office/)
 t.action('customMove:box:2:Office')
 await t.drain()
 assert.equal(requests.at(-1).values.folder,'box:2:Office')
 await t.reload()
 assert.equal(requests.at(-1).cursor,3)
 assert.equal(t.rows().length,1)
 assert.equal(t.rows()[0].flag,true)
 env.fetch=async(_,init)=>{const r=JSON.parse(init.body);requests.push(r)
 return {ok:true,json:async()=>({result:r.opName==='changes'?[{acct:2,source:'INBOX',field:'folder',value:'Archive',ticket:'123',attemptedTarget:'<Test>'}]:r.opName==='state'?state:[]})}}
 await t.reviewChanges()
 assert.match(node('#shade').innerHTML,/INBOX → Archive/)
 assert.match(node('#shade').innerHTML,/keepLocal:123/)
 assert.match(node('#shade').innerHTML,/&lt;Test&gt;/)
 t.action('keepLocal:123')
 await new Promise(resolve=>setImmediate(resolve))
 assert.ok(requests.some(r=>r.opName==='keepLocal'&&r.ticket==='123'))
 console.log('Sync UI passed')
})().catch(e=>{console.error(e);process.exitCode=1})
`
eval(s)
