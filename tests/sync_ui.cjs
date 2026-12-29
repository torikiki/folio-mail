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
 // Server folders show unread mail. A collapsed parent includes the subfolders it hides.
 const box=(id,name)=>({id,name,role:'',sep:'/'})
 const mailIn=(id,folder,unread)=>({...state.messages[0],id,folder:'box:2:'+folder,unread})
 state.accounts[0].selected=['INBOX','Office','Office/North','Quiet']
 state.accounts[0].boxes=[state.accounts[0].boxes[0],box('Office','Office'),box('Office/North','Office/North'),box('Quiet','Quiet')]
 state.messages=[mailIn(11,'Office',true),mailIn(12,'Office/North',true),mailIn(13,'Office/North',true),mailIn(14,'Quiet',false)]
 const badge=id=>{
  const row=node('nav').innerHTML.split('<button ').find(x=>x.includes('data-act="view:box:2:'+id+'"'))
  assert(row,id)
  return row.match(/class="count">([^<]*)</)?.[1]
 }
 await t.reload(true)
 assert.equal(badge('Office'),'3')
 assert.equal(badge('Quiet'),'')
 t.action('fold:0')
 assert.equal(badge('Office'),'1')
 assert.equal(badge('Office/North'),'2')
 t.action('view:box:2:Office/North')
 t.action('read:12')
 assert.equal(badge('Office/North'),'1')
 // Right-click a folder to mark it as read, with or without the subfolders. Undo restores the same mail.
 const buttons=[]
 env.document.createElement=()=>{const b={remove(){}};buttons.push(b);return b}
 node('#toast').append=()=>{}
 const context=side=>{
  const row={dataset:{side,group:'tree:2:root'},getBoundingClientRect:()=>({left:0,bottom:0})}
  handlers.contextmenu({target:{closest:q=>q.includes('data-side')?row:null},clientX:1,clientY:1,preventDefault(){}})
  return node('#menu').innerHTML
 }
 const unread=()=>Array.from(t.rows()).filter(m=>m.unread).map(m=>m.id).sort().join()
 const office=['Office','Office/North','Office/North/Deep'],accountBoxes=state.accounts[0]
 accountBoxes.selected=['INBOX',...office,'Office2','Teams/A'];accountBoxes.boxes=[accountBoxes.boxes[0],...[...office,'Office2','Teams/A'].map(x=>box(x,x))]
 state.messages=[mailIn(21,'Office',true),mailIn(22,'Office/North',true),mailIn(23,'Office/North/Deep',true),mailIn(24,'Office2',true),mailIn(25,'Teams/A',true),mailIn(26,'Office',false)]
 await t.reload(true)
 assert.equal(unread(),'21,22,23,24,25')
 t.close()
 let shown=context('view:box:2:Office')
 assert.match(shown,/sidebar:read"/);assert.match(shown,/sidebar:readDeep"/)
 t.action('sidebar:read');await t.drain()
 const last=()=>{const r=requests.filter(r=>r.opName==='patchMany').at(-1);return r.ids.join()+' '+r.values.unread}
 assert.equal(last(),'21 false')
 assert.equal(unread(),'22,23,24,25')
 buttons.at(-1).onclick();await t.drain()
 assert.equal(last(),'21 true')
 assert.equal(unread(),'21,22,23,24,25')
 context('view:box:2:Office');t.action('sidebar:readDeep');await t.drain()
 assert.equal(unread(),'24,25','a similar folder name is not a subfolder')
 assert.doesNotMatch(context('view:box:2:Office'),/sidebar:read/)
 shown=context('branch:2|/Teams')
 assert.doesNotMatch(shown,/sidebar:read"/)
 t.action('sidebar:readDeep');await t.drain()
 assert.equal(unread(),'24')
 // The open folder has the same command above its list.
 t.action('view:box:2:Office2')
 assert.match(node('aside').innerHTML,/data-act="markRead"/)
 t.action('markRead');await t.drain()
 assert.equal(unread(),'')
 assert.doesNotMatch(node('aside').innerHTML,/data-act="markRead"/)
 console.log('Sync UI passed')
})().catch(e=>{console.error(e);process.exitCode=1})
`
eval(s)
