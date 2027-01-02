(()=>{
'use strict'
const apiKey=location.hash.slice(1)||sessionStorage.getItem('folio-token')||''
if(location.hash){sessionStorage.setItem('folio-token',apiKey);history.replaceState(null,'','/')}
const accounts=['All accounts'],addresses=[''],team=[],mail=[]
const palette=[['#383551','#c2b9f1'],['#253e39','#93cdbb'],['#433431','#edb29e'],['#293850','#a2c2eb'],['#423047','#dbaddb'],['#3c3a2a','#d7c78d']]
const labels={'Work':'#ac97e8','Projects':'#7abfaf','Orders':'#dca66e','Finance':'#7ca9e3'}
let plainOnly=false
let boxes=[],options={},windows=false,syncing=false,statusText='Local',folderNames={},calendarSeq=0
let saving=false,dirty=false,autoTimer,pending=Promise.resolve()
async function api(opName,data={},attempt=0){
 let res
 try{res=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Folio':apiKey},body:JSON.stringify({...data,opName})})}
 catch{
  const safe=['state','progress','ping','detail','history','searchBody'].includes(opName)
  if(safe&&attempt<2){await delay(400*(attempt+1));return api(opName,data,attempt+1)}
  throw Error(safe?'Cannot reach Folio. Reopen Start Folio if this continues.':'Connection interrupted. Check the result before retrying. For sent mail check Outbox.')
 }
 if(!res.ok)throw Error('Session expired. Reopen Folio from the launcher.')
 const r=await res.json();if(r.error)throw Error(r.error);return r.result
}
const TODAY='follow:today'
// The list of one contact is the folder person: and the address.
const PERSON='person:',addressBook=new Map()
const contactAt=k=>addressBook.get(k.slice(PERSON.length))
const pretty=k=>k===TODAY?'Today':folderNames[k]||(k.startsWith('smart:')?k.slice(6):k.startsWith(PERSON)?team[contactAt(k)]?.[0]||k.slice(PERSON.length):k)
const localKey=d=>d.getFullYear()+'-'+d.getMonth()+'-'+d.getDate()
const bytes=n=>n<1024?n+' B':n<1048576?Math.ceil(n/1024)+' KB':(n/1048576).toFixed(1)+' MB'
const box=i=>boxes.find(a=>a.id===i)
const byID=id=>mail.find(m=>m.id===+id)
const delay=t=>new Promise(resolve=>setTimeout(resolve,t))

const $=s=>document.querySelector(s), root=$('#app'), main=$('main'), side=$('aside'), nav=$('nav'), query=$('#query'),menu=$('#menu'),shade=$('#shade'),doc=document.documentElement
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const icon=(n,cl='')=>`<svg class="i ${cl}" aria-hidden="true"><use href="#i${n}"/></svg>`
const btn=(n,title,act,cl='')=>`<button title="${esc(title)}" aria-label="${esc(title)}" data-act="${esc(act)}" class="ic ${cl}">${icon(n)}</button>`
const named=(n,title,act,text,cl='')=>`<button title="${esc(title)}" aria-label="${esc(title)}" data-act="${esc(act)}" class="ic named ${cl}">${icon(n)}<span>${esc(text)}</span></button>`
const div='<span class="divider"></span>',grow='<span class="grow"></span>'
const logos=new Map()
const avatar=p=>{let [name,,,co,ic]=team[p],[bg,fg]=palette[team[p][2]]
 const logo=preferences.logos&&co&&logos.get(co.toLowerCase())
 if(logo)return `<span class="avatar logo ${logo.fill?'fill':''}"><img src="${esc(logo.src)}" alt=""></span>`
 return `<span ${co?'data-host="'+esc(co.toLowerCase())+'" data-person="'+p+'"':''} class="avatar" style="--avatar-bg:${bg};--avatar-ink:${fg}">${ic?icon(ic):esc(initials(name))}</span>`}
// Ask only for senders on screen, and never because of junk mail or a search. The list of a contact can hold junk mail.
async function loadLogos(){
 if(mode||!preferences.logos||!preferences.faces||query.value.trim()||folder==='Trash'||folder.startsWith(PERSON)||/spam|junk|indesiderat/i.test(pretty(folder)))return
 const wanted=[...new Set(Array.from(document.querySelectorAll('[data-host]'),n=>n.dataset.host))].filter(h=>!logos.has(h))
 for(const h of wanted)logos.set(h,null)
 // The server checks the saved setting too, so wait until it is stored.
 await pending
 while(wanted.length){
  const batch=wanted.splice(0,8)
  try{for(const [host,logo] of Object.entries(await api('logos',{hosts:batch})||{}))logos.set(host,logo)}
  catch{for(const h of [...batch,...wanted])logos.delete(h);return}
  if(!preferences.logos)return
  for(const n of document.querySelectorAll('[data-host]'))if(logos.get(n.dataset.host)&&team[n.dataset.person])n.outerHTML=avatar(+n.dataset.person)
 }
}
const initials=name=>name.split(/\s+/).map(x=>x.match(/[\p{L}\p{N}]/u)?.[0]).filter(Boolean).slice(0,2).join('').toUpperCase()||'?'
const mark=l=>l?`<span class="label" style="--color:${labels[l]}">${esc(l)}</span>`:''
const folders={Inbox:'Inbox',Drafts:'FilePenLine',Sent:'Send',Snoozed:'Clock3',Archive:'Archive',Trash:'Trash2'}
const views={Unread:'Mail','Needs attention':'ListChecks','Waiting for reply':'Hourglass',Flagged:'Flag',Newsletters:'Newspaper',Attachments:'Paperclip'}
const custom={},modes=['Mail','Calendar','Contacts']
let folder='Inbox',mode=0,acct=0,sel=0,filter='All mail',reverse=false,visible=[],expanded=new Set(),brief=false,toastTimer,activeDraft=null,src=null,month=new Date().getMonth(),year=new Date().getFullYear()
let preferences={theme:'Dark',density:'Compact',size:'Small',faces:true,autoImages:false,logos:false}

// Interface and message text, in pixels.
const textSizes={'Extra small':[11,12],Small:[12,13],Standard:[13,14],Large:[14,16]}
function apply(){
 document.body.classList.toggle('light',preferences.theme==='Light')
 const {density,size}=preferences
 document.body.classList.toggle('tight',density==='Dense')
 document.body.classList.toggle('roomy',density==='Relaxed')
 const [ui,body]=textSizes[size]||textSizes.Small
 doc.style.setProperty('--size',ui+'px')
 doc.style.setProperty('--body',body+'px')
}
apply()
const narrow=()=>window.innerWidth<=800
document.body.classList.toggle('mini',innerWidth<=970)
$('#toggle').innerHTML=btn('PanelLeft','Toggle sidebar','toggle')
$('#askSlot').innerHTML=btn('Sparkles','Ask mail · Ctrl Shift K','askMail','accent')
$('#glass').innerHTML=icon('Search','small')
$('#settings').innerHTML=btn('Settings','Appearance and shortcuts','settings')
const current=()=>mail.find(m=>m.id===sel)
const put=(el,html)=>{el.innerHTML=html}
query.title='Press Enter to ask a question. Try from:anna, has:attachment, filename:pdf, is:unread, after:2026-01-01 or an exact phrase in quotes.'
// Addresses that no person reads or writes from, in English and Italian.
const robot=/not?reply|(?:^|[^a-z]|do)not?[^a-z]reply|non.?rispond|notifications?@|(?:^|[^a-z])(?:notific(?:a|he)|alerts?|avvis[io]|mailer-daemon|postmaster|bounces?)(?:[+._-][^@]*)?@/i
const fromPerson=m=>!m.out&&!m.news&&!m.automated&&!robot.test(m.address)
function match(m,key,search=''){
 if(acct&&acct!==m.acct)return false
 if(key.startsWith('smart:')&&!search)return !!smartState?.found.has(m.id)&&!['Trash','Drafts'].includes(m.folder)
 if(key==='Ask mail'&&!search)return !!askState?.found?.has(m.id)
 if(search||Object.hasOwn(custom,key)){
  const q=(search||custom[key]).toLowerCase()
  const tokens=q.match(/(?:[^\s"]+|"[^"]*")+/g)||[]
  return tokens.every(raw=>{
   const term=raw.replaceAll('"',''),j=term.indexOf(':'),k=term.slice(0,j),value=term.slice(j+1)
   if(j>0){
    if(k==='from')return (m.name+' '+m.address).toLowerCase().includes(value)
    if(k==='to')return (m.recipients+' '+m.cc).toLowerCase().includes(value)
    if(k==='subject')return m.title.toLowerCase().includes(value)
    if(k==='filename')return m.files.some(([n])=>n.toLowerCase().includes(value))
    if(k==='has'&&value==='attachment')return !!m.files.length
    if(k==='is'&&value==='unread')return m.unread
    if(k==='is'&&value==='flagged')return m.flag
    if(k==='after'||k==='before'){const t=new Date(value+'T00:00:00').getTime();return k==='before'?m.stamp*1000<t:m.stamp*1000>=t}
   }
   m.index??=[m.title,m.body,m.address,m.name,m.recipients,m.cc,...m.files.map(f=>f[0])].join(' ').toLowerCase()
   return m.index.includes(term)||(m.label||'').toLowerCase().includes(term)||(m.lazy&&m.body.length>=320&&bodyMatches(term,m.id))
  })
 }
 if(Object.hasOwn(folders,key))return m.folder===key
 if(['Trash','Drafts'].includes(m.folder))return false
 // Everything from a contact and to them, once, even when several folders hold a copy.
 if(key.startsWith(PERSON)){
  const who=key.slice(PERSON.length)
  return !m.mirror&&(m.out?m.sentTo.includes(who):m.address.toLowerCase()===who)
 }
 switch(key){
  case 'Unread':return m.unread&&!m.out
  case TODAY:return !!todayGroup(m)
  // A promise is in an email I sent, and it is still something for me to do.
  case 'Needs attention':return m.tracked&&(!m.out||m.promise)&&!m.dismissed&&!m.mirror&&canTrack(m)
  case 'Waiting for reply':return m.out&&m.waits&&!m.dismissed&&!m.mirror&&canTrack(m)
  case 'Flagged':return m.flag
  case 'Newsletters':return m.news
  case 'Attachments':return m.files.length>0
  default:return m.label===key
 }
}
let treeNodes=[],openGroup=null,groups=new Map()
function unreadByFolder(){
 const counts=new Map()
 for(const m of mail)if(m.unread)counts.set(m.folder,(counts.get(m.folder)||0)+1)
 return counts
}
// Unread mail in one sidebar folder. With deep, it also covers the subfolders, including collapsed ones.
function unreadIn(key,deep=false){
 const keys=new Set()
 if(key.startsWith('view:')){
  const k=key.slice(5)
  if(!Object.hasOwn(folders,k)||k==='Drafts')return []
  keys.add(k)
 }
 const [,id,path]=/^(?:view:box|branch):(\d+)[:|]([^]*)$/.exec(key)||[]
 const b=deep&&id&&box(+id)
 if(b){
  const selected=new Set(b.selected),own=b.boxes.find(f=>f.id===path)
  for(const f of b.boxes){
   const sep=f.sep??'/',parent=key.startsWith('branch:')?path.slice(sep.length):own?.name
   if(sep&&parent&&!f.role&&selected.has(f.id)&&f.name.startsWith(parent+sep))keys.add('box:'+b.id+':'+f.id)
  }
 }
 return mail.filter(m=>m.unread&&keys.has(m.folder)&&(!acct||m.acct===acct))
}
function saveUnread(ids,unread){
 pending=pending.then(()=>api('patchMany',{ids,values:{unread}})).then(queued=>{if(queued)queueSync()}).catch(e=>{
  failure(e)
  setTimeout(()=>reload(true).catch(failure),0)
 })
}
function markRead(rows){
 if(!rows.length)return
 const ids=new Set(rows.map(m=>m.id))
 const set=unread=>{
  for(const m of mail)if(ids.has(m.id))m.unread=unread
  saveUnread([...ids],unread);render()
 }
 set(false)
 undoToast(ids.size+(ids.size===1?' message':' messages')+' marked as read',()=>set(true))
}
function folderTree(unread){
 treeNodes=[]
 // A collapsed folder includes the unread mail of the subfolders it hides.
 const total=(node,deep)=>(node.f?unread.get('box:'+node.b.id+':'+node.f.id)||0:0)+(deep?[...node.children.values()].reduce((n,x)=>n+total(x,true),0):0)
 let out=''
 const accounts=boxes.filter(b=>b.kind==='imap'&&(!acct||acct===b.id))
 for(const b of accounts){
  const root=new Map(),selected=new Set(b.selected)
  for(const f of b.boxes||[]){
   if(f.role||!selected.has(f.id))continue
   const sep=f.sep??'/',parts=sep?f.name.split(sep):[f.name]
   let children=root,node,path=''
   for(const name of parts){
    path+=sep+name
    if(!children.has(name))children.set(name,{name,key:b.id+'|'+path,b,children:new Map()})
    node=children.get(name);children=node.children
   }
   node.f=f
  }
  function draw(children,depth,parent='root'){
   let html=''
   const group='tree:'+b.id+':'+parent
   const sorted=[...children.values()].sort((a,b)=>a.name.localeCompare(b.name))
   const nodes=new Map(sorted.map(node=>[node.f?'view:box:'+b.id+':'+node.f.id:'branch:'+node.key,node]))
   for(const key of ordered(group,[...nodes.keys()])){
    const node=nodes.get(key)
    const i=treeNodes.push(node)-1,open=(options.openFolders||[]).includes(node.key),has=node.children.size>0
    const id=node.f?'box:'+b.id+':'+node.f.id:''
    html+=`<div class="treeLine" ${sideAttr(key,group)} data-node="${i}" style="--indent:${Math.min(depth,6)*12}px">${has?btn(open?'ChevronDown':'ChevronRight',open?'Collapse':'Expand','fold:'+i):'<span class="space"></span>'}<button class="navrow ${id&&folder===id&&!mode?'on':''}" data-act="${id?'view:'+esc(id):'fold:'+i}" title="${esc(node.f?.name||node.name)}">${icon('Folder')}<span class="ell">${esc(node.name)}</span>${grow}<span class="count">${total(node,!open)||''}</span></button></div>`
    if(has&&open)html+=draw(node.children,depth+1,node.key)
   }
   return html
  }
  out+=`<div class="section" ${sideAttr("folders","sections")}><span class="ell">${accounts.length>1?esc(b.name):'Folders'}</span>${grow}${btn('Plus','Manage folders','folders:'+b.id,'small')}</div>`+draw(root,0)
 }
 return out
}
function folderDialog(i,target=''){
 const b=box(i)
 if(!b.unlocked){toast('Unlock this account in Settings first.');return}
 modal('Folders · '+b.name,`<label><span>Parent or folder</span><select id="targetFolder"><option value="">Top level</option>${b.boxes.map(f=>`<option value="${esc(f.id)}" ${target===f.id?'selected':''}>${esc(f.name)}</option>`).join('')}</select></label>
 ${textField('New folder','folderName','','Folder name')}
 <p class="tip">Changes apply to your mail server on all devices. Only empty custom folders without subfolders can be deleted.</p>
 <div class="flex">${button('Refresh','folderOp:refresh')}${button('Delete selected','folderOp:delete')}${grow}${button('Cancel','close')}${button('Create','folderOp:create',true)}</div>`)
 const select=$('#targetFolder')
 select.dataset.account=i
 select.onchange=()=>{
  const f=b.boxes.find(f=>f.id===select.value)
  $('[data-act="folderOp:delete"]').disabled=!f||!!f.role||!!f.protected
 }
 select.onchange()
}
async function folderOp(op,el){
 const field=$('#targetFolder'),account=+field.dataset.account,target=field.value,name=$('#folderName').value
 if(op==='delete'&&!await ask('Delete “'+field.selectedOptions[0].textContent+'” from '+box(account).address+' on the mail server? This cannot be undone.','Delete'))return
 const dialog=field.closest('.modal')
 dialog.inert=true
 try{
  const created=await api('folders',{account,target,name,action:op,confirm:op==='delete'?target:''})
  close();await reload()
  if(created){
   const f=box(account).boxes.find(f=>f.id===created)
   if(f){
    const sep=f.sep??'/',parts=sep?f.name.split(sep):[f.name]
    let path='',open=new Set(options.openFolders||[])
    for(const n of parts.slice(0,-1)){path+=sep+n;open.add(account+'|'+path)}
    options.openFolders=[...open];persist();change(f.role||'box:'+account+':'+created)
   }
  }else if(folder.startsWith('box:')&&!folders[folder])change('Inbox')
  toast(op==='create'?'Folder created':op==='delete'?'Folder deleted':'Folders refreshed')
 }finally{dialog.inert=false}
}
// Mail with the same key shares one row in the list. See groupMessages.
function groupKey(m){
 return m.conversation??JSON.stringify([m.acct,m.id])
}


// Sidebar identities are independent of display order, account filters and expansion.
const sideGroups=['mail','ai','folders','labels','views']
const followKeys=[TODAY,'Needs attention','Waiting for reply']
const sideNames={mail:'Mailboxes',ai:'AI Smart Views',folders:'Folders',views:'More views',labels:'Labels',pins:'Pinned'}
let sideRows=new Map(),sideLists=new Map(),sideContext=null,dragRow=null
const sidePrefs=()=>options.sidebar||{}
function ordered(group,keys){
 const wanted=new Set(keys),stored=sidePrefs().order?.[group]||[]
 const result=[...stored.filter(id=>wanted.delete(id)),...wanted]
 sideLists.set(group,result)
 return result
}
function sideAttr(key,group){
 return `data-side="${esc(key)}" data-group="${esc(group)}" draggable="true"`
}
function sectionHead(key,text,add=''){
 return `<div class="section" ${sideAttr(key,'sections')}><span class="ell">${esc(text)}</span>${grow}${add}</div>`
}
function sidebarContent(line,unread){
 sideRows=new Map();sideLists=new Map()
 const pins=new Set(sidePrefs().pins||[])
 const register=(key,name,render,item=null)=>{
  sideRows.set(key,{name,render,item})
  return key
 }
 const group=(id,keys)=>ordered(id,keys.filter(k=>!pins.has(k))).map(k=>sideRows.get(k).render(id)).join('')
 const rows=(id,obj)=>group(id,Object.keys(obj).filter(k=>!k.startsWith('box:')).map(k=>
  register('view:'+k,pretty(k),g=>line(k,id==='labels'?null:obj[k],g))))
 const mailRows=rows('mail',folders)
 const aiRows=group('ai',smartQuestions().map((item,i)=>{
  const key=(starters.includes(item)?'starter:':'saved:')+item.name
  return register(key,item.name,g=>`<button class="navrow ${!mode&&!query.value&&folder==='smart:'+item.name?'on':''}" ${sideAttr(key,g)} data-act="smartRun:${i}" title="${esc(item.name+' · '+item.q)}">${icon('ListFilter')}<span class="ell">${esc(item.name)}</span></button>`,item)
 }))
 for(const f of Object.keys(folderNames)){
  const id='view:'+f
  if(!acct||f.startsWith('box:'+acct+':'))register(id,pretty(f),g=>line(f,'Folder',g))
 }
 const follow=group('follow',followKeys.map(k=>register('view:'+k,pretty(k),g=>line(k,k===TODAY?'CalendarDays':views[k],g))))
 const more=sidePrefs().more===true
 const tree=folderTree(unread)
 // Views people made themselves and the open one stay visible when the rest is folded away.
 const moreRows=group('views',Object.keys(views).filter(k=>!followKeys.includes(k)).map(k=>[k,register('view:'+k,pretty(k),g=>line(k,views[k],g))])
  .filter(([k])=>more||Object.hasOwn(custom,k)||!mode&&folder===k).map(([,key])=>key))
 const blocks={
  mail:sectionHead('mail','Mailboxes')+mailRows,
  ai:sectionHead('ai','AI Smart Views',btn('Plus','New AI Smart View','askNew','small'))+aiRows,
  folders:tree,
  labels:sectionHead('labels','Labels',btn('Plus','Add label','label','small'))+rows('labels',labels),
  views:`<div class="section" ${sideAttr('views','sections')}><button class="moreViews" data-act="moreViews" aria-expanded="${more}" title="${more?'Hide':'Show'} more views">${icon(more?'ChevronDown':'ChevronRight')}<span class="ell">More views</span></button>${grow}${btn('Plus','Add smart view','smart view','small')}</div>`+moreRows
 }
 const pinned=[...pins].filter(k=>sideRows.has(k))
 sideLists.set('pins',pinned)
 const top=pinned.length?`<div class="section" data-side="pins" data-group="top">${icon('Pin','small')}<span>Pinned</span></div>`+pinned.map(k=>sideRows.get(k).render('pins')).join(''):''
 return top+follow+ordered('sections',sideGroups.filter(k=>blocks[k])).map(k=>blocks[k]).join('')
}
function saveSide(prefs,key,group){
 options.sidebar=prefs
 persist();navigation()
 if(key){
  const found=Array.from(nav.querySelectorAll('[data-side]')).find(el=>el.dataset.side===key&&el.dataset.group===group)
  found?.scrollIntoView?.({block:'nearest'})
 }
}
function reorderSide(group,key,target){
 const ids=[...(sideLists.get(group)||[])],from=ids.indexOf(key),to=ids.indexOf(target)
 if(from<0||to<0||from===to)return
 ids.splice(from,1);ids.splice(to,0,key)
 const prefs={...sidePrefs()}
 // Preserve entries hidden by the current account filter.
 const prior=group==='pins'?prefs.pins:prefs.order?.[group]
 const visible=new Set(ids),queue=[...ids]
 const order=[...(prior||[]).map(k=>visible.has(k)?queue.shift():k),...queue].filter(Boolean)
 if(group==='pins')prefs.pins=order
 else prefs.order={...prefs.order,[group]:order}
 saveSide(prefs,key,group)
}
function sideMenu(el,anchor){
 const {side:key,group}=el.dataset,row=sideRows.get(key)
 const ids=sideLists.get(group)||[],i=ids.indexOf(key)
 const items=[]
 sideContext={key,group}
 const option=(title,act,ic)=>items.push([title,'sidebar:'+act,ic])
 const own=unreadIn(key).length,all=unreadIn(key,true).length
 if(own)option('Mark all as read','read','MailOpen')
 if(all>own)option(own?'Mark all as read, with subfolders':'Mark subfolders as read','readDeep','MailOpen')
 const pinned=sidePrefs().pins?.includes(key)
 if(row)option(pinned?'Unpin from top':'Pin to top',pinned?'unpin':'pin','Pin')
 if(i>0)option('Move up','up','ChevronUp')
 if(i>=0&&i<ids.length-1)option('Move down','down','ChevronDown')
 if(row?.item)option('Delete AI Smart View','delete','Trash2')
 if(key.startsWith('view:box:'))option('Manage folder','manage','Folder')
 if(sidePrefs().hidden?.length)option('Restore built-in AI views','restore','RotateCcw')
 option('Reset sidebar order','reset','Rows3')
 menu.contextId=null;menu.anchor=el
 pop(anchor,items,row?.name||sideNames[key])
}
function forgetSide(key,prefs){
 return {...prefs,pins:(prefs.pins||[]).filter(k=>k!==key),
  order:Object.fromEntries(Object.entries(prefs.order||{}).map(([g,keys])=>[g,keys.filter(k=>k!==key)]))}
}
async function removeQuestion(item){
 if(!item||!await ask('Delete “'+item.name+'” from AI Smart Views? Your email stays untouched.','Delete'))return
 if(folder==='smart:'+item.name)change('Inbox')
 const builtIn=starters.includes(item)
 const key=(builtIn?'starter:':'saved:')+item.name
 const prefs=forgetSide(key,sidePrefs())
 if(builtIn)prefs.hidden=[...(prefs.hidden||[]),item.name]
 else options.smartQuestions=savedQuestions().filter(x=>x!==item)
 saveSide(prefs)
 if($('#askText'))smartActions()
 toast('View removed')
}
async function sideAction(cmd){
 if(!sideContext)return
 const {key,group}=sideContext,prefs={...sidePrefs()},ids=sideLists.get(group)||[]
 sideContext=null
 if(cmd==='up'||cmd==='down')return reorderSide(group,key,ids[ids.indexOf(key)+(cmd==='up'?-1:1)])
 if(cmd==='read'||cmd==='readDeep')return markRead(unreadIn(key,cmd==='readDeep'))
 if(cmd==='delete')return removeQuestion(sideRows.get(key)?.item)
 if(cmd==='manage'){
  const [,,id,...path]=key.split(':')
  return folderDialog(+id,path.join(':'))
 }
 if(cmd==='reset'){
  if(!await ask('Restore the original section order and remove all pins? Saved views and email will stay.','Reset'))return
  delete prefs.pins;delete prefs.order
 }else if(cmd==='restore')prefs.hidden=[]
 else if(cmd==='pin')prefs.pins=[key,...(prefs.pins||[]).filter(k=>k!==key)]
 else if(cmd==='unpin')prefs.pins=(prefs.pins||[]).filter(k=>k!==key)
 saveSide(prefs,key,cmd==='pin'?'pins':group)
 if(cmd==='pin'||cmd==='reset')nav.scrollTop=0
}
function clearSideDrag(){
 dragRow=null
 nav.querySelectorAll('.dropBefore,.dropAfter').forEach(el=>el.classList.remove('dropBefore','dropAfter'))
}
document.addEventListener('dragstart',e=>{
 const item=e.target.closest('nav [data-side][draggable]')
 if(!item)return
 dragRow={...item.dataset}
 e.dataTransfer.effectAllowed='move'
 e.dataTransfer.setData('text/plain','Folio sidebar')
})
document.addEventListener('dragover',e=>{
 if(!dragRow)return
 const item=e.target.closest('nav [data-side]')
 nav.querySelectorAll('.dropBefore,.dropAfter').forEach(el=>el.classList.remove('dropBefore','dropAfter'))
 if(!item||item.dataset.group!==dragRow.group||item.dataset.side===dragRow.side)return
 e.preventDefault()
 const ids=sideLists.get(dragRow.group)
 item.classList.add(ids.indexOf(item.dataset.side)<ids.indexOf(dragRow.side)?'dropBefore':'dropAfter')
})
document.addEventListener('drop',e=>{
 if(!dragRow)return
 e.preventDefault()
 const item=e.target.closest('nav [data-side]'),{side,group}=dragRow
 clearSideDrag()
 if(item?.dataset.group===group)reorderSide(group,side,item.dataset.side)
})
document.addEventListener('dragend',clearSideDrag)

function navigation(){
 $('#modes').innerHTML=['Mail','CalendarDays','Users'].map((ic,i)=>btn(ic,modes[i],'mode:'+i,i===mode?'on':'')).join('')
 const unread=unreadByFolder()
 const line=(k,ic,group)=>{
 let n=[TODAY,'Inbox','Unread','Drafts','Needs attention','Waiting for reply','Snoozed'].includes(k)?mail.filter(m=>match(m,k)&&(k!=='Inbox'||m.unread)).length:k.startsWith('box:')?unread.get(k)||0:0
 return `<button ${sideAttr("view:"+k,group)} class="navrow ${mode===0&&!query.value&&folder===k?'on':''}" data-act="view:${esc(k)}" title="${esc(pretty(k))}">${ic?icon(ic):`<i class="dot" style="--color:${labels[k]}"></i>`}<span class="ell">${esc(pretty(k))}</span>${grow}${followBadges(k,n)}</button>`}
 const pos=nav.scrollTop
 nav.innerHTML=`<div class="navhead"><button data-act="accounts">${icon('Layers')}<span class="ell">${esc(accounts[acct])}</span>${icon('ChevronDown')}</button>${btn('SquarePen','New message (C)','compose','compose')}</div>`+sidebarContent(line,unread)+`<div class="foot"><button class="grow syncFoot" data-act="syncInfo" title="Sync details"><i class="dot ${syncing?'active':syncState.phase==='partial'?'warn':''}"></i><span class="ell">${esc(statusText)}</span></button>${btn("RefreshCw","Sync all unlocked accounts","sync",syncing?"spin":"")}${btn('Rows3','Display density','density')}</div>`
 nav.scrollTop=pos
}
const pre=m=>m.body.slice(0,500).replace(/^Hi [^,]*,\s*/,'').replace(/\s+/g,' ')
// IDs survive mailbox reloads. The anchor stays fixed when a range reverses.
let anchor=null,picked=new Set()
function clearRange(){anchor=null;picked.clear()}
function selectTo(id,extend,add=false){
 const end=visible.findIndex(x=>x.id===id)
 if(end<0)return
 if(anchor===null)anchor=sel
 let start=visible.findIndex(x=>x.id===anchor)
 if(start<0){anchor=id;start=end}
 if(extend){
  if(!add)picked.clear()
  for(let n=Math.min(start,end);n<=Math.max(start,end);n++)picked.add(visible[n].id)
 }else{
  if(!picked.size)picked.add(sel)
  if(picked.has(id)&&picked.size>1)picked.delete(id)
  else picked.add(id)
  anchor=id
 }
 sel=picked.has(id)?id:Array.from(picked).at(-1)
 if(!picked.has(anchor))anchor=sel
 expanded.clear();brief=false;render()
 side.querySelector('.chosen[data-act="read:'+sel+'"],.chosen[data-act="bundle:'+sel+'"]')?.scrollIntoView({block:'nearest'})
}
function movable(rows){
 const b=box(rows[0]?.acct)
 if(!b?.twoWay||!rows.every(r=>r.remote&&r.acct===b.id&&!r.wake&&r.folder!=='Drafts'))return []
 return b.boxes.filter(f=>!f.role&&b.selected.includes(f.id)).map(f=>[''+f.name,'customMove:box:'+b.id+':'+f.id,'Folder'])
}
function moveOption(rows){
 return movable(rows).length?[['Move to folder…','chooseMove','Folder']]:[]
}
function followView(){
 return !mode&&!query.value.trim()&&(folder===TODAY||folder==='Needs attention'||folder==='Waiting for reply')
}
function dismissOption(){
 return followView()?[['Dismiss','dismiss','Check']]:[]
}
function saveDismissal(ids,dismissed){
 pending=pending.then(()=>api('patchMany',{ids,values:{dismissed}})).catch(e=>{
  failure(e)
  setTimeout(()=>reload(true).catch(failure),0)
 })
}
function dismiss(rows){
 if(!followView()||!rows.length||rows.some(m=>!m||!match(m,folder)))return
 const ids=new Set(rows.map(m=>m.id))
 const idx=visible.indexOf(current())
 if(ids.has(sel)){
  const next=visible.slice(idx+1).find(m=>!ids.has(m.id))||visible.slice(0,idx).findLast(m=>!ids.has(m.id))
  sel=next?.id??-1;expanded.clear();brief=false
 }
 // Cover cached local and IMAP copies, never the next message in the thread.
 const mids=new Set(rows.filter(m=>m.mid).map(m=>m.acct+'|'+m.mid.toLowerCase()))
 for(const m of mail){
  if(m.mid&&mids.has(m.acct+'|'+m.mid.toLowerCase())&&m.folder!=='Drafts')ids.add(m.id)
  if(ids.has(m.id))m.dismissed=true
 }
 saveDismissal([...ids],true)
 clearRange();render()
 if(!current())root.classList.remove('reading')
 undoToast((rows.length===1?'Dismissed':rows.length+' dismissed')+' from '+pretty(folder),()=>{
  for(const m of mail)if(ids.has(m.id))m.dismissed=false
  saveDismissal([...ids],false)
  render()
 })
}
function undoToast(text,revert){
 toast(text)
 const undo=document.createElement('button')
 undo.textContent='Undo'
 undo.onclick=()=>{
  clearTimeout(toastTimer);$('#toast').style.display='none';undo.remove()
  revert()
 }
 $('#toast').append(undo)
 clearTimeout(toastTimer)
 toastTimer=setTimeout(()=>{$('#toast').style.display='none';undo.remove()},8000)
}
function bulkOptions(){
 const rows=visible.filter(m=>picked.has(m.id))
 const options=[...dismissOption(),['Mark read','bulk:read','MailOpen'],['Mark unread','bulk:unread','Mail'],
  rows.every(m=>m.flag)?['Remove flags','bulk:unflag','Flag']:['Flag','bulk:flag','Flag'],
  ['Label','bulk:label','Tag'],...moveOption(rows)]
 if(!rows.every(m=>m.folder==='Archive'))options.push(['Archive','bulk:Archive','Archive'])
 if(rows.some(m=>m.folder!=='Inbox'))options.push(['Move to inbox','bulk:Inbox','Inbox'])
 if(!rows.every(m=>m.folder==='Trash'))options.push(['Move to trash','bulk:Trash','Trash2'])
 return options
}
function bulkReader(){
 const items=bulkOptions()
 main.innerHTML=`<div class="tools">${btn('ArrowLeft','Back to list','back','back')}<strong role="status">${picked.size} messages selected</strong>${grow}${button('Clear selection','clearRange')}</div>
 <div class="scroll"><div class="page"><div class="bulkActions">${items.map(([name,act,ic])=>`<button class="secondary" data-act="${act}">${icon(ic)}${esc(name)}</button>`).join('')}</div>
 <p class="meta">Two-way accounts also apply read, flag and move actions on the server. Only highlighted messages are included. Expand a conversation to select its other messages.</p>
 <p class="meta">Shift-click to extend · Ctrl-click to toggle · Esc to clear</p></div></div>`
}
function applyBulk(op,el,label,sure=false){
 if(picked.size<2)return
 if(op==='label'){
  pop(el,[...Object.keys(labels).map(l=>[l,'bulkLabel:'+l,'Tag']),['No label','bulkLabel:','X']],'Label selected messages')
  return
 }
 const values={read:{unread:false},unread:{unread:true},flag:{flag:true},unflag:{flag:false},tag:{label}}[op]
   ||(['Archive','Inbox','Trash'].includes(op)||op.startsWith('box:')?{folder:op,wakeAt:0}:null)
 if(!values)return
 const ids=[...picked]
 if(!ids.length)return
 if(op==='Trash'&&!sure){
  ask('Move '+ids.length+' messages to Trash? This also applies on the server for two-way accounts.','Move to Trash').then(ok=>{if(ok)applyBulk(op,el,label,true)}).catch(failure)
  return
 }
 // Send one atomic change. Keep the normal local update queue in order.
 for(const m of visible)if(picked.has(m.id)){
  Object.assign(m,values)
  if(values.folder)m.wake=''
 }
 pending=pending.then(()=>api('patchMany',{ids,values})).then(queued=>{if(queued)queueSync();toast(ids.length+(queued?' updated · sync pending':' messages updated in Folio'))}).catch(e=>{
  failure(e)
  setTimeout(()=>reload().catch(failure),0)
 })
 clearRange();expanded.clear();brief=false;render()
 if(!current())root.classList.remove('reading')
}
function accountColor(id){
 const colors=['#8a79dc','#17a38a','#dd8151','#438bd0','#c76899','#b29730','#658f42']
 const key=String(id??'local')
 const hash=Number.isInteger(id)?id:Array.from(key).reduce((n,c)=>(n*31+c.charCodeAt(0))>>>0,0)
 return colors[hash%colors.length]
}
function accountBadge(m){
 if(acct||boxes.length<2||m.acct===1)return ''
 const name=accounts[m.acct]||'Local'
 const label=boxes.some(b=>b.id!==m.acct&&b.name===name)?addresses[m.acct]:name
 return '<span class="accountBadge ell" title="'+esc(addresses[m.acct]||name)+'" style="border-color:'+accountColor(m.acct)+'">'+esc(label)+'</span>'
}
// The list scrolls as one. Only the rows near the view are in the page, in blocks of 50.
// Blocks further away keep their height, so the scroll bar shows the whole folder.
const BLOCK=50
let blocks=[],blockHeights=[],blockLook='',blockTimer=0,rowHigh={}
// Remember each guess. A guess that changes between two drawings would move the list.
function blockHigh(i){
 const {size}=blocks[i],old=blockHeights[i]
 if(old?.size===size)return old.high
 return measured(i,Math.round(size*(rowHigh.look===blockLook?rowHigh.px:preferences.density==='Dense'?56:80)))
}
function measured(i,high){
 blockHeights[i]={high,size:blocks[i].size}
 return high
}
function fillBlocks(){
 const pane=side.querySelector('.scroll')
 if(!pane?.querySelectorAll||!pane.clientHeight)return
 // A filled block can change height and bring the next one into view, so look again.
 for(let turn=0;turn<4;turn++){
  let changed=false
  for(const el of pane.querySelectorAll('.block')){
   const i=+el.dataset.block,b=blocks[i],top=el.offsetTop-pane.scrollTop,high=el.offsetHeight
   const near=top<pane.clientHeight*2.5&&top+high>-pane.clientHeight*1.5
   if(b.filled){measured(i,high);if(b.size===BLOCK)rowHigh={look:blockLook,px:high/BLOCK}}
   if(near&&!b.filled){
    el.innerHTML=b.html();el.style.height='';b.filled=changed=true
    measured(i,el.offsetHeight)
    // Keep what is in view still when rows above it turn out taller or shorter.
    if(top+high<=0)pane.scrollTop+=el.offsetHeight-high
   }else if(b.filled&&!b.keep&&(top>pane.clientHeight*4||top+high<-pane.clientHeight*3)){
    el.style.height=high+'px';el.innerHTML='';b.filled=false
   }
  }
  if(!changed)return
  loadLogos().catch(failure)
 }
}
function list(reset){
 const canDismiss=followView()
 const q=query.value.trim(),old=reset?0:side.querySelector('.scroll')?.scrollTop||0
 visible=mail.filter(m=>match(m,folder,q)&&(filter==='All mail'||(filter==='Unread'?m.unread:filter==='Flagged'?m.flag:m.files.length)))
 const person=folder.startsWith(PERSON)&&!q
 const group=!q&&Object.hasOwn(folders,folder)&&!['Trash','Drafts','Snoozed'].includes(folder)
 groups=new Map()
 const map=new Map()
 for(const m of visible){
  const key=group?groupKey(m):m.id
  if(!map.has(key))map.set(key,{key,head:m,items:[]})
  map.get(key).items.push(m)
 }
 if(!q&&folder==='Inbox'&&filter==='All mail'){
  for(const m of mail)if(m.folder==='Sent')map.get(groupKey(m))?.items.push(m)
 }
 let rows=Array.from(map.values())
 // Keep child messages available to a range selection, even across a thread boundary.
 const openRow=map.get(openGroup)
 if(reset||!openRow||openRow.items.length<2||!openRow.items.some(m=>m.id===sel||picked.has(m.id)))openGroup=null
 for(const row of rows){
  if(row.items.length>1){
   row.items.sort((a,b)=>b.stamp-a.stamp||b.id-a.id)
   // Only received mail leads a conversation in the inbox. Sent replies show when it is open.
   row.head=(folder==='Inbox'&&(row.items.find(m=>!m.out)||row.items.find(m=>m.folder==='Inbox')))||row.items[0]
   groups.set(row.head.id,row)
  }
  row.open=row.key===openGroup
  row.pin=row.items.some(x=>x.pin)
 }
 // Follow-ups with a due date come first, soonest at the top.
 const today=folder===TODAY&&!q,byDue=canDismiss&&(today||rows.some(r=>r.head.due))
 rows.sort((a,b)=>(today?todayGroups.indexOf(todayGroup(a.head))-todayGroups.indexOf(todayGroup(b.head)):0)||Number(b.pin)-Number(a.pin)||(byDue?(a.head.due||'9999').localeCompare(b.head.due||'9999'):0)||b.head.stamp-a.head.stamp||b.head.id-a.head.id)
 if(reverse)rows.reverse()
 visible=rows.flatMap(r=>r.open?r.items:[r.head])
 if(reset)clearRange()
 if(picked.size){
  const shown=new Set(visible.map(m=>m.id))
  for(const id of picked)if(!shown.has(id))picked.delete(id)
  if(!picked.has(anchor))anchor=null
  if(picked.size&&!picked.has(sel))sel=picked.values().next().value
 }
 if(reset||!visible.some(m=>m.id===sel)){sel=visible[0]?.id??-1;anchor=null}
 const name=q?'Search results':pretty(folder)
 const pos=Math.max(0,rows.findIndex(r=>r.items.some(m=>m.id===sel)))
 const look=[preferences.density,preferences.size,preferences.faces,side.offsetWidth].join()
 if(reset||look!==blockLook)blockHeights=[]
 blockLook=look
 function entry(m,row=null,child=false){
  const many=row&&row.items.length>1,sent=m.out
  const label=sent?'To '+(m.to||team[m.p][0]):m.name||m.address
  const heading=many?m.title:label
  const second=many?label:m.title
  const tags=canDismiss?followTags(m,today):''
  const active=(!many||!row.open)&&(picked.size?picked.has(m.id):sel===m.id)
  return `<div tabindex="0" role="button" aria-pressed="${active}" class="entry ${child?'childMail':''} ${(many?row.items.some(x=>x.unread):m.unread)?'unread':''} ${active?'chosen':''}" data-act="${many?'bundle':'read'}:${m.id}" ${many?'aria-expanded="'+row.open+'"':''}>
 ${preferences.faces?avatar(m.p):''}<div class="grow"><div class="byline"><span class="ell name">${esc(heading)}</span>${accountBadge(m)}${many?'<span class="threadnum">'+row.items.length+icon(row.open?'ChevronDown':'ChevronRight')+'</span>':''}${grow}${m.pin?icon("Pin","accent"):""}${m.files.length?icon('Paperclip','meta'):''}${m.flag?btn('Flag','Remove flag','flag:'+m.id,'gold'):''}<time title="${m.day} · ${m.time}">${byDue?(m.day==='Today'?m.time:m.day):(child?m.day+' · ':'')+m.time}</time></div>
 ${tags?'<div class="tagged"><div class="ell subject">'+esc(second)+'</div>'+tags+'</div>':'<div class="ell subject">'+esc(second)+'</div>'}${child?'':'<div class="ell snippet">'+esc(m.partial?"Header only · "+bytes(m.partial):pre(m))+'</div>'}</div>${canDismiss?btn('Check','Dismiss from '+pretty(folder)+' (D)','dismiss:'+m.id,'dismissRow'):''}</div>`
 }
 const dated=row=>today?todayGroup(row.head):byDue?dueGroup(row.head.due):row.head.day
 const draw=from=>()=>{
 let text='',last=from?dated(rows[from-1]):''
 rows.slice(from,from+BLOCK).forEach(row=>{
  const date=dated(row)
  if(date!==last){text+='<div class="group">'+date+'</div>';last=date}
  text+=entry(row.head,row)
  if(row.open&&row.items.length>1)text+=row.items.map(m=>entry(m,null,true)).join('')
 })
 return text
 }
 blocks=[]
 for(let from=0;from<rows.length;from+=BLOCK)blocks.push({html:draw(from),size:Math.min(BLOCK,rows.length-from),keep:pos>=from&&pos<from+BLOCK})
 const view=side.querySelector('.scroll')?.clientHeight||900
 let y=0
 const text=blocks.map((b,i)=>{
  const high=blockHigh(i)
  b.filled=b.keep||y<old+view*2.5&&y+high>old-view*1.5
  y+=high
  return `<div class="block" data-block="${i}"${b.filled?'':` style="height:${high}px"`}>${b.filled?b.html():''}</div>`
 }).join('')

 side.innerHTML=`<div class="panehead">${person&&picked.size<2?btn('ChevronLeft','Back to Contacts','contacts'):''}<h2 class="ell">${picked.size>1?picked.size+' selected':esc(name)}</h2>${picked.size>1?btn('Ellipsis','Selection actions','bulkMenu')+btn('X','Clear selection','clearRange'):'<span class="count">'+rows.length+'</span>'}${grow}${!q&&picked.size<2&&unreadIn('view:'+folder).length?btn('MailOpen','Mark all as read','markRead'):''}${btn('ListFilter','Filter · '+filter,'filter',filter==='All mail'?'':'on')}${btn(reverse?'ArrowUpNarrowWide':'ArrowDownWideNarrow','Reverse order','sort',reverse?'on':'')}</div>`+(filter!=='All mail'?`<button class="option on" data-act="filterBy:All mail">${filter}${grow}${icon('X','small')}</button>`:'')+(today?todayTools():canDismiss?followTools():smartView()&&!q?smartTools():person?personTools():'')+`<div class="scroll">${text||'<div class="empty">'+(today&&filter==='All mail'?icon('CircleCheck')+'Nothing to do today':icon('Inbox')+'No matching mail'+(canDismiss&&filter==='All mail'?'<p class="tip">'+(folder==='Waiting for reply'?'Right-click a sent email and choose Track reply.':'Right-click a received email and choose Needs attention.')+'</p>':''))+'</div>'}</div>`
 const pane=side.querySelector('.scroll')
 pane.scrollTop=old
 pane.onscroll=()=>{if(!blockTimer)blockTimer=requestAnimationFrame(()=>{blockTimer=0;fillBlocks()})}
 fillBlocks()
}

function personTools(){
 const p=contactAt(folder)
 return p===undefined?'':`<div class="followTools"><div class="flex"><span class="meta grow">${esc(team[p][1])}</span><button class="secondary" data-act="write:${p}">${icon('SquarePen')}Write email</button></div></div>`
}
function displayMessage(source,body){
 if(source?.lazy){readBody(source);return '<div class="copy meta" data-copy="'+source.id+'">Loading message…</div>'}
 if(source&&!plainOnly&&showsDesign(source)){
  const page=mailPage(source)
  return '<div class="copy designed" data-copy="'+source.id+'">'+(page.blocked?imageButton(source):'')+'<iframe class="mailFrame'+(page.dark?' dark':'')+'" title="Message" sandbox="allow-same-origin" data-frame="'+source.id+'"'+(page.blocked?' data-blocked':'')+' style="height:'+(frameHeights.get(source.id)||320)+'px" srcdoc="'+esc(page.html)+'"></iframe></div>'
 }
 if(source&&!plainOnly&&(source.rich||source.html)){
  const content=formatted(source.rich||source.html,source,!!source.key)
  if(content.includes('<img ')||content.replace(/<[^>]*>/g,'').trim())return '<div class="copy rich">'+content+'</div>'
 }
 return '<div class="copy">'+body.split('\n\n').map(x=>'<p>'+esc(x)+'</p>').join('')+'</div>'
}
function reader(){
 readMessage()
 main.querySelectorAll?.('.mailFrame').forEach(fitFrame)
}
function readMessage(){
 if(picked.size>1)return bulkReader()
 const m=current()
 if(!m){
  main.innerHTML=followView()?'<div class="empty">'+icon(folder==='Waiting for reply'?'Hourglass':'Check')+'<h2>'+esc(pretty(folder))+'</h2><p>'+(filter!=='All mail'?'No tracked mail matches your filter.':folder===TODAY?'Nothing is due, and no follow-up needs you now.':folder==='Waiting for reply'?'Choose Track reply on a sent message.':'Choose Needs attention on a received message.')+'</p>'+button('Review with AI','reviewStart')+'</div>':welcome()
  return
 }
 const idx=visible.indexOf(m),out=m.out,draft=!!m.key
 const toolbar=btn('ArrowLeft','Back to list','back','back')+named(m.folder==='Archive'?'Inbox':'Archive',m.folder==='Archive'?'Move to inbox':'Archive (E)','archive',m.folder==='Archive'?'To inbox':'Archive')+named('Trash2',m.folder==='Trash'?'Restore':'Move to trash','trash',m.folder==='Trash'?'Restore':'Delete')+btn('Clock3',m.wake?'Unsnooze':'Snooze','snooze')+btn('Flag',m.flag?'Unflag':'Flag','flag',m.flag?'gold':'')+btn('Tag','Label','tag','less')+btn('Ellipsis','More actions','more')+grow+btn('Sparkles','Summarise with local Ollama','summary',brief?'on':'accent')+div+btn('ChevronUp','Previous conversation','prev')+btn('ChevronDown','Next conversation','next')+btn(document.body.classList.contains('focus')?'Minimize2':'Maximize2','Toggle focus mode','focus','optional')
 function message(p,date,body,i){
 const [name,address,,company]=team[p],latest=i===undefined,source=latest?m:m.parents[i]
 if(!latest&&!expanded.has(i))return `<button class="old" data-act="history:${i}">${avatar(p)}<b>${p===-1?'Me':esc(name)}</b><span class="ell grow">${esc(body.replace(/\s+/g,' '))}</span><time>${date}</time></button>`
 return `<article class="message"><div class="info">${avatar(p)}<div class="grow"><div class="ell"><b>${p===-1?'Me':esc(name)}</b> <span class="meta">&lt;${esc(p===-1?addresses[m.acct]:address)}&gt;</span></div><button class="small" data-act="details:${source.id}">to ${p===-1?esc(m.to||team[m.p][0]):'me'} ${icon('ChevronDown')}</button></div><time>${date}</time>${source.partial?'':btn('Code','View source','source:'+source.id)}${latest?'':btn('ChevronUp','Collapse','history:'+i)}</div>
 ${files(source)}${displayMessage(source,latest?body:source.body)}</article>`
 }
 main.innerHTML=`<div class="tools">${toolbar}</div><div class="scroll"><div class="page"><div class="line"><h1>${esc(m.title)}</h1>${mark(m.label)}${followView()?grow+'<button class="dismissMail" data-act="dismiss" title="Dismiss from '+pretty(folder)+' (D)">'+icon("Check")+'Dismiss</button>':trackButton(m)}${dueButton(m)}</div>${m.wake?'<div class="notice">Snoozed until '+m.wake+'</div>':''}${brief?'<div class="summary"><div class="flex">'+icon('Sparkles')+'<b>Local summary</b>'+(m.summaryCut?'<span class="meta">Long conversation. AI did not read all of it.</span>':'')+'</div><div class="summaryText">'+esc(m.summary||pre(m).split(/(?<=[.!?]) /).slice(0,2).join(' '))+'</div></div>':''}<div class="thread">${message(out?-1:m.p,m.day+' · '+m.time,m.partial?'This message is cached as a header only.':m.body)}</div></div></div>
 <div class="replybar"><div class="respond">${draft?`<button class="secondary" data-act="edit">${icon('SquarePen')}Continue draft</button>`:`<button class="secondary" data-act="reply" title="Reply (R)">${icon('Reply')}Reply</button><button class="secondary" data-act="replyall" aria-label="Reply all" title="Reply all">${icon('ReplyAll')}<span>Reply all</span></button><button class="secondary" data-act="forward" aria-label="Forward" title="Forward (F)">${icon('Forward')}<span>Forward</span></button>${grow}${btn('Paperclip','Reply with an attachment','attach')}<button class="secondary" data-act="suggest" aria-label="Draft reply" title="Draft a reply with local Ollama">${icon('Sparkles','accent')}<span>Draft reply</span></button>`}</div></div>`
 main.querySelector('[data-act=prev]').disabled=idx<=0
 main.querySelector('[data-act=next]').disabled=idx>=visible.length-1
}
function render(reset=false){
 mail.sort((a,b)=>b.stamp-a.stamp||b.id-a.id)
 root.classList.toggle('other',!!mode);navigation()
 if(mode)extra();else{list(reset);reader()}
 loadLogos().catch(failure)
}
function change(k,keep=false){
 mode=0;folder=k;brief=false;expanded.clear();filter='All mail';reverse=false
 if(!keep){clearTimeout(liveTimer);query.value=''}
 document.body.classList.remove('focus');root.classList.remove('reading')
 render(true)
}
function read(id){
 clearRange()
 sel=id;let m=current();if(!m)return
 openedMail.add(m.id)
 expanded.clear();brief=false;root.classList.add('reading')
 if(folder!=='Unread'&&filter!=='Unread'&&!/(^|\s)is:unread(\s|$)/i.test(query.value.trim()||custom[folder]||'')&&m.unread){m.unread=false;patch(m,{unread:false})}
 render();side.querySelector('.chosen')?.scrollIntoView({block:'nearest'})
}
function toast(text){clearTimeout(toastTimer);$('#toast').textContent=text;$('#toast').style.display='block';toastTimer=setTimeout(()=>$('#toast').style.display='none',2600)}
function pop(el,items,title){
 menu.innerHTML=(title?'<div class="section">'+esc(title)+'</div>':'')+items.map(([name,action,ic,check])=>`<button data-act="${esc(action)}">${ic?icon(ic):''}<span class="ell">${esc(name)}</span>${grow}${check?icon('Check','accent'):''}</button>`).join('')
 menu.style.display='block'
 const r=el.getBoundingClientRect()
 menu.style.left=Math.max(8,Math.min(innerWidth-menu.offsetWidth-8,r.left))+'px'
 menu.style.top=Math.max(8,Math.min(innerHeight-menu.offsetHeight-8,r.bottom+4))+'px'
}
// Rebuild the parent from current settings. Never retain password fields in a history stack.
let settingsScroll=0
function settingsPage(title,html,parent='settings',wide=false){
 modal(title,html,wide,parent)
}
function modal(title,html,wide=false,parent=''){
 const back=parent?'<button class="settingsBack" data-act="settingsBack:'+parent+'">'+icon('ArrowLeft')+'Back</button>':''
 const previous=shade.querySelector('.modal')
 if(previous?.classList.contains('settingsRoot'))settingsScroll=previous.scrollTop
 if(!shade.innerHTML){src=document.activeElement;settingsScroll=0}
 shade.innerHTML=`<section class="modal ${wide?'wide':''}" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="flex ${parent?'settingsHeader':''}">${back}<h2>${esc(title)}</h2>${grow}${btn('X','Close','close')}</div><hr>${html}</section>`
 shade.style.display='flex'
 shade.querySelector('input,textarea,[contenteditable]')?.focus()
}
function close(){reviewSession=null;shade.style.display='none';shade.innerHTML='';activeDraft=null;src?.focus?.();if(deferredReload){deferredReload=false;reload().catch(failure)}}
// A small confirmation next to the last click, or in the middle for the keyboard.
let lastClick=null,answered=null
document.addEventListener('pointerdown',e=>{lastClick={x:e.clientX,y:e.clientY}},true)
document.addEventListener('keydown',e=>{
 lastClick=null
 if(!answered)return
 e.stopImmediatePropagation()
 if(e.key==='Escape'){e.preventDefault();answered(false)}
 // Holding Ctrl Enter to send must not also answer the question it opened.
 else if(e.key==='Enter'&&(e.repeat||e.ctrlKey||e.metaKey))e.preventDefault()
 else if(e.key==='Tab'){
  e.preventDefault()
  const [no,yes]=$('#sure').querySelectorAll('button')
  ;(document.activeElement===yes?no:yes).focus()
 }
},true)
function ask(text,yes='OK'){
 answered?.(false)
 return new Promise(resolve=>{
  const layer=$('#sure'),back=document.activeElement
  layer.innerHTML='<section role="alertdialog" aria-modal="true" aria-label="Confirm"><p>'+esc(text)+'</p><div class="flex">'+grow+'<button class="secondary">Cancel</button><button class="primary">'+esc(yes)+'</button></div></section>'
  layer.style.display='block'
  const panel=layer.firstElementChild,[no,ok]=layer.querySelectorAll('button')
  const w=panel.offsetWidth,h=panel.offsetHeight
  let x=(innerWidth-w)/2,y=(innerHeight-h)/2
  if(lastClick){
   x=lastClick.x-w/2
   y=lastClick.y+14
   if(y+h>innerHeight-8)y=lastClick.y-h-14
  }
  panel.style.left=Math.max(8,Math.min(innerWidth-w-8,x))+'px'
  panel.style.top=Math.max(8,Math.min(innerHeight-h-8,y))+'px'
  answered=value=>{
   answered=null
   layer.style.display='none';layer.innerHTML=''
   if(back?.isConnected)back.focus?.()
   resolve(value)
  }
  layer.onclick=e=>{
   e.stopPropagation()
   if(e.target===layer||e.target===no)answered(false)
   else if(e.target===ok)answered(true)
  }
  ok.focus()
 })
}
async function reviewChanges(ticket,keep=false){
 const origin=shade.firstElementChild
 if(keep&&!await ask('Keep the folder change only in Folio? This stops the pending move. It cannot undo any change already made on the server.','Keep in Folio'))return
 if(ticket&&!keep&&!await ask('Cancel this pending change and show the last known server state? If the server already applied it, the next sync will reflect that.','Cancel change'))return
 await pending
 const rows=await api(keep?'keepLocal':ticket?'cancelChange':'changes',{ticket})
 if(ticket)await reload()
 const label=r=>r.field==='folder'?(r.source?r.source+' → ':'')+pretty(r.value):r.field==='unread'?(r.value?'Mark unread':'Mark read'):r.field==='flag'?(r.value?'Flag':'Unflag'):'Sent · '+r.value
 if(origin!==shade.firstElementChild)return
 settingsPage('Pending sync',`<p class="tip">Queued message changes and Sent copies. Up to 100 of each are shown. Draft copies are tracked separately in Sync activity.</p>${rows.map(r=>`<div class="section">${esc(box(r.acct)?.name||'')} · ${esc(label(r))}</div><div class="flex"><span class="ell grow">${esc(r.title||'(No subject)')}</span>${r.ticket&&r.field==='folder'?button('Keep local','keepLocal:'+r.ticket):''}${r.ticket?button('Cancel change','cancelChange:'+r.ticket):''}</div>${r.attemptedTarget?'<p class="error">Check webmail for a possible copy in '+esc(r.attemptedTarget)+'. Further moves are paused for this message.</p>':''}`).join('')||'<p>No pending actions or Sent copies.</p>'}<hr>${button('Refresh','changes')}`)
}
async function outbox(){
 const origin=shade.firstElementChild
 const rows=await api('history')
 if(origin!==shade.firstElementChild)return
 settingsPage('Outbox & delivery history',`<p class="tip">Last submission per draft. Failed submissions stay in Drafts. Folio never resends automatically. SMTP acceptance does not guarantee delivery.</p>${rows.map(r=>`<div class="section">${esc(r.status)} · ${esc(new Date(r.stamp*1000).toLocaleString())}</div><b>${esc(r.title||'(No subject)')}</b><p class="meta">${esc(box(r.acct)?.address||'')} · ${esc(r.note)}</p>${r.draftId?button('View draft','open:'+r.draftId):''}`).join('')||'<p>No submissions yet.</p>'}<hr>${button('Refresh','outbox')}`)
}
async function backups(manual=false,plan=null){
 const origin=shade.firstElementChild
 if(manual&&$('#backupNow'))$('#backupNow').disabled=true
 const b=await api('backups',{manual,...plan})
 if(origin!==shade.firstElementChild)return
 const old=b.previous
 settingsPage('Local backups',`<p class="tip">Folio backs up once a day while it is running: settings, drafts, imported mail, labels and follow-ups. After a restore, synced mail downloads again from your server. Copies you make yourself stay until you delete them. Backups contain private data, so avoid shared and cloud folders. See README.txt to restore one.</p>
 ${textField('Backup folder','backupFolder',b.folder,b.default)}
 <p class="tip">Use another drive to protect against a disk failure. In File Explorer, hold Shift, right-click the folder, choose Copy as path and paste it here. Leave blank for the default folder.</p>
 <label><span>Daily copies</span><select id="backupKeep">${[1,2,7].map(n=>`<option value="${n}" ${n===b.keep?'selected':''}>Keep ${n===1?'the latest':'the latest '+n}</option>`).join('')}</select></label>
 <p class="tip">Extra daily copies are deleted after the next daily backup.</p>
 ${checkField('Include all synced mail and attachments','backupFull',b.full)}
 <p class="tip">Each copy is then as large as your whole mailbox. It also holds mail that was deleted from the server after the copy was made.</p>
 <div class="flex"><button class="secondary" data-act="backupSave">Save</button></div><hr>
 ${b.error?'<p class="error">'+esc(b.error)+'</p>':''}<p class="ell" title="${esc(b.directory)}">${esc(b.directory)}</p>${b.copies.map(c=>'<p>'+esc(c.name)+' · '+bytes(c.size)+'</p>').join('')||'<p>No backups here yet.</p>'}
 ${old?'<p class="tip" id="oldBackups">'+old.count+' earlier '+(old.count===1?'copy':'copies')+' ('+bytes(old.size)+') stayed in '+esc(old.directory)+'. You can delete them once a new backup exists.</p>':''}
 <div class="flex">${b.busy?'Backup in progress…':'<button id="backupNow" class="primary" data-act="backupNow">Back up now</button>'}${button('Refresh','backups')}</div>`)
}
function settings(){
 const choices=(key,values)=>values.map(v=>`<button class="secondary ${preferences[key]===v?'on':''}" data-act="${key}:${v}" aria-pressed="${preferences[key]===v}">${v}</button>`).join('')
 modal('Settings',`<div class='flex'><button class='secondary' data-act='manage'>Accounts</button><button class='secondary' data-act='import'>Import .eml</button><button class='secondary' data-act='ai'>Local AI</button><button class='secondary' data-act='calendar'>Calendars</button></div>${desktopMode?button('Desktop settings','desktop'):''}<div class="section">Theme</div><div class="flex">${choices('theme',['Dark','Light'])}</div><div class="section">Density</div><div class="flex">${choices('density',['Dense','Compact','Relaxed'])}</div><div class="section">Text size</div><div class="flex">${choices('size',Object.keys(textSizes))}</div><hr><button class="option" data-act="faces" role="switch" aria-checked="${preferences.faces}">${icon('Users')}Sender avatars${grow}${icon(preferences.faces?'Check':'Minus')}</button>
 <button class="option" data-act="logos" role="switch" aria-checked="${preferences.logos}" aria-describedby="logoNote" ${preferences.faces?'':'disabled'}>${icon('Store')}Company icons${grow}${icon(preferences.logos?'Check':'Minus')}</button>
 <p class="tip" id="logoNote">Folio asks each sender’s website for its icon, once, and keeps it on this computer. The website can see your IP address. Personal addresses keep initials. An icon does not prove that an email is genuine.</p>
 <button class="option" data-act="autoImages" role="switch" aria-checked="${preferences.autoImages}" aria-describedby="imageNote">${icon('FileImage')}Load external images automatically${grow}${icon(preferences.autoImages?'Check':'Minus')}</button>
 <p class="tip" id="imageNote">HTTPS images can tell senders when you open mail. When this is on, images load once you open a message. When off, choose per message.</p><hr><div class="flex">Search ${grow}<kbd>Ctrl K</kbd></div><div class="flex">Compose · Reply · Forward ${grow}<kbd>C</kbd><kbd>R</kbd><kbd>F</kbd></div><div class="flex">Send message ${grow}<kbd>Ctrl Enter</kbd></div><div class="flex">Select a range ${grow}<kbd>Shift + click</kbd></div><div class="flex">Dismiss in follow-up views ${grow}<kbd>D</kbd></div><div class="flex">Navigate messages ${grow}<kbd>↑</kbd><kbd>↓</kbd></div><hr><div class="flex">${button('Outbox','outbox')}${button('Backups','backups')}${button('Pending sync','changes')}</div><div class="flex">${button('Move settings','portable')}${button('Sync activity','syncInfo')}</div><div class="flex"><strong>Folio 0.18.12</strong>${grow}${button('Update','update')}</div><p class="meta">Folio Source-Available License<br>See LICENSE and NOTICE in the Folio folder.<br>Offline cache in SQLite<br>Two-way sync is optional per account. Mail refreshes while Folio is open. Pending server actions and Sent copies · ${pendingCount}</p><div class="flex"><button class="secondary" data-act="quit">Quit Folio</button>${grow}<button class="primary" data-act="close">Done</button></div>`)
 const panel=shade.querySelector('.modal')
 panel.classList.add('settingsRoot')
 panel.scrollTop=settingsScroll
}

const plain=v=>v.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase()
function contactRows(){
 const terms=plain($('#contactSearch').value).split(/\s+/).filter(Boolean)
 const rows=[...correspondents].filter(p=>{const text=plain(team[p][0]+' '+team[p][1]);return terms.every(t=>text.includes(t))})
 $('.contactHead .count').textContent=rows.length
 $('#contactList').innerHTML=rows.map(p=>{
  const [n,a,,co]=team[p]
  return `<button class="contact" data-act="person:${p}">${avatar(p)}<div class="grow"><b>${esc(n)}</b>${esc(a)}</div><span class="meta">${esc(co)}</span>${icon('ChevronRight')}</button>`
 }).join('')||`<div class="empty">${icon('Users')}${terms.length?'No matching contacts':'No contacts yet'}<p class="tip">Newsletters and automated senders are listed only if you have written to them.</p></div>`
}
function extra(){
 const el=$('#extra')
 if(mode===2){
 // Mail can arrive while someone types, so the search field stays and only the list is drawn again.
 if(!$('#contactSearch')){
  el.innerHTML=`<div class="panehead contactHead"><h2>Contacts</h2><span class="count"></span>${grow}<input id="contactSearch" class="field" type="search" aria-label="Search contacts" placeholder="Name or address" autocomplete="off"></div><div id="contactList"></div>`
  $('#contactSearch').oninput=contactRows
 }
 contactRows()
 return
 }
 if(!$('#calGrid')||$('#calGrid').dataset.today!==isoDay())calendarGrid()
 calMonths.forEach((_,k)=>drawMonth(k))
}
// The calendar is one long list of weeks. More weeks are added near either end.
const weekSpan=60,isoDate=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')
const monday=(y,m,d)=>new Date(y,m,d-(new Date(y,m,d).getDay()+6)%7)
const monthTitle=()=>new Date(year,month).toLocaleDateString('en-GB',{month:'long',year:'numeric'})
function calendarGrid(first=monday(year,month,1),offset=0){
 const today=isoDay(),weeks=[]
 for(let w=-weekSpan;w<=weekSpan;w++){
  let cells=''
  for(let n=0;n<7;n++){
   const d=new Date(first.getFullYear(),first.getMonth(),first.getDate()+7*w+n),k=isoDate(d)
   cells+=`<div data-day="${k}" class="cell${k===today?' today':''}${d.getMonth()%2?' odd':''}"><span>${d.getDate()===1?d.toLocaleDateString('en-GB',{day:'numeric',month:'short'}):d.getDate()}</span></div>`
  }
  weeks.push('<div class="calWeek">'+cells+'</div>')
 }
 $('#extra').innerHTML=`<div class="panehead"><h2 id="calTitle">${monthTitle()}</h2>${grow}<button class="secondary" data-act="calendar" id="reviewServer" style="display:none">Review server</button><button class="secondary" data-act="newEvent" id="newEvent" style="display:none">${icon('Plus')}New event</button><button class="secondary" data-act="today">Today</button>${btn("RefreshCw","Refresh calendars","calrefresh")}${btn("Settings","Calendars","calendar")}${btn('ChevronLeft','Previous month','month:-1')}${btn('ChevronRight','Next month','month:1')}</div>
 <div class="weekdays">${['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(d=>'<div class="cell meta">'+d+'</div>').join('')}</div><div id="calGrid" tabindex="0" aria-label="Calendar" data-today="${today}">${weeks.join('')}</div>`
 const grid=$('#calGrid')
 grid.scrollTop=grid.children[weekSpan].offsetTop+offset
 grid.onscroll=calendarScrolled
 calendarButtons()
}
let calTimer
function calendarScrolled(){
 const grid=$('#calGrid'),rows=[...grid.children],middle=grid.scrollTop+grid.clientHeight/2
 const row=rows.findLast(r=>r.offsetTop<=middle)||rows[0],[y,m]=row.lastElementChild.dataset.day.split('-')
 if(+y!==year||+m!==month+1){year=+y;month=m-1;$('#calTitle').textContent=monthTitle()}
 clearTimeout(calTimer)
 calTimer=setTimeout(()=>{
  if(mode!==1||!grid.isConnected)return
  const top=rows.findLast(r=>r.offsetTop<=grid.scrollTop)||rows[0],n=rows.indexOf(top)
  if(n<10||n>rows.length-20){
   const [a,b,c]=top.firstElementChild.dataset.day.split('-'),offset=grid.scrollTop-top.offsetTop,focused=document.activeElement===grid
   calendarGrid(new Date(+a,b-1,+c),offset);calMonths.forEach((_,k)=>drawMonth(k))
   if(focused)$('#calGrid').focus({preventScroll:true})
  }
  loadEvents('scroll').catch(failure)
 },120)
}
function showMonth(y,m){
 const d=new Date(y,m,1);year=d.getFullYear();month=d.getMonth()
 const grid=$('#calGrid'),row=grid?.querySelector('[data-day="'+isoDate(d)+'"]')?.parentElement
 if(row){grid.scrollTop=row.offsetTop;$('#calTitle').textContent=monthTitle();loadEvents('scroll').catch(failure)}
 else{calendarGrid();calMonths.forEach((_,k)=>drawMonth(k));loadEvents('scroll').catch(failure)}
}
function action(a,el){
 const [k,...rest]=a.split(':'),v=rest.join(':'),m=current(),i=visible.indexOf(m)
 const densities=['Dense','Compact','Relaxed']
 if(handleLive(k,v,el,m))return
 switch(k){
 case 'toggle':document.body.classList.toggle('mini');rememberLayout();break
 case 'accounts':pop(el,[[accounts[0],'account:0','Layers',!acct],...boxes.filter(b=>b.id!==1).map(b=>[b.name,'account:'+b.id,'Mail',acct===b.id]),['Manage accounts','manage','Settings'],['Import .eml','import','FolderOpen']],'Mailboxes');break
 case 'account':acct=+v;change('Inbox');break
 case 'chooseMove':{
  const rows=picked.size>1?visible.filter(t=>picked.has(t.id)):[m]
  modal('Move on server',movable(rows).map(([name,a])=>'<button class="option" data-act="'+esc(a)+'">'+esc(name)+'</button>').join(''))
  break
 }
 case 'customMove':{
  const rows=picked.size>1?visible.filter(t=>picked.has(t.id)):[m]
  if(!movable(rows).some(x=>x[1]===a))return
  close()
  if(rows.length>1)applyBulk(v,el);else move(v)
  break
 }
 case 'markRead':markRead(unreadIn('view:'+folder));break
 case 'dismiss':dismiss(v?[byID(v)]:picked.size>1?visible.filter(t=>picked.has(t.id)):[m]);break
 case 'bulk':applyBulk(v,el);break
 case 'bulkLabel':applyBulk('tag',el,v);break
 case 'bulkMenu':if(picked.size>1)pop(el,bulkOptions(),picked.size+' selected');break
 case 'clearRange':clearRange();render();break
 case 'mode':clearRange();mode=+v;document.body.classList.remove('focus');root.classList.remove('reading');query.value='';if($('#contactSearch'))$('#contactSearch').value='';render();if(mode===1)loadEvents('auto').catch(failure);break
 // Back from the list of one contact. The search and the place in the list stay.
 case 'contacts':clearRange();mode=2;document.body.classList.remove('focus');root.classList.remove('reading');render();break
 case 'month':showMonth(year,month+(+v));break
 case 'today':showMonth(new Date().getFullYear(),new Date().getMonth());break

 case 'view':change(v);if(v===TODAY)loadToday().catch(failure);if(innerWidth<581)document.body.classList.add('mini');break
 case 'bundle':{
  const row=groups.get(+v)
  if(!row)break
  // When the previous thread folds above the pointer, keep this header in place if possible.
  const top=openGroup!==null&&openGroup!==row.key?el?.getBoundingClientRect?.().top:null
  clearRange();expanded.clear();brief=false
  openGroup=openGroup===row.key?null:row.key
  sel=row.head.id;openedMail.add(sel)
  render()
  if(top!=null){
   const header=side.querySelector('[data-act="bundle:'+sel+'"]')
   if(header)side.querySelector('.scroll').scrollTop+=header.getBoundingClientRect().top-top
  }
  side.querySelector('.chosen')?.scrollIntoView({block:'nearest'})
  break
 }
 case 'read':read(+v);break
 case 'back':root.classList.remove('reading');break
 case 'sort':reverse=!reverse;render(true);break
 case 'filter':pop(el,['All mail','Unread','Flagged','With attachments'].map((l,i)=>[l,'filterBy:'+l,['Inbox','Mail','Flag','Paperclip'][i],l===filter]),'Filter');break
 case 'filterBy':filter=v;brief=false;expanded.clear();render(true);break
 case 'prev':case 'next':{let dest=visible[i+(k==='prev'?-1:1)];if(dest)read(dest.id);break}

 case 'tag':pop(el,[...Object.keys(labels).map(l=>[l,'setlabel:'+l,'Tag',m.label===l]),['No label','setlabel:','X',!m.label]],'Label');break

 case 'more':pop(el,[[plainOnly?'Formatted message':'Plain text','plain','TextAlignStart'],...(!plainOnly&&m.rich&&!m.key?[[showsDesign(m)?'Simple view':'Original design','design','Newspaper'],...(showsDesign(m)&&preferences.theme!=='Light'?[[lightMail.has(m.id)?'Dark colours':'Original colours','colours',lightMail.has(m.id)?'Moon':'Sun']]:[])]:[]),...(m.partial?[]:[['View source','source:'+m.id,'Code']]),[m.pin?'Unpin':'Pin','pin','Pin'],[m.muted?'Unmute':'Mute','muted','BellOff'],[m.unread?'Mark as read':'Mark unread','unread','Mail'],...trackingOption(m),['Move to inbox','restore','Inbox'],...moveOption([m]),['Label','tag','Tag'],[m.folder==='Trash'?'Restore':'Move to trash','trash','Trash2']]);break

 case 'focus':document.body.classList.toggle('focus');reader();break
 case 'history':if(expanded.has(+v))expanded.delete(+v);else{expanded.add(+v);openedMail.add(current()?.parents[+v]?.id)}reader();break

 case 'format':$('#body').focus();document.execCommand(v);markDirty();break
 case 'upload':$('#upload').click();break


 case 'settingsBack':action(v,el);break
 case 'settings':settings();break
 case 'density':if(!v){pop(el,densities.map(x=>[x,'density:'+x,'Rows3',preferences.density===x]),'Display density');break}
 case 'theme':case 'size':case 'faces':if(k==='faces')preferences.faces=!preferences.faces;else preferences[k]=v;apply();persist();render();if(shade.innerHTML)settings();break
 case 'smart view':case 'label':modal('New '+k,`<label><span>Name</span><input maxlength="36" id="newname"></label>${k==='label'?'':'<label><span>Contains</span><input id="match" placeholder="Sender, keyword or file name"></label>'}<hr><div class="flex">${grow}<button class="primary" data-act="create:${k}">Create</button></div>`);break
 case 'create':{let n=$('#newname').value.trim(),q=$('#match')?.value.trim();if(!n||n==='Ask mail'||n.startsWith("box:")||n.startsWith('smart:')||n.startsWith(PERSON)||n===TODAY||n in views||n in labels||n in folders||q===''){toast('Enter a unique name and complete all fields');break}if(q){views[n]='Search';custom[n]=q}else labels[n]='#c596b5';persist();close();change(n);break}
 }
}
// Leave browser clipboard and accessibility actions intact on inputs, links and selections.
document.addEventListener('contextmenu',e=>{
 if(shade.innerHTML||e.target.closest('input,textarea,select,[contenteditable],a'))return
 const sideEl=e.target.closest('nav [data-side]')
 if(sideEl){
  e.preventDefault()
  sideMenu(sideEl,e.clientX||e.clientY?{getBoundingClientRect:()=>({left:e.clientX,bottom:e.clientY-4})}:sideEl)
  return
 }
 const node=e.target.closest('[data-node]')
 if(node){
  e.preventDefault()
  const t=treeNodes[+node.dataset.node]
  if(t?.f)folderDialog(t.b.id,t.f.id)
  else action('fold:'+node.dataset.node)
  return
 }
 const entry=e.target.closest('.entry')
 if(!entry&&!e.target.closest('main .page'))return
 if(!entry&&window.getSelection()?.toString())return
 const m=entry?byID(entry.dataset.act.split(':')[1]):current()
 if(!m)return
 e.preventDefault()
 if(picked.size>1&&picked.has(m.id)){
  menu.contextId=sel
  menu.anchor={getBoundingClientRect:()=>({left:e.clientX,bottom:e.clientY-4})}
  pop(menu.anchor,bulkOptions(),picked.size+' selected')
  return
 }
 if(m.id!==sel){clearRange();sel=m.id;expanded.clear();brief=false;render()}
 const point={getBoundingClientRect:()=>({left:e.clientX,bottom:e.clientY-4})}
 menu.anchor=point
 menu.contextId=m.id
 const reply=m.key?[['Edit draft','edit','SquarePen']]:m.partial?[['Download message','body:'+m.id,'Download']]:[['Reply','reply','Reply'],['Reply all','replyall','ReplyAll'],['Forward','forward','Forward']]
 pop(point,[...trackingOption(m),...reply,...moveOption([m]),[m.unread?'Mark read':'Mark unread','unread','MailOpen'],
  [m.flag?'Remove flag':'Flag','flag','Flag'],[m.pin?'Unpin':'Pin','pin','Pin'],
  [m.wake?'Unsnooze':'Snooze','snooze','Clock3'],['Label','tag','Tag'],
  [m.folder==='Archive'?'Move to inbox':'Archive','archive','Archive'],
  [m.folder==='Trash'?'Restore':'Move to trash','trash','Trash2']])
})


// A click rebuilds the navigation and message list. Measure the old selection
// first, then animate only the accent and the control that received the click.
let trail=null
function selectionPoint(el,mailRow){
 if(!el)return null
 const r=(mailRow?el:el.querySelector('.i,.dot')||el).getBoundingClientRect()
 const bounds=el.closest('nav,.scroll,#modes').getBoundingClientRect()
 const x=r.left+(mailRow?2:r.width/2),y=r.top+r.height/2
 return r.width&&x>=bounds.left&&x<=bounds.right&&y>=bounds.top&&y<=bounds.bottom?{x,y}:null
}
function flowBetween(from,to,mailRow){
 if(!from||!to)return
 const dx=to.x-from.x,dy=to.y-from.y,d=Math.hypot(dx,dy)
 if(d<5)return
 const height=mailRow?4:12,stretch=Math.min(d+height,mailRow?86:100)
 const drop=document.createElement('div')
 drop.className='flowTrail'
 drop.setAttribute('aria-hidden','true')
 drop.style.cssText='left:'+from.x+'px;top:'+from.y+'px;height:'+height+'px;width:'+height+'px'
 document.body.append(drop)
 trail=drop
 const frame=(offset,progress,length,thickness,opacity)=>({
  offset,opacity,transform:'translate(-50%,-50%) rotate('+Math.atan2(dy,dx)+'rad) translateX('+(d*progress)+'px) scale('+(length/height)+','+thickness+')'
 })
 const motion=drop.animate([
  frame(0,0,height,1,.28),frame(.36,.42,stretch,.65,.48),
  frame(.69,.94,height*1.7,.84,.52),frame(.84,1,height*.92,1.15,.28),frame(1,1,height*1.5,1.5,0)
 ],{duration:240+Math.min(96,d*.32),easing:'cubic-bezier(.27,.05,.22,1)'})
 motion.onfinish=motion.oncancel=()=>{drop.remove();if(trail===drop)trail=null}
}
function clickFeedback(el,event){
 const previous=trail
 trail=null
 if(!window.matchMedia||window.matchMedia('(prefers-reduced-motion: reduce)').matches||!el.animate){
  previous?.remove()
  return
 }
 const kind=el.dataset.act.split(':')[0],mailRow=kind==='read'||kind==='bundle'
 const selector=mailRow?'aside .entry.chosen':kind==='view'?'nav .navrow.on':kind==='mode'?'#modes .on':null
 const interrupted=previous?.getBoundingClientRect()
 previous?.remove()
 if(!selector)return
 const from=interrupted&&previous.dataset.track===selector?
  {x:interrupted.left+interrupted.width/2,y:interrupted.top+interrupted.height/2}:selectionPoint($(selector),mailRow)
 const old=el.getBoundingClientRect()
 const x=event.detail?event.clientX-old.left:old.width/2,y=event.detail?event.clientY-old.top:old.height/2
 return ()=>{
  const target=$(selector)
  if(!target)return
  const to=selectionPoint(target,mailRow)
  if(!to)return
  flowBetween(from,to,mailRow)
  if(trail)trail.dataset.track=selector
  const button=kind==='bundle'?side.querySelector('[data-act="bundle:'+sel+'"]'):target
  if(!button)return
  const ripple=document.createElement('i')
  ripple.className='flowRipple'
  ripple.setAttribute('aria-hidden','true')
  ripple.style.left=x+'px';ripple.style.top=y+'px'
  button.append(ripple)
  const wave=ripple.animate([
   {transform:'translate(-50%,-50%) scale(.06)',opacity:.32},
   {transform:'translate(-50%,-50%) scale(1)',opacity:0}
  ],{duration:340,easing:'cubic-bezier(.18,.6,.35,1)'})
  wave.onfinish=wave.oncancel=()=>ripple.remove()
  if(!mailRow)button.querySelector('.i,.dot')?.animate([
   {transform:'scale(.84)'},{transform:'scale(1.09)',offset:.55},{transform:'scale(1)'}
  ],{duration:260,easing:'ease-out'})
 }
}

document.addEventListener('pointerdown',e=>{if(!menu.contains(e.target))menu.style.display='none'})
document.addEventListener('click',e=>{
 const el=e.target.closest('[data-act]')
 if(el){
  if(!mode&&el.classList.contains('entry')&&(e.shiftKey||e.ctrlKey||e.metaKey)){
   e.preventDefault();menu.contextId=null;menu.style.display='none'
   selectTo(+el.dataset.act.split(':')[1],e.shiftKey,e.ctrlKey||e.metaKey)
   return
  }
  if(menu.contains(el)&&menu.contextId&&menu.contextId!==sel){menu.style.display='none';return}
  if(!menu.contains(el))menu.contextId=null
  const feedback=clickFeedback(el,e)
  const origin=menu.contains(el)?menu.anchor:el;menu.style.display='none';menu.anchor=origin
  action(el.dataset.act,origin||el)
  feedback?.()
 }
 else if(e.target===shade&&!activeDraft)close()
})
// Avoid launching a full-text scan for every word of an Ask Mail question.
let liveTimer
const isQuestion=q=>/^(?:search for|find|look for|look up|show me|who|what|can you|could you|cerca|trova|trovami|mostrami|chi|qual[e]?)\s/i.test(q)
query.oninput=()=>{
 clearTimeout(liveTimer)
 const q=query.value.trim()
 if(isQuestion(q)){clearTimeout(searchTimer);searchQueue.clear();searchResults.clear();return}
 if(!q)change(folder,true)
 else liveTimer=setTimeout(()=>change(folder,true),150)
}
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'){
 if(menu.style.display==='block')menu.style.display='none'
 else if(shade.innerHTML)action('close')
 else if(picked.size>1)action('clearRange')
 else if(document.body.classList.contains('focus'))action('focus')
 else if(e.target.id==='contactSearch'&&e.target.value){e.target.value='';contactRows()}
 else if(query.value||e.target===query){query.blur();change(folder)}
 else action('back')
 return
 }
 if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.shiftKey&&!e.altKey&&activeDraft&&shade.innerHTML){
  const send=$('[data-act=send]')
  if(!send||e.isComposing)return
  e.preventDefault()
  if(e.repeat||$('.modal').inert)return
  if(send.disabled)toast(send.title)
  else action('send')
  return
 }
 if(shade.innerHTML||menu.style.display==='block')return
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();if(e.shiftKey)askDialog();else{query.focus();query.select()}return}
 if(e.target===query&&!e.isComposing&&!/\b(from|to|is|has|filename|before|after|subject):/i.test(query.value)&&e.key==='Enter'&&query.value.trim()){e.preventDefault();clearTimeout(liveTimer);askDialog(query.value.trim());askRun(false).catch(failure);return}
 if(e.target===query||e.target.id==='contactSearch'||e.ctrlKey||e.metaKey||e.altKey)return
 if(!mode&&e.shiftKey&&['ArrowDown','ArrowUp'].includes(e.key)){
  e.preventDefault()
  const dest=visible[visible.indexOf(current())+(e.key==='ArrowDown'?1:-1)]
  if(dest)selectTo(dest.id,true)
  return
 }
 if(e.key==='d'&&followView()&&current()&&!e.target.closest?.('input,textarea,select,[contenteditable]')){
  e.preventDefault();if(!e.repeat)action('dismiss');return
 }
 if(e.repeat&&e.key==='e')return
 if(!mode&&picked.size>1){
  if(e.key==='e'||e.key==='Delete'){
   e.preventDefault()
   if(!e.repeat)applyBulk(e.key==='e'?'Archive':'Trash')
   return
  }
  if(e.key==='r'||e.key==='f')return
 }
 if(e.key==='Enter'&&e.target.classList.contains('entry')){e.target.click();return}
 const a={ArrowDown:'next',ArrowUp:'prev',r:'reply',c:'compose',f:'forward',e:'archive'}[e.key]
 if(a&&(a==='compose'||(current()&&!mode))){e.preventDefault();action(a)}
})
for(const el of document.querySelectorAll('.handle')){
 el.onpointerdown=e=>{el.setPointerCapture(e.pointerId);document.body.style.userSelect='none'}
 el.onpointermove=e=>{
 if(!el.hasPointerCapture(e.pointerId))return
 const n=el.dataset.drag==='nav',left=nav.offsetWidth,limit=n?Math.min(300,innerWidth-side.offsetWidth-420):Math.min(640,innerWidth-left-420)
 doc.style.setProperty(n?'--nav':'--list',Math.max(n?164:260,Math.min(limit,e.clientX-(n?0:left)))+'px')
 }
 el.onlostpointercapture=()=>{document.body.style.userSelect='';rememberLayout()}
 el.ondblclick=()=>{doc.style.removeProperty('--'+el.dataset.drag);rememberLayout()}
}
window.onresize=()=>{if(innerWidth<=970){document.body.classList.add('mini');doc.style.removeProperty('--list');doc.style.removeProperty('--nav')}else restoreLayout()}

function failure(e){
 const out=$('#feedback')
 if(out){out.className='error';out.textContent=e.message}
 else toast(e.message)
}
function button(text,a,primary=false){return `<button class="${primary?'primary':'secondary'}" data-act="${esc(a)}">${esc(text)}</button>`}
const textField=(caption,id,val='',placeholder='',type='text',extra='')=>`<label><span>${esc(caption)}</span><input id="${id}" type="${type}" autocomplete="off" placeholder="${esc(placeholder)}" value="${esc(val)}" ${extra}></label>`
const checkField=(label,id,on)=>`<label class="check"><input type="checkbox" id="${id}" ${on?'checked':''}><span>${esc(label)}</span></label>`
function welcome(){
 if(boxes.length>1||mail.length)return `<div class="empty">${icon('Inbox')}No matching messages<p></p><div class="flex" style="justify-content:center">${button('Sync','sync')}${button('Accounts','manage')}</div></div>`
 return `<div class="welcome">${icon('Mail','logo')}<h1>Welcome to Folio</h1><p>Connect an inbox or open an email from your computer. Read, flag and organise messages locally or sync changes with your mail server.</p><div class="flex">${button('Connect account','setup',true)}${button('Import .eml','import')}</div><span class="meta">Two-way sync is optional.</span></div>`
}
// Explicit choices are the sole source of membership. Headers link messages
// for reading and for optional AI context, never to change a tracking choice.
let desktopMode=false
function linkRoot(links,id){
 while(links.has(id)){
  const parent=links.get(id)
  if(links.has(parent))links.set(id,links.get(parent))
  id=parent
 }
 return id
}
const mailKey=(m,id)=>m.acct+'|'+id.trim().toLowerCase()
function linkMessages(){
 const answers=new Map(),links=new Map(),history=new Map(),copies=new Map()
 const key=mailKey,root=id=>linkRoot(links,id)
 const rows=mail.filter(m=>!m.key&&!['Drafts','Trash'].includes(m.folder))
 for(const m of rows){
  m.copyKey=m.mid?key(m,m.mid):m.acct+'|local:'+m.id
  let group=copies.get(m.copyKey)
  if(!group){group={};copies.set(m.copyKey,group)}
  group.dismissed||=m.dismissed===true
  group.due||=m.due||''
  group.tracked||=m.out?m.trackReply===true||m.promise===true:m.needs===true
  group.promise||=m.out&&m.promise===true
  group.waits||=m.out&&m.trackReply===true
  if(!group.best||(!['Inbox','Sent'].includes(group.best.folder)&&['Inbox','Sent'].includes(m.folder)))group.best=m
  for(const ref of m.refs||[])if(ref){
   const a=root(key(m,ref)),b=root(m.copyKey)
   if(a!==b)links.set(b,a)
  }
 }
 for(let i=rows.length-1;i>=0;i--){
  const m=rows[i],g=copies.get(m.copyKey)
  m.thread=root(m.copyKey)
  m.dismissed=!!g.dismissed
  m.due=g.due
  m.mirror=m!==g.best
  m.tracked=!!g.tracked
  m.promise=!!g.promise
  m.waits=!!g.waits
  // Newest received message in the conversation. Automatic replies do not count.
  if(!m.out&&!m.automated)answers.set(m.thread,Math.max(answers.get(m.thread)||0,m.stamp))
  const prior=history.get(m.thread)||[]
  m.parents=prior.filter(x=>x.copyKey!==m.copyKey)
  if(!m.mirror){
   prior.push(m)
   if(prior.length>30)prior.shift()
   history.set(m.thread,prior)
  }
 }
 for(const m of rows)m.replied=m.out&&(answers.get(m.thread)||0)>m.stamp
}
// Group mail for the list. A conversation has one subject. Its mail is linked by reply headers or has the same sender.
// Some replies name no message that is stored here. They go by the person they answer or come from.
const replyPrefix=/^(?:(?:re|r|rif|ris|fw|fwd|i|aw|sv|tr)(?:\[\d+\])?\s*:\s*)+/i
function groupMessages(){
 const links=new Map(),rows=[],known=new Set(mail.map(m=>m.copyKey)),unlinked=new Set()
 for(const m of mail){
  const subject=m.title.replace(replyPrefix,'').trim().replace(/\s+/g,' ').toLowerCase()
  if(m.key||m.folder==='Drafts'||!subject||subject==='(no subject)')continue
  const person=who=>JSON.stringify([m.acct,subject,'person',who])
  const loose=replyPrefix.test(m.title)&&!m.refs?.some(ref=>ref&&known.has(mailKey(m,ref)))
  const from=m.out?null:person(m.address.toLowerCase())
  if(from&&loose)unlinked.add(from)
  m.conversation=JSON.stringify([m.acct,subject,'thread',m.thread??m.id])
  rows.push({m,person,loose,from})
 }
 for(const {m,person,loose,from} of rows){
  const people=from?[from]:loose?m.sentTo.slice(0,1).map(person):m.sentTo.map(person).filter(p=>unlinked.has(p))
  for(const p of people){
   const a=linkRoot(links,p),b=linkRoot(links,m.conversation)
   if(a!==b)links.set(b,a)
  }
 }
 for(const {m} of rows)m.conversation=linkRoot(links,m.conversation)
}
function canTrack(m){
 return m&&!m.key&&!['Trash','Drafts','Snoozed'].includes(m.folder)
}
function trackButton(m){
 if(!canTrack(m))return ''
 const tracked=m.tracked&&!m.dismissed
 const text=tracked?'Mark done':m.out?'Track reply':'Needs attention'
 return grow+'<button class="dismissMail trackButton" data-act="manualTrack" title="'+(tracked?'Remove from your follow-up list':'Add to your follow-up list')+'">'+icon(tracked?'Check':m.out?'Hourglass':'Plus')+text+'</button>'
}
function trackingOption(m){
 if(!canTrack(m))return []
 const ai=m.partial||m.dismissed||!options.model?[]:[['Review with AI','reviewOne','Sparkles']]
 if(followView())return [...dismissOption(),...ai]
 if(m.dismissed&&m.tracked)return [['Undo dismissal','undismiss','Check']]
 return [[m.out?(m.tracked?m.promise?'Mark done':'Stop tracking reply':'Track reply'):(m.tracked?'Clear attention':'Needs attention'),m.out?'trackReply':'needs',m.out?'Hourglass':'ListChecks'],...(m.out&&!m.promise?[['I promised something','promise','CircleCheck']]:[]),...ai]
}
function setTracking(m,on,due,promise=m.promise){
 if(!canTrack(m))return Promise.resolve()
 const copies=mail.filter(r=>r===m||(m.copyKey&&m.copyKey===r.copyKey))
 const values=on?{[!m.out?'needs':promise?'promise':'trackReply']:true,dismissed:false}
  :{[m.out?'trackReply':'needs']:false,...(m.promise?{promise:false}:{}),dismissed:true}
 // A finished follow-up must not remind anyone.
 if(!on)due=''
 if(due!==undefined&&due!==(m.due||''))values.due=due
 for(const r of copies)Object.assign(r,values,{tracked:on,promise:on?r.promise||!!values.promise:false,waits:on?r.waits||!!values.trackReply:false})
 pending=pending.then(()=>api('patchMany',{ids:copies.map(r=>r.id),values})).catch(e=>{
  failure(e);setTimeout(()=>reload(true).catch(failure),0)
 })
 render()
 toast(on?(due?dueText(due)+' · ':'Added to ')+(m.out&&!promise?'Waiting for reply':'Needs attention'):'Removed from follow-ups')
 return pending
}
// What to look at today, in this order. Later items stay in their own lists.
const todayGroups=['Overdue','Due today','Due tomorrow','They replied','To do · no due date','No reply after 3 days']
function todayGroup(m){
 if(!m.tracked||m.dismissed||m.mirror||!canTrack(m))return ''
 if(m.due)return m.due<=isoDay(1)?dueGroup(m.due):''
 if(!m.out||m.promise)return 'To do · no due date'
 return m.replied?'They replied':Date.now()/1000-m.stamp>=3*86400?'No reply after 3 days':''
}
function followTags(m,today){
 const tag=(text,cl='')=>'<span class="dueTag '+cl+'">'+esc(text)+'</span>'
 return (m.out&&m.promise?tag('Promise'):today&&m.out&&m.due?tag('Waiting'):'')+(m.due&&(!today||m.due<isoDay())?tag(today?dueText(m.due).replace('Overdue · ',''):dueText(m.due),dueState(m.due)):'')
}
let todayEvents=[]
async function loadToday(op='list'){
 const d=new Date(),data=await api('calendar',{year:d.getFullYear(),month:d.getMonth()+1,op})
 if(!Array.isArray(data?.events))return
 todayEvents=data.events.filter(e=>e.date===isoDay())
 if(folder===TODAY&&!mode&&!activeDraft)list(false)
}
function todayTools(){
 const n=suggestionsFor(TODAY).length,later=mail.filter(m=>m.due>isoDay(1)&&(match(m,'Needs attention')||match(m,'Waiting for reply'))).length
 const events=todayEvents.filter(e=>e.date===isoDay()&&(!acct||!e.linked||e.linked===acct))
 return followBar([dueSummary()||'Nothing due today',later&&later+' due later'].filter(Boolean).join(' · '),n,
  events.length?'<div class="todayEvents">'+events.slice(0,6).map(e=>'<div><b>'+esc(e.time||'All day')+'</b> '+esc(e.title)+'</div>').join('')+(events.length>6?'<div>'+(events.length-6)+' more in Calendar</div>':'')+'</div>':'')
}
// One line: what is happening, suggestions to check, and a manual review.
function followBar(note,n,below=''){
 return '<div class="followTools"><div class="flex"><span class="meta grow" role="status">'+note+'</span>'
  +(n?'<button class="primary" data-act="suggestions" title="Check AI suggestions">'+n+' suggestion'+(n===1?'':'s')+'</button>':'')
  +btn('Sparkles','Review with AI','reviewStart','accent')+'</div>'+below+'</div>'
}
function followTools(){
 const n=suggestionsFor(folder).length
 const auto=!!options.model&&options.autoReview===true
 let note=options.model?'':'Items stay until you dismiss them'
 if(auto)note=assist.state==='error'?esc(assist.error)+' Folio will try again in a few minutes.'
  :assist.left?'Checking new mail · '+assist.left+' left':'AI checks new mail'
 if(auto&&assist.failed)note+=' · '+assist.failed+' could not be checked'
 return followBar(note,n,auto&&assist.state==='error'?button('Try now','assistRetry'):!auto&&options.model?button('Check new mail automatically','autoReviewOn'):'')
}
// Due dates are plain local days, such as 2026-12-31. They have no time zone.
const isoDay=(offset=0)=>{const d=new Date();d.setDate(d.getDate()+offset);return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')}
const dueState=due=>due<isoDay()?'late':due===isoDay()?'now':''
function dueText(due){
 if(due===isoDay())return 'Due today'
 if(due===isoDay(1))return 'Due tomorrow'
 const text=new Date(due+'T12:00:00').toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short'})
 return (due<isoDay()?'Overdue · ':'Due ')+text
}
const dueGroup=due=>!due?'No due date':due<isoDay()?'Overdue':due===isoDay()?'Due today':due===isoDay(1)?'Due tomorrow':'Later'
function dueButton(m){
 if(!canTrack(m)||!m.tracked||m.dismissed)return ''
 return '<button class="dismissMail dueButton '+(m.due?dueState(m.due):'')+'" data-act="due" title="Choose a due date">'+icon('CalendarClock')+(m.due?dueText(m.due):'Add due date')+'</button>'
}
function dueMenu(m,el){
 const monday=8-(new Date().getDay()||7)
 const items=[['Today','due:'+isoDay()],['Tomorrow','due:'+isoDay(1)],['Next Monday','due:'+isoDay(monday)]].map(([name,act])=>[name,act,'CalendarClock',m.due===act.slice(4)])
 pop(el,[...items,['Choose a date…','due:pick','CalendarDays'],...(m.due?[['Remove due date','due:none','X']]:[])],'Due date')
}
function dueDialog(m){
 modal('Due date','<label><span>Due</span><input type="date" id="dueDate" value="'+esc(m.due||isoDay(1))+'"></label><p class="tip">The desktop app reminds you at 9:00 the day before, on the day and while it is overdue.</p><div class="flex formend">'+grow+button('Save','dueSave:'+m.id,true)+'</div>')
}
// Background suggestions. The worker proposes. Nothing changes until a card is accepted here.
let assist={state:'off',left:0,error:'',pending:[],checked:[],failed:0},assistDay=isoDay()
function suggestionsFor(view){
 return (assist.pending||[]).filter(s=>{
  const m=byID(s.id)
  if(!canTrack(m)||m.dismissed||m.muted||acct&&m.acct!==acct||m.tracked!==(s.status==='resolved'))return false
  const waiting=m.out&&s.status!=='promise'&&!(s.status==='resolved'&&m.promise)
  return view===TODAY||(view==='Waiting for reply')===!!waiting
 })
}
function followBadges(k,total){
 const count='<span class="count">'+(total||'')+'</span>'
 if(k!==TODAY&&k!=='Needs attention'&&k!=='Waiting for reply')return count
 const due=mail.filter(m=>m.due&&m.due<=isoDay()&&match(m,k)).length,n=k===TODAY?suggestionsFor(k).length:0
 return (n?'<span class="hintBadge" title="'+n+' AI suggestion'+(n===1?'':'s')+' to check">+'+n+'</span>':'')+(due?'<span class="count dueBadge" title="'+due+' due today or overdue">'+total+'</span>':count)
}
async function refreshAssist(data={}){
 const before=JSON.stringify([assist,assistDay])
 const next=await api('assistant',data)
 if(!next||!Array.isArray(next.pending))return
 assist=next;assistDay=isoDay()
 if(before===JSON.stringify([assist,assistDay]))return
 navigation()
 if(followView()&&!activeDraft)list(false)
}
function dueSummary(){
 const rows=mail.filter(m=>m.due&&(match(m,'Needs attention')||match(m,'Waiting for reply'))&&m.due<=isoDay())
 const late=rows.filter(m=>m.due<isoDay()).length,today=rows.length-late
 return [late&&late+' overdue',today&&today+' due today'].filter(Boolean).join(' · ')
}
function reviewCard(m,result,add){
 const promise=result.status==='promise',target=m.out&&!promise?'Waiting for reply':'Needs attention'
 return `<section class="reviewCard"><div class="meta">${promise?'You promised · ':''}${esc(accounts[m.acct])} · ${esc(m.day)} · ${esc(m.out?m.recipients:m.address)}</div>
   <b>${esc(m.title)}</b><p>${esc(result.reason)}</p><blockquote>${esc(result.quote)}</blockquote>
   ${add?`<label class="dueField"><span>Due</span><input type="date" id="due${m.id}" value="${esc(result.due||'')}"><span class="meta">${result.due?'From the email. Please check.':'Optional'}</span></label>`:''}
   <div class="flex">${button(add?'Add to '+target:'Mark done','reviewApply:'+m.id,true)}${button('Skip','reviewSkip:'+m.id)}${grow}${button('Open email','suggestOpen:'+m.id)}</div></section>`
}
function suggestions(){
 const rows=suggestionsFor(folder)
 reviewSession={recent:[],tracked:[],results:new Map(),scope:acct}
 modal('AI suggestions','<p class="tip">Found in new mail by '+esc(options.model)+'. AI can be wrong or miss things. Skipped suggestions do not come back.</p><div class="reviewRows">'+(rows.map(s=>{
  const m=byID(s.id),add=s.status!=='resolved'
  reviewSession.results.set(m.id,{key:reviewKey(m),add,promise:s.status==='promise'})
  return reviewCard(m,s,add)
 }).join('')||'<p>Nothing to check.</p>')+'</div>')
}
function linkedSample(m){
 const seen=new Set([m.copyKey]),ids=[m.id]
 for(const r of mail){
  if(ids.length===5)break
  if(r.acct===m.acct&&r.thread===m.thread&&r.copyKey&&!seen.has(r.copyKey)){
   seen.add(r.copyKey);ids.push(r.id)
  }
 }
 return ids
}
let reviewSession=null
function reviewStart(single=null){
 if(!options.model){
  modal('Review with AI','<p>Set a downloaded Ollama model in Local AI to review mail. Manual tracking works with AI off.</p>'+button('Local AI','ai',true))
  return
 }
 const waiting=single?single.out:folder==='Waiting for reply'
 // Today covers both directions. Sent mail can hold a request or a promise.
 const both=!single&&folder===TODAY
 const usable=mail.filter(m=>(!acct||m.acct===acct)&&canTrack(m)&&!m.mirror&&!m.partial&&!m.dismissed&&!m.muted)
 const chosen=single?[single]:usable.filter(m=>both||!!m.out===!!waiting)
 const recent=[],seen=new Set()
 for(const m of chosen){
  if(!single&&m.folder!==(m.out?'Sent':'Inbox'))continue
  const line=m.thread+(m.out?'|sent':'|received')
  if(seen.has(line))continue
  seen.add(line)
  recent.push(m.id)
 }
 const tracked=usable.filter(m=>m.tracked&&(both||match(m,waiting?'Waiting for reply':'Needs attention'))).map(m=>m.id)
 reviewSession={recent,tracked,single:!!single,checked:new Set(assist.checked),results:new Map(),scope:acct,waiting}
 modal('Review with AI',`<p>Review ${single?'this message':esc(both?'received and sent mail':waiting?'sent mail for requests and promises':'received mail')+' in '+esc(accounts[acct])} with <b>${esc(options.model)}</b>. Each check uses the message and excerpts from up to four linked emails. Attachments are excluded.</p>
 <p class="meta">Folio only changes a list when you accept a suggestion. You can stop or close at any time. Suggestions already found stay in your follow-up list.</p>
 <div id="reviewBox">${single?'':`<label class="dueField"><span>Days to look back</span><input type="number" id="reviewDays" min="1" max="365" step="1" value="14"></label>
 ${checkField('Check again what was already checked','reviewAgain',false)}<p id="reviewInfo" role="status"></p>`}
 <div class="flex">${button(single?'Review message':'Review','reviewRun:recent',true)}${!single&&tracked.length?button('Check '+tracked.length+' tracked','reviewRun:tracked'):''}</div></div>`)
 if(single)return
 $('#reviewDays').oninput=$('#reviewAgain').onchange=reviewScope
 reviewScope()
}
// Conversations in the chosen period, newest first.
function reviewScope(){
 const s=reviewSession,days=+$('#reviewDays').value,valid=Number.isInteger(days)&&days>=1&&days<=365
 const since=Date.now()/1000-days*86400
 const period=valid?s.recent.filter(id=>byID(id)?.stamp>=since):[]
 const ids=$('#reviewAgain').checked?period:period.filter(id=>!s.checked.has(id)),done=period.length-ids.length
 $('#reviewInfo').textContent=!valid?'Enter 1 to 365 days.':period.length+' conversation'+(period.length===1?'':'s')+' in the last '+(days===1?'day':days+' days')+(done?' · '+done+' already checked':'')
 const go=$('[data-act="reviewRun:recent"]')
 go.textContent='Review '+ids.length;go.disabled=!ids.length
 return ids
}
function reviewKey(m){
 return JSON.stringify([m.id,m.acct,m.copyKey,m.tracked,m.dismissed,m.folder,m.muted,linkedSample(m)])
}
async function reviewRun(kind){
 const session=reviewSession,container=$('#reviewBox')
 if(!session||!container||session.busy)return
 if(kind!=='more')session.queue=kind==='recent'&&!session.single?reviewScope():[...session[kind]]
 const queue=session.queue
 if(!queue?.length)return
 session.busy=true;session.stop=false
 const count=queue.length
 // Continuing keeps the cards that still wait for an answer.
 let status=container.querySelector('.reviewStatus'),rows=container.querySelector('.reviewRows')
 if(!rows){
  container.innerHTML='<div class="flex"><div class="meta reviewStatus grow" role="status"></div><span id="reviewControl"></span></div><div class="reviewRows"></div>'
  status=container.querySelector('.reviewStatus');rows=container.querySelector('.reviewRows')
 }
 const control=$('#reviewControl')
 control.innerHTML=count>1?button('Stop','reviewStop'):''
 // Continuing adds to the earlier totals.
 if(kind!=='more')session.totals={scanned:0,proposed:0,skipped:0}
 const totals=session.totals
 let failed=false
 try{
  for(let n=0;n<count&&!session.stop;n++){
   if(!container.isConnected||session!==reviewSession||!options.model)return
   const m=byID(queue[0])
   if(!canTrack(m)||m.dismissed||m.partial||m.muted||(session.scope&&session.scope!==m.acct)){queue.shift();continue}
   status.textContent='Reviewing '+(n+1)+' of '+count+' · '+m.title
   const key=reviewKey(m)
   const result=await api('reviewFollow',{id:m.id,ids:linkedSample(m)})
   if(!container.isConnected||session!==reviewSession)return
   queue.shift();totals.scanned++
   if(result?.status==='failed'){totals.skipped++;if(count===1)failed=result.reason;continue}
   if(!result||!['open','promise','resolved'].includes(result.status))continue
   const add=result.status!=='resolved'
   if(add===m.tracked)continue
   session.results.set(m.id,{key,add,promise:result.status==='promise'})
   totals.proposed++
   rows.insertAdjacentHTML('beforeend',reviewCard(m,result,add))
  }
 }catch(e){failed=e.message}
 finally{session.busy=false;refreshAssist().catch(()=>{})}
 if(!container.isConnected)return
 status.textContent=failed||totals.scanned+' reviewed · '+(totals.proposed?totals.proposed+' suggested change'+(totals.proposed===1?'':'s'):'No changes suggested')+(totals.skipped?' · '+totals.skipped+' could not be checked':'')
 control.innerHTML=queue.length?button(failed?'Try again':'Continue · '+queue.length+' left','reviewRun:more'):''
}
function decideReview(id,apply,el){
 const item=reviewSession?.results.get(id),m=byID(id)
 if(!item)return
 const card=el.closest('.reviewCard')
 if(apply&&(!canTrack(m)||reviewKey(m)!==item.key)){
  card.textContent='This conversation changed. Review it again.'
  return
 }
 const due=$('#due'+id)?.value||''
 reviewSession.results.delete(id)
 assist.pending=(assist.pending||[]).filter(s=>s.id!==id)
 pending=pending.then(()=>api('assistant',{id,accept:apply})).catch(failure)
 if(apply)setTracking(m,item.add,due,item.promise||m.promise)
 else render()
 card.textContent=apply?(item.add?'Added to your list':'Marked done'):'Skipped'
}
async function desktopSettings(p={}){
 const origin=shade.firstElementChild
 const info=await api('desktop',p)
 const line=(label,key,on)=>'<button class="option" data-act="desktop:'+key+':'+Number(!on)+'">'+esc(label)+grow+icon(on?'Check':'Minus')+'</button>'
 if(origin!==shade.firstElementChild)return
 settingsPage('Desktop',`<p>Minimise or close the window to keep Folio in the system tray. Click the tray icon to reopen. Right-click it to quit.</p>
 ${info.test?'<p>Test profile · startup is unavailable.</p>':line('Start in the tray when I sign in to Windows','startup',info.startup)}
 ${line('Notify me of new inbox mail and returning snoozed mail','notifications',info.notifications)}
 ${line('Remind me about due follow-ups at 9:00','reminders',info.reminders)}
 <p class="meta">Notifications show a message count only. Background sync runs for unlocked accounts. Turn startup off before moving the folder.</p>
 `)
}
let quitting=false
async function quitFolio(update=false){
 if(quitting)return
 if(activeDraft||saving){toast('Finish or close the draft before quitting.');return}
 quitting=true
 // The backend stops a sync at a safe point, usually within a few seconds.
 if(syncing){toast('Stopping sync…');clearTimeout(toastTimer)}
 try{
  await pending
  await api('quit',{update})
 }catch(e){quitting=false;$('#toast').style.display='none';throw e}
 document.body.innerHTML='<div class="empty">'+(update?'Folio is updating and opens again in a moment.':'Folio has stopped. You can close this window.')+'</div>'
}
let newVersion=''
async function updatePage(){
 settingsPage('Update Folio','<p id="feedback" class="tip" role="status">Checking GitHub…</p>')
 const page=shade.firstElementChild,u=await api('update')
 if(page!==shade.firstElementChild)return
 newVersion=u.version
 settingsPage('Update Folio',u.newer?`<p><strong>Folio ${esc(u.version)} is available.</strong> You have ${esc(u.current)}.</p><p>${esc(u.notes)}</p>
 ${u.can?`<p class="tip">Folio downloads ${bytes(u.size)} from GitHub, checks it, makes a backup and restarts. Your mail and settings stay where they are. If the new version does not open, the previous one comes back.</p>`
  :`<p class="tip">Folio can only update itself in the Windows app. ${outLink(u.page,'Download it from GitHub')}.</p>`}
 <div id="feedback" role="status"></div><div class="flex formend">${grow}${button('Not now','close')}${u.can?button('Update and restart','installUpdate',true):''}</div>`
 :`<p>You have the latest version, ${esc(u.current)}.</p><div class="flex formend">${grow}${button('Done','close',true)}</div>`)
}
async function installUpdate(el){
 const out=$('#feedback')
 el.disabled=true;out.className='tip';out.textContent='Downloading and checking. This can take a minute.'
 try{
  await api('update',{install:newVersion})
  out.textContent='Ready. Restarting…'
  if(!el.isConnected){toast('Update ready. Choose Update in Settings again to restart.');return}
  await quitFolio(true)
 }finally{el.disabled=false}
}
async function updateResult(){
 const r=await api('update',{result:true})
 if(r?.error)modal('Update not installed','<p>'+esc(r.error)+'</p><div class="flex formend">'+grow+button('Done','close',true)+'</div>')
 else if(r?.version)toast('Folio was updated to '+r.version)
}
window.addEventListener?.('folioQuit',()=>quitFolio().catch(failure))
window.addEventListener?.('folioRestore',()=>{
 if(!desktopMode)return
 refreshAssist().catch(()=>{})
 if(activeDraft){deferredReload=true;return}
 api('progress').then(s=>{
  if(s.running&&!syncing){
   syncing=true
   return followSync(s,true).finally(()=>{syncing=false;navigation()})
  }
  return reload()
 }).catch(failure)
})
// Places in team that Contacts lists: people who wrote, and senders of any kind that were written to.
const correspondents=new Set()
function hydrate(state){
 const open=new Set(openGroup===null?[]:mail.filter(m=>groupKey(m)===openGroup&&(m.id===sel||picked.has(m.id))).map(m=>m.id))
 searchResults=new Map()
 desktopMode=!!state.desktop;windows=state.windows;boxes=state.accounts;options=state.settings||{}
 if(acct===1||!box(acct))acct=0
 Object.assign(preferences,options.appearance||{})
 Object.assign(labels,options.labels||{})
 Object.assign(custom,options.custom||{})
 for(const k of Object.keys(custom))views[k]='Search'
 apply()
 for(const k in folders)if(k.startsWith('box:'))delete folders[k]
 folderNames={};team.length=0;mail.length=0;addressBook.clear();team[-1]=['Me','',3,'']
 const wroteTo=new Set(),heard=new Set()
 const now=new Date(),prev=new Date(now);prev.setDate(now.getDate()-1)
 const days=[false,true].map(year=>new Intl.DateTimeFormat('en-GB',{weekday:'short',day:'numeric',month:'short',...(year?{year:'numeric'}:{})}))
 const times=new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit'})
 const todayKey=localKey(now),prevKey=localKey(prev)
 boxes.forEach(b=>{
  accounts[b.id]=b.name;addresses[b.id]=b.address
  for(const f of b.boxes||[]){
   if(!f.role&&b.selected.includes(f.id)){
    let k='box:'+b.id+':'+f.id;folders[k]='Folder';folderNames[k]=f.name
   }
  }
 })
 for(const m of state.messages){
  const d=new Date(m.stamp*1000)
  const dayKey=localKey(d)
  m.day=dayKey===todayKey?'Today':dayKey===prevKey?'Yesterday':days[Number(now.getFullYear()!==d.getFullYear())].format(d)
  m.time=times.format(d)
  m.out=!!m.key||m.folder==='Sent'||(m.address&&m.address.toLowerCase()===addresses[m.acct]?.toLowerCase())
  // Mail to one person and from that person share a contact.
  const to=m.out?splitAddresses(m.recipients||''):[]
  const addr=m.out?(to.length===1?bareAddress(to[0]):m.recipients):m.address,key=addr.toLowerCase()
  const who=m.out?(recipientName(m.recipients)||'No recipient'):m.name
  if(!addressBook.has(key))addressBook.set(key,team.push([who,addr,addressBook.size%palette.length,to.length>1?'':addr.split('@')[1]||''])-1)
  m.p=addressBook.get(key)
  if(m.out){m.sentTo=[...to,...splitAddresses(m.cc||'')].map(bareAddress);m.sentTo.forEach(x=>wroteTo.add(x))}
  else if(fromPerson(m)&&addr)heard.add(m.p)
  // Prefer a real name over a bare address, whichever message has it.
  if(who&&team[m.p][0].toLowerCase()===key)team[m.p][0]=who
  if(m.out)m.to=recipientName(m.recipients)
  m.wake=m.wakeAt?new Date(m.wakeAt).toLocaleString('en-GB',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):''
  m.parents=[]
  mail.push(m)
 }
 // Keep the order of team, which starts with the newest mail.
 correspondents.clear()
 for(const [key,p] of addressBook)if(heard.has(p)||wroteTo.has(key))correspondents.add(p)
 linkMessages()
 groupMessages()
 // New mail can change the key of the open conversation. Keep it open.
 const reading=mail.find(m=>open.has(m.id))
 if(reading)openGroup=groupKey(reading)
}
function persist(){
 options={...options,appearance:preferences,labels,custom}
 const val=JSON.parse(JSON.stringify(options))
 pending=pending.then(()=>api('settings',val)).catch(failure)
}
function patch(m,values){
 Object.assign(m,values)
 pending=pending.then(()=>api('patch',{id:m.id,values})).then(queued=>{if(queued)queueSync()}).catch(e=>{failure(e);setTimeout(()=>reload(true).catch(failure),0)})
}
const rawRows=new Map()
let cursor=0,instance='',pendingCount=0,refreshChain=Promise.resolve(),writeTimer
function queueSync(wait=1200){
 clearTimeout(writeTimer)
 writeTimer=setTimeout(()=>{
  syncAll(0,true).catch(failure)
 },wait)
}
function reload(reset=false){
 const next=refreshChain.then(()=>applyState(reset))
 refreshChain=next.catch(()=>{})
 return next
}
async function applyState(reset,first=false){
 await pending
 const s=await api('state',{first,incremental:true,instance:reset?'':instance,cursor})
 if(s.partial)statusText='Loading older mail…'
 if(s.full)rawRows.clear()
 for(const id of s.deleted)rawRows.delete(id)
 for(const m of s.messages)rawRows.set(m.id,m)
 instance=s.instance;cursor=s.cursor;pendingCount=s.pending
 if(!s.full&&!s.messages.length&&!s.deleted.length&&JSON.stringify(s.accounts)===JSON.stringify(boxes)&&JSON.stringify(s.settings)===JSON.stringify(options))return
 s.messages=Array.from(rawRows.values(),m=>({...m})).sort((a,b)=>b.stamp-a.stamp||b.id-a.id)
 hydrate(s)
 const y=main.querySelector('.scroll')?.scrollTop||0
 render(reset)
 if(!reset&&main.querySelector('.scroll'))main.querySelector('.scroll').scrollTop=y
 smartRefresh()
 return s.partial
}
let syncState={phase:'idle'},deferredReload=false
function duration(sec){
 sec=Math.max(0,Math.round(sec))
 if(sec<60)return sec+'s'
 if(sec<3600)return Math.floor(sec/60)+'m '+String(sec%60).padStart(2,'0')+'s'
 return Math.floor(sec/3600)+'h '+Math.floor(sec%3600/60)+'m'
}
function report(s){
 const scanning=s.running&&['connecting','scanning','reconnecting'].includes(s.phase)
 const waiting=s.running&&s.quiet>=12
 const remain=Math.max(0,s.total-s.done)
 const checks=!s.total
 const n=checks?s.checked:s.done,cap=checks?s.checks:s.total
 const pct=scanning||!cap?null:Math.min(100,Math.floor(100*n/cap))
 const label=({idle:'No sync yet',connecting:'Connecting',scanning:'Counting messages',checking:'Checking mail',reconnecting:'Reconnecting',downloading:'Downloading',finishing:'Finishing',complete:'Sync complete',partial:'Check sync'})[s.phase]
 const eta=!s.running?duration(s.elapsed||0):waiting?'Waiting for server':scanning?'Scanning…':!remain?'Final checks':s.eta==null?'Estimating…':'~'+duration(s.eta)+' left'
 const head=!s.running||scanning?label:checks?'Checked '+n+' / '+cap:n+' / '+cap+' · '+pct+'%'
 const track=`<span class="meterTrack" role="progressbar" aria-label="Sync progress" ${pct==null?'':'aria-valuenow="'+pct+'"'}><span class="meterFill ${s.running&&pct==null?'scan':''}" style="width:${pct==null?s.running?32:100:pct}%"></span></span>`
 const title=[s.account,s.folder].filter(Boolean).join(' / ')
 return {label,eta,head,track,title,remain}
}
function syncInfo(s){
 if(!s.job)return '<p>No sync yet. Connect or unlock an account to start.</p>'
 const r=report(s)
 const row=(n,v)=>`<div class="syncStat"><span>${n}</span><b>${esc(v)}</b></div>`
 return `<div class="flex"><span class="syncTitle">${r.label}</span>${grow}<span class="accent">${r.eta}</span></div>
 ${s.running?'<div class="meta">'+esc(r.title)+'</div>':''}${r.track}
 ${s.queued?.length?row('Queued',s.queued.map(i=>accounts[i]).join(', ')):''}
 ${row('Folders scanned',s.scanned+' / '+s.folders)}${row('Messages checked',s.checked+' / '+s.checks)}
 ${row('New messages cached',s.added+' / '+s.total)}${s.running&&!['scanning','connecting'].includes(s.phase)?row('Downloads remaining',r.remain):''}
 ${row('Changes sent to server',s.written||0)}
 ${row('Headers only',s.headers)}${row('Data downloaded',bytes(s.bytes))}
 ${s.skipped?row('Skipped',s.skipped):''}${s.running?row('Elapsed',duration(s.elapsed)):row('Finished',new Date(s.finished).toLocaleTimeString('en-GB'))}
 ${s.alerts.map(t=>'<p class="error">'+esc(t)+'</p>').join('')}
 <p class="tip">The estimate uses the recent and average time per new message. Larger attachments can change it. Header-only messages count once their headers arrive.</p>`
}
function drawProgress(s){
 syncState=s
 const r=report(s),bar=$('#syncMeter')
 bar.hidden=!s.running
 if(s.running){
  bar.title=[r.title,r.head,r.eta].filter(Boolean).join(' · ')
  bar.setAttribute('aria-label','Sync details · '+bar.title)
  bar.innerHTML=icon('RefreshCw','rotor')+`<span class="measure"><span class="statline"><span class="ell">${r.head}</span><span class="eta">${r.eta}</span></span>${r.track}</span>`
  statusText=s.folder||r.label
 }else if(s.job)statusText=s.phase==='partial'?'Check sync':'Synced '+new Date(s.finished).toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit'})
 const foot=$('.syncFoot')
 if(foot){
  foot.querySelector('.ell').textContent=statusText
  foot.title=s.running?r.title+' · '+r.eta:'Sync details'
  foot.querySelector('.dot').className='dot '+(s.running?'active':s.phase==='partial'?'warn':'')
 }
 if($('#syncDetails'))$('#syncDetails').innerHTML=syncInfo(s)
}
async function followSync(s,automatic){
 drawProgress(s)
 let failures=0
 while(s.running){
  await delay(650)
  if(quitting)continue
  try{s=await api('progress');failures=0}
  catch(e){if(++failures>=3)throw e;continue}
  drawProgress(s)
 }
 if(activeDraft||shade.innerHTML&&shade.querySelector('[data-act^=customMove]'))deferredReload=true
 else await reload()
 if(s.phase==='partial'){
  if(!shade.innerHTML&&!automatic)showSync()
  else toast('Sync incomplete · click Check sync for details')
 }else if(!automatic||s.added)toast(s.added?s.added+' new messages · '+duration(s.elapsed):'Up to date')
}
function showSync(){settingsPage('Sync activity','<div id="syncDetails">'+syncInfo(syncState)+'</div>')}
async function syncAll(only=0,automatic=false){
 const targets=boxes.filter(b=>b.kind==='imap'&&b.unlocked&&(!only||b.id===only))
 if(!targets.length){if(!automatic)manage();return}
 if(syncing){
  const next=await api('sync',{ids:targets.map(b=>b.id)})
  if(syncing&&next.job===syncState.job){
   drawProgress(next)
   if(!automatic)toast('Sync queued')
   return
  }
  return followSync(next,automatic)
 }
 syncing=true;statusText='Syncing…';navigation()
 try{
  const s=await api('sync',{ids:targets.map(b=>b.id)})
  await followSync(s,automatic)
 }catch(e){statusText='Sync offline';$('#syncMeter').hidden=true;throw e}
 finally{syncing=false;navigation();if(!syncState.running)drawProgress(syncState)}
}

let importData=null
function rememberLayout(){
 if(innerWidth<=970)return
 options.layout={mini:document.body.classList.contains('mini'),nav:parseInt(doc.style.getPropertyValue('--nav'))||0,list:parseInt(doc.style.getPropertyValue('--list'))||0}
 persist()
}
function restoreLayout(){
 const v=options.layout
 if(!v||innerWidth<=970)return
 document.body.classList.toggle('mini',!!v.mini)
 for(const k of ['nav','list'])doc.style.removeProperty('--'+k)
 if(v.nav)doc.style.setProperty('--nav',Math.max(164,Math.min(v.nav,innerWidth-690))+'px')
 if(v.list)doc.style.setProperty('--list',Math.max(260,Math.min(v.list,innerWidth-nav.offsetWidth-420))+'px')
}
function transferSettings(){
 importData=null
 settingsPage('Move settings',`<p>Take your Folio setup to another computer.</p>
 <div class="notice">Includes account addresses and servers, folder choices, signatures, views, labels, display settings, the local model name and eligible CalDAV connections.</div>
 <p class="tip">Passwords, messages, drafts, attachments and event data stay here. The JSON file is readable and may contain private addresses, calendar URLs and signature text. Keep it private.</p>
 <div class="flex formend">${grow}${button('Import…','loadSettings')}${button('Export settings','exportSettings',true)}</div><p id="feedback" class="tip"></p>`)
}
async function exportSettings(){
 persist();await pending
 const data=await api('exportSettings')
 const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'})
 const a=document.createElement('a')
 a.href=URL.createObjectURL(blob)
 a.download='Folio-settings-'+new Date().toISOString().slice(0,10)+'.json'
 document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),30000)
 if($('#feedback'))$('#feedback').textContent='Check your Downloads folder. Select Import on the other computer.'+(data.omittedCalendars?' '+data.omittedCalendars+' private calendar URLs were omitted.':'')
}
$('#transferFile').onchange=async e=>{
 const file=e.target.files[0];e.target.value=''
 if(!file)return
 try{
  if(file.size>16777216)throw Error('Settings files must be under 16 MiB.')
  const data=JSON.parse((await file.text()).replace(/^\uFEFF/,''))
  const s=await api('previewSettings',{data})
  importData=data
  settingsPage('Review settings',`<p>${s.added} new mail accounts · ${s.existing} already here · ${s.calendars} new calendars</p>
  ${s.addresses.map(a=>`<div class="option"><span class="ell">${esc(a.address)}<small>${esc(a.host)} ${a.smtp?' · '+esc(a.smtp):''}</small></span></div>`).join('')}
  <p>${s.views} custom views · ${s.labels} labels</p>
  <p class="tip">The file updates appearance, layout, AI model and matching view or label settings. Existing account profiles, passwords and local messages remain unchanged. Review imported servers before entering any passwords. ${data.settings?.appearance?.autoImages===true?'Automatic external images will be turned on.':''}</p>
  <div class="flex">${button('Cancel','portable')}${grow}${button('Import settings','applySettings',true)}</div><p id="feedback"></p>`,'portable')
 }catch(e){failure(e instanceof SyntaxError?Error('Choose a valid Folio JSON settings file.'):e)}
}
async function applySettings(el){
 if(!importData)return
 el.disabled=true
 try{
  await pending
  const s=await api('importSettings',{data:importData})
  importData=null;await reload();restoreLayout();change('Inbox')
  settingsPage('Settings imported',`<p>Your layout and preferences are ready.</p>
  <p class="tip">${s.added?'Open each new account, verify its servers and enter your password. Choose Test &amp; save to start syncing.':''} ${s.calendars?'Open Calendars and reconnect each imported calendar.':''}</p>
  <div class="flex">${s.added?button('Accounts','manage',true):''}${s.calendars?button('Calendars','calendar'):''}${grow}${button('Done','close')}</div>`)
 }finally{el.disabled=false}
}
let rememberedCalendars=[]
function prefillCalendar(idx){
 $('#manualCal').open=true
 const c=rememberedCalendars[idx]
 $('#calName').value=c.name;$('#url').value=c.url;$('#calUser').value=c.user;$('#calPass').value='';$('#calPass').focus()
}

function manage(){
 settingsPage('Accounts',`${boxes.filter(b=>b.id!==1).map(b=>`<button class="option" data-act="setup:${b.id}">${icon('Mail')}<span class="ell">${esc(b.name)}<small>${esc(b.address)} · ${b.unlocked?(b.twoWay?'Two-way sync':'Read-only sync'):'Enter password'}</small></span>${grow}${icon('ChevronRight')}</button>`).join('')}<p class="tip">Creating or deleting folders changes the server. Enable two-way sync in each mailbox. Labels and snoozes stay local. Sending uses a separate confirmation.</p><div class="flex">${button('Add account','setup',true)}${button('Import .eml','import')}</div>`)
}
function fromLabel({fromName='',address}){
 const name=fromName.trim()
 return name&&address?name+' <'+address+'>':address||name
}
// Servers of common providers. Google and Apple accept other mail apps only with an app password.
const outLink=(url,text)=>`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(text)}</a>`
const mailServices={
 gmail:{name:'Gmail',host:'imap.gmail.com',port:993,smtp:'smtp.gmail.com',smtpPort:465,domains:/@(gmail|googlemail)\.com$/i,
  help:()=>'<strong>Gmail needs an app password</strong><ol><li>Turn on '+outLink('https://myaccount.google.com/signinoptions/twosv','2-Step Verification')+' in your Google account, if it is off.</li><li>Open '+outLink('https://myaccount.google.com/apppasswords','App passwords')+', type Folio and choose Create.</li><li>Paste the 16 letters into Password below. Your normal Google password does not work here.</li></ol>For Google Calendar, use Calendars → Google Calendar.'},
 icloud:{name:'Apple iCloud',host:'imap.mail.me.com',port:993,smtp:'smtp.mail.me.com',smtpPort:587,domains:/@(icloud|me|mac)\.com$/i,
  help:()=>'<strong>iCloud Mail needs an app-specific password</strong><ol><li>Open '+outLink('https://account.apple.com/account/manage','your Apple Account')+' and choose Sign-In and Security → App-Specific Passwords.</li><li>Create one named Folio and paste it into Password below. Your normal Apple password does not work here.</li></ol>Your iCloud calendars are added too. If your address uses your own domain, enter your @icloud.com address as Login.'},
 domino:{name:'Domino',host:'mail.domino.it',port:143,smtp:'smtp01.dominonetwork.net',smtpPort:465},
 other:{name:'Other',host:'',port:993,smtp:'',smtpPort:587}
}
const microsoftMail=/@(outlook|hotmail|live|msn)\.[a-z.]+$/i
function mailService(k){
 const s=mailServices[k],help=$('#serviceHelp')
 $('#host').value=s.host;$('#port').value=s.port;$('#smtp').value=s.smtp;$('#smtpPort').value=s.smtpPort;$('#password').value=''
 help.innerHTML=s.help?.()||'';help.hidden=!s.help
 document.querySelectorAll('.providers button').forEach(x=>x.classList.toggle('on',x.dataset.act==='mailService:'+k))
}
function guessService(){
 const address=$('#address').value.trim(),help=$('#serviceHelp')
 if(!help)return
 if(microsoftMail.test(address)){
  help.innerHTML='<strong>Outlook.com mail cannot be added yet</strong><p>Microsoft accepts only its own sign-in page for these accounts, and Folio does not support it. You can add your calendar in Calendars → Microsoft calendar.</p>'
  help.hidden=false
 }else if(!$('#host').value)for(const k in mailServices)if(mailServices[k].domains?.test(address))mailService(k)
}
function setup(id,parent='manage'){
 const b=box(+id)||{},locked=b.id?'disabled':''
 const fields=(b.boxes||[]).map((f,i)=>f.id==='INBOX'?'':checkField(f.name,'folder'+i,b.selected.includes(f.id))).join('')
 settingsPage(b.id?'Mailbox settings':'Connect account',`<div class="flex"><span class="meta">IMAP · Sync options</span>${grow}</div>
 ${b.id?'':'<div class="flex providers">'+Object.keys(mailServices).map(k=>button(mailServices[k].name,'mailService:'+k)).join('')+'</div><div id="serviceHelp" class="notice" hidden></div>'}
 ${textField('Account name','name',b.name??'','Only shown in Folio')}
 ${textField('From name','fromName',b.fromName??'','Name recipients see (optional)','text','maxlength="160"')}
 ${textField('Email','address',b.address,'Your work email','email',locked)}
 <p class="tip fromPreview">Recipients see <strong id="fromPreview" dir="auto"></strong></p>
 ${textField('Login','user',b.user,'Same as email','text',locked)}
 ${textField('Password','password','',b.unlocked?'Leave blank to keep':'Password or app password','password')}
 <div class="split">${textField('IMAP','host',b.host??'','','text',locked)}${textField('Port','port',b.port??993,'','number',locked)}</div>
 <div class="split">${textField('SMTP','smtp',b.smtp??'','Leave blank to disable') }${textField('Port','smtpPort',b.smtpPort||587,'','number')}</div>
 <p class="tip">143 requires STARTTLS and falls back to TLS on 993. SMTP uses the same credentials over TLS on 465 or STARTTLS on 587. Only use servers you trust.</p>
 <label><span>Sync depth</span><select id="limit"><option value="0" ${b.limit===0?'selected':''}>Sync all mail · no date limit</option>${[25,50,100,250,500,1000].map(n=>`<option value="${n}" ${n===(b.limit??100)?'selected':''}>Latest ${n} per folder</option>`).join('')}</select></label>
 <p id="allMailTip" class="tip" hidden>Loads the full history for selected folders, newest first. Messages over 32 MiB stay header-only. Large accounts may need considerable time and disk space.</p>
 <div class="section">Mail synchronization</div>
 ${checkField('Two-way IMAP sync','twoWay',b.twoWay)}
 <p class="tip">New read, flag, Inbox, Archive and Trash actions affect other devices. Sent copies are checked on the server. Existing local moves are never replayed. Server read and flag status takes precedence when enabled.</p>
 <div id="draftSyncOptions">${checkField('Use verified moves when MOVE is unavailable (UIDPLUS)','verifiedMoves',b.verifiedMoves)}
 <p class="tip">Includes pending moves. Folio checks the server copy before removing the original. If interrupted, a copy can remain in both folders. Check Pending sync first.</p>
 ${checkField('Keep copies of new and edited drafts on the server','syncDrafts',b.syncDrafts)}
 <p class="tip">Uploads unfinished text, Bcc and attachments to Drafts. Folio replaces only its own previous copies. Drafts created elsewhere are read-only here.</p></div>
 ${checkField('Sync all folders, including future folders','allFolders',b.allFolders)}
 ${fields?'<div class="section">Additional server folders</div><div class="folders">'+fields+'</div>':'<p class="tip">Inbox is always included. Choose individual folders after connecting.</p>'}
 ${checkField('Find and sync calendars automatically · Ask before using another server or port','autoCal',b.autoCal!==false)}
 <label><span>Signature</span><textarea class="sig" id="signature" placeholder="Plain text or HTML, e.g. &lt;b&gt;Your name&lt;/b&gt;&lt;br&gt;Your company">${esc(b.signature||'')}</textarea></label>
 <div class="flex">${button('Use example signature','companySig')}${button('Preview','previewSig')}</div>
 <p class="tip" id="placeholderNote" hidden>Replace or remove the example name and role before sending.</p>
 <div id="signaturePreview" hidden></div>
 ${windows?checkField('Remember with Windows account protection','remember',b.remember):''}
 <p class="tip">Mail and attachments are cached locally without database encryption. Keep the password field private.</p>
 <div id="feedback" role="status"></div><div class="flex formend">${b.id?button('Remove','forget:'+b.id):''}${grow}${button('Cancel',parent)}${button('Test & save','connect:'+(b.id||0),true)}</div>`,parent,true)
 const previewFrom=()=>{$('#fromPreview').textContent=fromLabel({fromName:$('#fromName').value,address:$('#address').value.trim()})||'your email address'}
 $('#fromName').oninput=$('#address').oninput=previewFrom
 previewFrom()
 $('#address').onchange=guessService
 const showDraftSetting=()=>{$('#draftSyncOptions').hidden=!$('#twoWay').checked}
 $('#twoWay').onchange=showDraftSetting;showDraftSetting()
 const depth=()=>$('#allMailTip').hidden=$('#limit').value!=='0'
 $('#limit').onchange=depth;depth()
 const all=$('#allFolders'),checks=Array.from(document.querySelectorAll('.folders input'))
 all.onchange=()=>checks.forEach(c=>c.checked=all.checked)
 for(const c of checks)c.onchange=()=>{if(!c.checked)all.checked=false}
 $('#signature').oninput=()=>{$('#signaturePreview').hidden=true;$('#placeholderNote').hidden=!/lorem ipsum|your name|your role|your company/i.test($('#signature').value)}
 $('#placeholderNote').hidden=!/lorem ipsum|your name|your role|your company/i.test($('#signature').value)
 if(b.id)$('#name').focus();else $('#address').focus()
}
async function connect(id,el){
 const fields=['name','fromName','address','user','password','host','port','smtp','smtpPort','limit','signature']
 const p=Object.fromEntries(fields.map(k=>[k,$('#'+k).value]))
 p.twoWay=$('#twoWay').checked;p.syncDrafts=p.twoWay&&$('#syncDrafts').checked
 p.verifiedMoves=p.twoWay&&$('#verifiedMoves').checked
 if(p.verifiedMoves&&!box(id)?.verifiedMoves&&!await ask('Allow verified moves for '+p.address+'? This includes pending moves to Trash. Folio will copy each message and remove its original after verification. Review Pending sync first.','Allow'))return
 if(p.twoWay&&!box(id)?.twoWay&&!await ask('Enable two-way sync for '+p.address+'? New changes including moves to Trash will affect your server and phone. Previous local read and flag overrides will be cleared.','Enable'))return
 if(!p.twoWay&&box(id)?.twoWay&&!await ask('Stop writing to the server? Unsent changes and pending copy uploads will be cancelled. Copies already uploaded will stay on the server.','Stop'))return
 p.id=id;p.remember=!!$('#remember')?.checked
 p.allFolders=$('#allFolders').checked;p.autoCal=$('#autoCal').checked
 p.selected=(box(id)?.boxes||[]).filter((f,i)=>$('#folder'+i)?.checked).map(f=>f.id)
 el.disabled=true
 const fb=$('#feedback');fb.className='tip';fb.textContent='Checking secure IMAP and optional SMTP login. No email will be sent.'
 try{
 const saved=await api('register',p),i=saved.id||saved
 await reload()
 if(fb.isConnected){
  const back=fb.closest('.modal').querySelector('.settingsBack')
  if(back)back.click();else close()
 }
 acct=i;change('Inbox')
 const b=box(i)
 if(saved.pending)toast('Write settings pending until the current upload finishes')
 else toast('IMAP '+(b.actualPort||b.port)+' verified'+(b.smtp?' · SMTP verified':''))
 autoCalendar();if(!syncing)await syncAll(i)
 }finally{el.disabled=false}
}
function move(dest,wakeAt=0,confirmed=null){
 const m=confirmed===null?current():byID(confirmed)
 if(!m)return
 const remote=m.remote&&box(m.acct)?.twoWay&&!m.wake&&dest!=='Snoozed'
 if(remote&&dest==='Trash'&&confirmed===null){
  ask('Move this message to Trash on the server and your other devices?','Move to Trash').then(ok=>{if(ok)move(dest,wakeAt,m.id)}).catch(failure)
  return
 }
 patch(m,{folder:dest,wakeAt})
 m.wake=wakeAt?new Date(wakeAt).toLocaleString('en-GB'):''
 expanded.clear();brief=false;render();toast((remote?'Sync pending · ':'Local · ')+pretty(dest))
 if(!current())root.classList.remove('reading')
}
function files(m){
 if(!m)return ''
 if(m.partial)return `<div class="notice">${bytes(m.partial)} · ${m.partial>33554432?'Over 32 MiB. Open this one in your existing client.':button('Download message','body:'+m.id)}</div>`
 if(!m.files?.length)return ''
 return `<div class="files"><div class="flex">${icon('Paperclip','small')}${m.files.length} attachment${m.files.length===1?'':'s'}</div><div class="tiles">${m.files.map(([n,d],i)=>`<button class="file" data-act="file:${m.id}:${i}" title="Download ${esc(n)}">${icon(/\.(csv|xlsx?)$/i.test(n)?'FileSpreadsheet':'FileText','doc '+(/\.(csv|xlsx?)$/i.test(n)?'sheet':''))}<div class="grow"><span class="ell">${esc(n)}</span><div class="meta">${bytes(d)}</div></div>${icon('Download')}</button>`).join('')}</div></div>`
}
async function download(v){
 const [id,index]=v.split(':').map(Number),f=await api('file',{id,index})
 const link=document.createElement('a')
 link.href=URL.createObjectURL(new Blob([Uint8Array.from(atob(f.data),c=>c.charCodeAt(0))],{type:'application/octet-stream'}))
 link.download=f.name;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),40000)
}
function as64(file){
 return new Promise((resolve,reject)=>{let r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=()=>reject(Error('Could not read the file.'));r.readAsDataURL(file)})
}
$('#eml').onchange=async e=>{
 const files=Array.from(e.target.files);e.target.value=''
 if(!files.length)return
 if(shade.innerHTML)close()
 let n=0,fail=[]
 for(const file of files){
  try{
   if(file.size>33554432)throw Error('Over 32 MiB')
   await api('import',{data:await as64(file)});n++
  }catch(ex){fail.push(file.name+' · '+ex.message)}
 }
 await reload();acct=0;change('Inbox')
 if(fail.length)modal('Import results',`<p>${n} processed</p><p class="error">${esc(fail.join('\n'))}</p>`)
 else toast(n+' processed · duplicates merged')
}

// Composer uses a small HTML subset. Neither signatures nor pasted mail can install actions.
const companyTemplate=`<table cellpadding="0" cellspacing="0"><tr><td style="border-top:2px solid #718096;padding:8px 0">
<strong>Your name</strong><br>Your role · Your company
</td></tr></table>`
const loadedImages=new Set()
// Folio selects a message by itself at startup and after a move. Only mail the reader opened may contact other servers.
const openedMail=new Set()
function signatureMarkup(raw){
 const s=raw.trim()
 if(!s)return ''
 const markup=/<[a-z][^>]*>/i.test(s)?s:esc(s).replace(/\n/g,'<br>')
 const clean=formatted(markup,null,true).replace(/>\s*[\r\n]\s*</g,'><').trim()
 return '<div style="display:inline-block;padding:8px 0">'+clean+'</div>'
}
function previewSignature(){
 const value=$('#signature').value
 const area=$('#signaturePreview')
 area.innerHTML=signatureMarkup(value)
 area.hidden=!value.trim()
 $('#placeholderNote').hidden=!/lorem ipsum|your name|your role|your company/i.test(value)
}
function formatted(s,source=null,own=false){
 const t=document.createElement('template');t.innerHTML=s
 const tags=new Set('P DIV SPAN B STRONG EM I U S BR UL OL LI A TABLE TBODY THEAD TFOOT TR TD TH BLOCKQUOTE PRE CODE H1 H2 H3 HR'.split(' '))
 let blocked=false
 function copy(n){
  if(n.nodeType===3)return esc(n.nodeValue)
  if(n.nodeType!==1||['HEAD','TITLE','SCRIPT','STYLE','SVG','IFRAME','OBJECT','TEMPLATE','FORM','MATH'].includes(n.tagName))return ''
  // Newsletters hide their preview line this way.
  if(!own&&/(?:^|;)\s*display\s*:\s*none/i.test(n.getAttribute('style')||''))return ''
  const tag=n.tagName.toLowerCase(),href=(n.getAttribute('href')||'').trim()
  let attr=''
  if(tag==='a'&&/^(https?:\/\/|mailto:|tel:)/i.test(href))attr=' href="'+esc(href)+'" target="_blank" rel="noopener noreferrer"'
  for(const k of ['width','height','cellpadding','cellspacing','border','align','valign','colspan','rowspan']){
   const v=n.getAttribute(k)
   if(v&&/^(?:\d{1,4}%?|left|center|right|top|middle|bottom)$/i.test(v))attr+=' '+k+'="'+v+'"'
  }
  const styles=[]
  for(const rule of (n.getAttribute('style')||'').split(';')){
   const [key,val]=rule.trim().split(':').map(x=>x.trim())
   if(!val||!(/^(?:width|height|padding(?:-(?:top|right|bottom|left))?|border(?:-(?:top|right|left|bottom|collapse))?|font-(?:family|size|weight)|line-height|vertical-align|text-decoration|display|color|background-color)$/i.test(key)))continue
   if(!/^[\w# .,'"%\-]{1,120}$/.test(val))continue
   if(key==='display'&&!['block','inline','inline-block','table'].includes(val))continue
   if(!own&&['color','background-color','font-size','line-height','height','width'].includes(key)&&tag!=='img')continue
   styles.push(key+':'+val)
  }
  if(styles.length)attr+=' style="'+esc(styles.join(';'))+'"'
  if(tag==='img'){
   const alt=esc(n.getAttribute('alt')||''),url=(n.getAttribute('src')||'').trim()
   let src=url
   if(/^cid:/i.test(src)){
    let key=src.slice(4)
    try{key=decodeURIComponent(key)}catch{}
    src=source?.inline?.[key.toLowerCase()]||''
   }
   if(/^https:\/\//i.test(src)){
    if(!own)attr+=' loading="lazy" decoding="async"'
    if(!own&&!(preferences.autoImages&&openedMail.has(source?.id))&&!loadedImages.has(source?.id)){blocked=true;return alt?'<span class="meta">'+alt+'</span>':''}
   }else if(!/^data:image\/(?:jpeg|png|gif|webp);base64,[a-z0-9+/=]+$/i.test(src))return alt
   return '<img src="'+esc(src)+'" alt="'+alt+'" referrerpolicy="no-referrer"'+attr+'>'
  }
  const inner=Array.from(n.childNodes,copy).join('')
  if(!tags.has(n.tagName))return inner
  return '<'+tag+attr+'>'+inner+(tag==='br'||tag==='hr'?'':'</'+tag+'>')
 }
 try{
  const result=Array.from(t.content.childNodes,copy).join('')
  return (blocked?imageButton(source):'')+result
 }catch{return ''}
}
const imageButton=m=>`<button class="secondary showImages" data-act="images:${m.id}" title="Remote images may inform the sender that you opened this message">${icon('FileImage')} Load external images</button>`
// Designed mail, such as newsletters, needs its own style sheet. It is shown in a sandboxed frame, on a light page
// or with colours adapted to the dark theme. Scripts cannot run there, its styles cannot reach Folio, and its
// policy blocks remote content.
const designChoice=new Map(),designs=new WeakMap(),frameHeights=new Map()
function showsDesign(m){
 if(!m?.rich||m.key)return false
 if(designChoice.has(m.id))return designChoice.get(m.id)
 if(!designs.has(m)){
  const d=new DOMParser().parseFromString(m.rich,'text/html')
  const css=Array.from(d.querySelectorAll('style'),n=>n.textContent).join(' ')
  const plain=/^(?:#fff(?:fff)?|white|transparent|none|inherit|initial|rgb\(255, ?255, ?255\))?$/i
  const coloured=Array.from(d.querySelectorAll('body,table,td,div,a')).some(n=>!plain.test((n.getAttribute('bgcolor')||'').trim())||!plain.test((/background(?:-color)?\s*:\s*([^;!]+)/i.exec(n.getAttribute('style')||'')?.[1]||'').trim()))
  designs.set(m,!!d.querySelector('table table')&&(coloured||/@media[^{]*width/i.test(css)))
 }
 return designs.get(m)
}
function mailPage(m){
 const d=new DOMParser().parseFromString(m.rich,'text/html'),allowed=(preferences.autoImages&&openedMail.has(m.id))||loadedImages.has(m.id)
 let blocked=false
 d.querySelectorAll('script,iframe,frame,frameset,object,embed,applet,link,meta,base,title,noscript,template,svg,math,audio,video').forEach(n=>n.remove())
 for(const n of d.querySelectorAll('*')){
  for(const a of Array.from(n.attributes))if(/^on|^(?:srcset|ping|target|formaction|autofocus|contenteditable)$/i.test(a.name))n.removeAttribute(a.name)
  if(n.hasAttribute('href')){
   const href=n.getAttribute('href').trim()
   if(/^(https?:\/\/|mailto:|tel:)/i.test(href)){n.setAttribute('href',href);n.setAttribute('target','_blank');n.setAttribute('rel','noopener noreferrer')}
   else n.removeAttribute('href')
  }
  if(/^https:/i.test((n.getAttribute('background')||'').trim())||/url\(\s*['"]?https:/i.test(n.getAttribute('style')||''))blocked=true
  if(n.tagName!=='IMG'){n.removeAttribute('src');continue}
  let src=(n.getAttribute('src')||'').trim()
  if(/^cid:/i.test(src)){
   let key=src.slice(4)
   try{key=decodeURIComponent(key)}catch{}
   src=m.inline?.[key.toLowerCase()]||''
  }
  if(/^https:\/\//i.test(src)&&!allowed)blocked=true
  else if(/^https:\/\//i.test(src)||/^data:image\/(?:jpeg|png|gif|webp);base64,[a-z0-9+/=]+$/i.test(src)){n.setAttribute('src',src);continue}
  n.removeAttribute('src')
 }
 const policy="default-src 'none'; style-src 'unsafe-inline'; font-src data:; form-action 'none'; base-uri 'none'; img-src data:"+(allowed?' https:':'')
 const head='<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="'+policy+'"><meta name="referrer" content="no-referrer"><style>html{background:#fff;color-scheme:light}body{margin:0;color:#222;font:14px/1.5 Arial,sans-serif}</style>'
 // The frame grows with its content, so heights taken from the window would never settle.
 const dark=darkMail(m)
 // Hide the light page until its colours are adapted. It appears by itself if that never happens.
 const hold=dark?'<style>@keyframes folioShow{to{opacity:1}}html{opacity:0;animation:folioShow 0s 1s forwards}</style>':''
 const fit='<style>html,body{height:auto!important;min-height:0!important}body{display:flow-root!important}html{overflow-y:hidden!important}</style>'
 return {dark,blocked:blocked&&!allowed,html:'<!doctype html><html><head>'+head+d.head.innerHTML+fit+hold+'</head>'+d.body.outerHTML+'</html>'}
}
// Messages shown in their original colours although the theme is dark.
const lightMail=new Set()
const darkMail=m=>preferences.theme!=='Light'&&!lightMail.has(m.id)
// Colours are [red, green, blue, alpha], from 0 to 255 and from 0 to 1.
function readColour(v){
 const hex=/^#([\da-f]{2})([\da-f]{2})([\da-f]{2})$/i.exec(v)
 if(hex)return [...hex.slice(1).map(x=>parseInt(x,16)),1]
 const n=/^rgba?\(([^)]*)\)$/.exec(v)?.[1].split(/[\s,/]+/).map(Number)
 return n&&n.length>2&&!n.some(Number.isNaN)?[n[0],n[1],n[2],n[3]??1]:null
}
const WHITE=[255,255,255,1]
const mixColour=(a,b,t)=>[0,1,2].map(i=>Math.round(a[i]+(b[i]-a[i])*t)).concat(1)
const rgb=c=>'rgb('+c.slice(0,3).join(', ')+')'
const lightness=c=>(Math.max(...c.slice(0,3))+Math.min(...c.slice(0,3)))/510
const vividness=c=>(Math.max(...c.slice(0,3))-Math.min(...c.slice(0,3)))/255
function contrast(a,b){
 const [x,y]=[a,b].map(c=>{const [r,g,l]=c.map(v=>(v/=255)<=.04045?v/12.92:((v+.055)/1.055)**2.4);return .2126*r+.7152*g+.0722*l+.05})
 return Math.max(x,y)/Math.min(x,y)
}
// White becomes the colour of the reading pane and greys keep their order. Pastels keep a hint of their
// colour. Dark areas and bright ones, such as buttons, stay as designed.
function darkGround(c,pane){
 const l=lightness(c),v=vividness(c)
 if(l<.5||v>.5&&l<.75)return c
 if(v<.08)return mixColour(pane,WHITE,(1-l)*.7)
 const low=Math.min(...c.slice(0,3)),pure=c.slice(0,3).map(x=>(x-low)/v)
 return mixColour(pane,pure,.1+v*.3)
}
// Text on an area that changed. It stays readable, and text that was hidden in the background stays hidden.
function darkInk(c,was,now){
 if(contrast(c,was)<1.2)return now
 let ink=vividness(c)<.08?mixColour([236,239,248],now,lightness(c)*.75):c
 for(let t=.1;t<1&&contrast(ink,now)<4.5;t+=.1)ink=mixColour(ink,WHITE,t)
 return ink
}
function darken(d,blocked){
 const view=d.defaultView,pane=readColour(getComputedStyle(doc).getPropertyValue('--bg').trim())||[32,35,46,1],edits=[],images=[]
 // Read every colour before changing one, because text colours are inherited.
 const visit=(el,was,now)=>{
  const s=view.getComputedStyle(el),set={},picture=s.backgroundImage||'none',own=readColour(s.backgroundColor)
  if(own?.[3]){
   const flat=mixColour(was,own,own[3])
   now=own[3]<1&&now===was?flat:darkGround(flat,pane)
   was=flat
   if(now===flat)was=now
   if(own[3]<1||now!==was)set['background-color']=rgb(now)
  }else if(!own&&s.backgroundColor&&s.backgroundColor!=='transparent')now=was
  // Keep the design above a picture or gradient. Put the original colour below it in case it is transparent.
  if(picture!=='none'&&!(blocked&&/^url\(["']?https:/i.test(picture))){now=was;set['background-color']=rgb(was)}
  const ink=readColour(s.color)
  if(ink){const flat=mixColour(was,ink,ink[3]);set.color=rgb(now===was?flat:darkInk(flat,was,now))}
  if(now!==was){
   for(const edge of ['top','right','bottom','left']){
    const line=parseFloat(s.getPropertyValue('border-'+edge+'-width'))>0&&readColour(s.getPropertyValue('border-'+edge+'-color'))
    if(!line||!line[3])continue
    const flat=mixColour(was,line,line[3])
    const ground=darkGround(flat,pane)
    if(vividness(flat)<.08)set['border-'+edge+'-color']=rgb(mixColour(now,WHITE,.06+(1-lightness(flat))*.8))
    else if(ground!==flat)set['border-'+edge+'-color']=rgb(mixColour(ground,WHITE,.15))
   }
   if(el.tagName==='IMG')images.push(el)
  }
  edits.push([el,set])
  for(const child of el.children)if(child.tagName!=='HEAD')visit(child,was,now)
 }
 visit(d.documentElement,WHITE,WHITE)
 for(const [el,set] of edits)for(const k in set)el.style.setProperty(k,set[k],'important')
 d.documentElement.style.setProperty('animation','none','important')
 d.documentElement.style.setProperty('opacity','1','important')
 return images
}
// Many logos are dark and transparent. A faint glow keeps them readable on the dark page. Pictures that
// touch are slices of one design, and large ones are photos. Both stay as they are.
function outlineLogos(images){
 const all=images.filter(n=>n.naturalWidth>8).map(n=>[n,n.getBoundingClientRect()])
 const near=(a,b)=>a.left<b.right+2&&b.left<a.right+2&&a.top<b.bottom+2&&b.top<a.bottom+2
 for(const [n,r] of all)if(r.width>8&&r.height>8&&r.height<=120&&!all.some(([x,other])=>x!==n&&near(r,other)))
  n.style.setProperty('filter','drop-shadow(0 0 3px rgba(255,255,255,.4))','important')
}
function fitFrame(frame){
 let page=null,turns=0
 const connect=()=>{
  const d=frame.contentDocument
  if(!d?.body||d===page||d.URL!=='about:srcdoc'||d.readyState==='loading')return !!page
  page=d
  if(frame.matches('.dark')){
   const images=darken(d,frame.matches('[data-blocked]')),finish=()=>outlineLogos(images)
   if(d.readyState==='complete')finish();else frame.addEventListener('load',finish,{once:true})
  }
  let times=0,width=0
  const measure=()=>{
   if(!frame.isConnected||times++>60)return
   if(width!==frame.clientWidth){
    // Shrink mail that is wider than the reading pane, down to 60%. Below that it scrolls sideways.
    width=frame.clientWidth;times=0
    for(const k of ['transform','transform-origin','width'])d.body.style.removeProperty(k)
    const wide=d.documentElement.scrollWidth,scale=Math.max(.6,width/wide)
    if(width&&wide>width+1){
     d.body.style.setProperty('transform-origin','0 0','important')
     d.body.style.setProperty('transform','scale('+scale+')','important')
     d.body.style.setProperty('width',wide+'px','important')
    }
   }
   const scrollbar=frame.clientHeight-d.documentElement.clientHeight
   const height=Math.min(40000,Math.ceil(d.body.getBoundingClientRect().bottom)+Math.max(0,scrollbar)+2)
   if(height<10||Math.abs(height-frame.offsetHeight)<2)return
   frame.style.height=height+'px'
   frameHeights.set(+frame.dataset.frame,height)
  }
  measure()
  if(typeof ResizeObserver==='function'){const watch=new ResizeObserver(measure);watch.observe(d.body);watch.observe(frame)}
  frame.addEventListener('load',()=>{times=0;measure()})
  // The frame has no scripts of its own. Give links, menus and shortcuts back to Folio.
  const open=e=>{
   if(e.type==='auxclick'&&e.button!==1)return
   const link=e.target.closest?.('a[href],area[href]')
   if(!link)return
   e.preventDefault()
   const a=document.createElement('a')
   a.href=link.getAttribute('href');a.target='_blank';a.rel='noopener noreferrer';a.click()
  }
  d.addEventListener('click',open);d.addEventListener('auxclick',open)
  d.addEventListener('pointerdown',()=>{menu.style.display='none'})
  d.addEventListener('keydown',e=>{
   const {key,ctrlKey,metaKey,shiftKey,altKey,repeat}=e
   const copy=new KeyboardEvent('keydown',{key,ctrlKey,metaKey,shiftKey,altKey,repeat,bubbles:true,cancelable:true})
   if(!frame.dispatchEvent(copy))e.preventDefault()
  })
  d.addEventListener('contextmenu',e=>{
   if(d.getSelection()?.toString()||e.target.closest?.('a'))return
   const r=frame.getBoundingClientRect()
   if(!frame.dispatchEvent(new MouseEvent('contextmenu',{clientX:r.left+e.clientX,clientY:r.top+e.clientY,bubbles:true,cancelable:true})))e.preventDefault()
  })
  for(const type of ['dragover','drop'])d.addEventListener(type,e=>e.preventDefault())
  return true
 }
 frame.addEventListener('load',connect)
 // Do not wait for slow images before showing the full height.
 const wait=()=>{if(!connect()&&frame.isConnected&&turns++<100)setTimeout(wait,20)}
 wait()
}
let sourceView=null
async function viewSource(id,tab){
 const m=byID(id)
 if(!m)return
 await loadBody(m)
 const html=m.rich||m.html||''
 if(sourceView?.id!==id)sourceView={id}
 const view=sourceView
 view.tab=tab||(html?'html':'full')
 const draw=(text,note='')=>{
  view.text=text
  const shown=text.slice(0,400000)
  modal('Message source','<div class="flex">'+(html?[['html','HTML'],['full','Full message']].map(([k,name])=>'<button class="secondary '+(view.tab===k?'on':'')+'" data-act="sourceTab:'+k+'">'+name+'</button>').join(''):'')+grow+(text?button('Copy','sourceCopy')+button(view.tab==='html'?'Save .html':'Save .eml','sourceSave'):'')+'</div>'
   +(note?'<p class="tip">'+esc(note)+'</p>':'')+(shown.length<text.length?'<p class="tip">Only the first part is shown. Copy or save for the full source.</p>':'')+(text?'<pre class="sourceText" tabindex="0">'+esc(shown)+'</pre>':''),true)
 }
 if(view.tab==='html'){draw(html);return}
 if(!view.raw){
  draw('','Reading the original from your mail server…')
  const panel=shade.firstElementChild
  try{view.raw=Uint8Array.from(atob(await api('original',{id})),c=>c.charCodeAt(0))}
  catch(e){if(panel===shade.firstElementChild)draw('',e.message);return}
  if(panel!==shade.firstElementChild)return
 }
 draw(new TextDecoder().decode(view.raw),'Headers and content as stored on your mail server.')
}
function saveSource(){
 const full=sourceView.tab==='full',link=document.createElement('a')
 link.href=URL.createObjectURL(new Blob([full?sourceView.raw:sourceView.text],{type:'application/octet-stream'}))
 link.download='message-'+sourceView.id+(full?'.eml':'.html');link.click();setTimeout(()=>URL.revokeObjectURL(link.href),40000)
}
const loading=new Map()
async function loadBody(m){
 if(!m?.lazy)return
 if(!loading.has(m.id))loading.set(m.id,api('detail',{id:m.id}).finally(()=>loading.delete(m.id)))
 Object.assign(m,await loading.get(m.id),{lazy:false})
 delete m.index
}
function readBody(m){
 const id=sel
 loadBody(m).then(()=>{
  if(sel!==id||mode||byID(m.id)!==m)return
  const area=main.querySelector('[data-copy="'+m.id+'"]')
  if(area)area.outerHTML=displayMessage(m,m.body)
  main.querySelectorAll('.mailFrame').forEach(fitFrame)
 }).catch(failure)
}
let searchResults=new Map(),searchTimer,searchQueue=new Set()
function bodyMatches(term,id){
 if(!searchResults.has(term)){
  searchResults.set(term,new Set())
  searchQueue.add(term)
  clearTimeout(searchTimer)
  searchTimer=setTimeout(async()=>{
   const terms=Array.from(searchQueue);searchQueue.clear()
   const target=searchResults
   try{
    const hits=await api('searchBody',{terms})
    if(searchResults!==target)return
    for(const [k,v] of Object.entries(hits))target.set(k,new Set(v))
    if(!mode&&!isQuestion(query.value.trim())&&(query.value||Object.hasOwn(custom,folder)))render()
   }catch(e){failure(e)}
  },320)
 }
 return searchResults.get(term)?.has(id)
}

const splitAddresses=v=>v.split(/,(?=(?:[^"]*"[^"]*")*[^"]*$)/).map(x=>x.trim()).filter(Boolean)
// "Vale, Ada" <ada@…>, bob@… reads as Vale, Ada +1.
function recipientName(value){
 const list=splitAddresses(value||'')
 if(!list.length)return ''
 const first=list[0],at=first.lastIndexOf('<')
 const name=at>0?first.slice(0,at).trim().replace(/^"(.*)"$/,'$1').replace(/\\(.)/g,'$1').trim():''
 return (name||bareAddress(first))+(list.length>1?' +'+(list.length-1):'')
}
const bareAddress=v=>(v.match(/<([^<>]*)>\s*$/)?.[1]??v).trim().toLowerCase()
// Compare whole addresses. A longer address can contain a shorter one.
function replyAllCc(m,own,to){
 const skip=new Set([...own,...splitAddresses(to)].map(bareAddress))
 return splitAddresses([m.recipients,m.cc].filter(Boolean).join(', ')).filter(value=>{
  const address=bareAddress(value)
  if(skip.has(address))return false
  skip.add(address);return true
 }).join(', ')
}
function compose(kind='compose',contact,aiBody=''){
 const m=current(),edit=kind==='edit',fwd=kind==='forward',fresh=kind==='compose',reply=!fresh&&!edit&&!fwd
 if(!fresh&&m.lazy){loadBody(m).then(()=>{if(sel===m.id&&!shade.innerHTML)compose(kind,contact,aiBody)}).catch(failure);return}
 if(!fresh&&m.partial){toast('Download this message first.');return}
 // Imported mail and unassigned drafts have no address of their own. Answer from a real account.
 const own=box(fresh?acct:m.acct),a=(own?.id===1&&!edit?null:own)||boxes.find(x=>x.smtp)||boxes.find(x=>x.id!==1)||boxes[0]
 const to=fresh?(contact==null?'':team[contact][1]):edit?m.recipients:fwd?'':m.out?m.recipients:m.reply||m.address
 const allCc=kind==='replyall'?replyAllCc(m,boxes.map(x=>x.address),to):''
 const title=fresh?'':edit?m.title:(fwd?'Fwd: ':'Re: ')+m.title.replace(/^Re: /i,'')
 const refs=edit?(m.refs||[]):reply?[...(m.refs||[]),m.mid].filter(Boolean):[]
 activeDraft={previous:edit?(m.revision||'legacy'):'',key:edit?m.key:crypto.randomUUID(),refs,files:edit||fwd?m.files.map(([n,d],idx)=>[n,{id:m.id,idx,size:d}]):[],saved:edit}
 dirty=false
 const sig='<div id="sigblock">'+signatureMarkup(a.signature||'')+'</div>'
 const quote=fresh||edit?'':'<br><br><div>On '+esc(new Date(m.stamp*1000).toLocaleString('en-GB'))+', '+esc(m.address)+' wrote</div><blockquote>'+esc(m.body).replace(/\n/g,'<br>')+'</blockquote>'
 const body=edit?formatted(m.html||esc(m.body).replace(/\n/g,'<br>'),null,true):esc(aiBody).replace(/\n/g,'<br>')+'<br>'+sig+quote
 modal(edit?'Edit draft':fresh?'New message':fwd?'Forward':kind==='replyall'?'Reply all':'Reply',`
 <label><span>From</span><select id="from">${boxes.filter(x=>x.id!==1||a.id===1).map(x=>`<option value="${x.id}" ${a.id===x.id?'selected':''}>${esc(fromLabel(x)||'Local draft') }${x.smtp?'':' · Drafts only'}</option>`).join('')}</select></label>
 ${textField('To','to',to,'Recipients separated by commas','text','list="contacts"')}<datalist id="contacts">${team.map(([n,addr])=>'<option value="'+esc(addr)+'">'+esc(n)+'</option>').join('')}</datalist>
 <details ${allCc||edit&&(m.cc||m.bcc)?'open':''}><summary class="meta">Cc and Bcc</summary>${textField('Cc','cc',edit?m.cc:allCc)}${textField('Bcc','bcc',edit?m.bcc:'')}</details>
 ${textField('Subject','title',title,'Subject')}
 <div class="actions">${btn('Bold','Bold','format:bold')}${btn('Italic','Italic','format:italic')}${btn('Underline','Underline','format:underline')}${div}${btn('Paperclip','Attach files','upload')}${btn('PencilLine','Insert signature','signature')}${btn('Sparkles','Polish with local Ollama','polish','accent')}${grow}<span id="saved" class="meta"></span></div>
 <div id="body" role="textbox" aria-label="Message" contenteditable="true" class="field">${body}</div>
 <div id="chips"></div><div id="feedback"></div><hr><div class="flex">${btn('Trash2','Discard draft','discard')}${grow}${button('Save draft','save')}${button('Send','send',true)}</div>`,true)
 const allowed=()=>{const el=$('[data-act=send]');el.disabled=!box(+$('#from').value).smtp;el.title=el.disabled?'Set up SMTP in Accounts to send':'Send (Ctrl+Enter)'}
 allowed();$('#from').onchange=()=>{
  allowed()
  const el=$('#sigblock')
  if(el)el.innerHTML=signatureMarkup(box(+$('#from').value).signature||'')
  markDirty()
 }
 $('#body').onpaste=e=>{e.preventDefault();document.execCommand('insertText',false,e.clipboardData.getData('text/plain'))}
 $('#body').ondrop=e=>e.preventDefault()
 $('.modal').oninput=markDirty
 chips();$(to?'#body':'#to').focus()
 if(kind==='attach')$('#upload').click()
 if(aiBody||fwd)markDirty()
}
function chips(){$('#chips').innerHTML=activeDraft.files.map(([n,f],i)=>`<div class="flex">${icon('Paperclip','small')}<span class="ell">${esc(n)}</span><span class="meta">${bytes(f.size)}</span>${btn('X','Remove','remove:'+i)}</div>`).join('')}
function addFiles(files){
 if(!activeDraft)compose()
 const x=[...activeDraft.files,...Array.from(files,f=>[f.name,f])]
 if(x.reduce((s,a)=>s+a[1].size,0)>20971520){toast('20 MiB attachment limit');return}
 activeDraft.files=x;chips();markDirty()
}
$('#upload').onchange=e=>{addFiles(e.target.files);e.target.value=''}
document.addEventListener('dragover',e=>{if(e.dataTransfer.types.includes('Files'))e.preventDefault()})
document.addEventListener('drop',e=>{
 if(e.dataTransfer.files.length){e.preventDefault()
 if(saving||shade.innerHTML&&!activeDraft)return
 addFiles(e.dataTransfer.files)}
})
// Read draft files once before the first overwrite. Never resolve an old slot after saving.
async function stableFile(name,f){
 if(f instanceof File){
  if(!fileContent.has(f))fileContent.set(f,as64(f).catch(e=>{fileContent.delete(f);throw e}))
  return {name,data:await fileContent.get(f)}
 }
 if(!f.snapshot){
  const copy=await api('file',{id:f.id,index:f.idx})
  if(copy.name!==name)throw Error('Attachment changed. Reopen this draft.')
  f.snapshot=copy
 }
 return f.snapshot
}
const fileContent=new WeakMap()
if(typeof window.addEventListener==='function'){
 window.addEventListener('beforeunload',event=>{
  if(activeDraft&&(dirty||saving)){event.preventDefault();event.returnValue=true}
 })
 document.addEventListener('visibilitychange',()=>{
  if(document.hidden&&activeDraft&&dirty&&!saving)saveDraft('auto').catch(failure)
 })
}
function markDirty(){
 dirty=true;clearTimeout(autoTimer)
 if($('#saved'))$('#saved').textContent='Editing…'
 autoTimer=setTimeout(()=>{if(activeDraft&&dirty)saveDraft('auto').catch(failure)},650)
}
async function composeData(){
 const field=$('#body'),a=activeDraft
 const msg={key:a.key,previous:a.previous,revision:crypto.randomUUID(),acct:+$('#from').value,to:$('#to').value.trim(),cc:$('#cc').value.trim(),bcc:$('#bcc').value.trim(),title:$('#title').value,body:field.innerText||field.textContent,html:formatted(field.innerHTML,null,true),refs:a.refs}
 msg.files=await Promise.all(a.files.map(([name,f])=>stableFile(name,f)))
 return msg
}
// Only what this person wrote can promise a file. Skip quoted mail, the signature and a reply's subject.
function mentionsFile(){
 const inline=/^(?:A|B|CODE|EM|I|S|SPAN|STRONG|U)$/
 const read=n=>n.nodeType===3?n.nodeValue:n.nodeName==='BLOCKQUOTE'?' ':Array.from(n.childNodes||[],read).join('').replace(/^|$/g,inline.test(n.nodeName)?'':' ')
 const words=n=>read(n).replace(/\s+/g,' ').trim()
 const sig=document.createElement('div'),title=$('#title').value
 sig.innerHTML=signatureMarkup(box(+$('#from').value).signature||'')
 const text=words($('#body')).replace(words(sig),' ')+' '+(/^\s*(?:re|r|fwd?|i)\s*:/i.test(title)?'':title)
 return /\b(?:attach(?:ed|es|ing|ments?)?|enclos(?:ed|ing|ures?)|alleg(?:at[aeio]|o|a|hi|hiamo|ar\w*|and\w*|her\w*))\b/i.test(text)
}
let autosave=null,sendQueued=false
async function saveDraft(kind){
 if(kind==='send'&&autosave){
  // Sending right after typing meets the autosave. Wait for it instead of asking to try again.
  if(sendQueued)return
  const d=activeDraft
  sendQueued=true
  try{await autosave}finally{sendQueued=false}
  if(d!==activeDraft)return
 }
 if(kind!=='auto'||saving)return storeDraft(kind)
 autosave=storeDraft(kind)
 try{await autosave}finally{autosave=null}
}
async function storeDraft(kind){
 if(!activeDraft)return
 if(saving){if(kind==='auto')markDirty();else toast('A save is in progress. Try again in a moment.');return}
 if(kind==='close'&&!dirty&&!activeDraft.saved){close();return}
 clearTimeout(autoTimer);saving=true
 try{
  const d=activeDraft
  if(kind==='discard'){
   if(!await ask('Discard this draft and any Folio-managed server copy?','Discard')){markDirty();return}
   if(d.saved){await api('discard',{key:d.key,previous:d.previous});if(boxes.some(b=>b.syncDrafts))queueSync()}
   close();await reload();return
  }
  if(kind==='send'){
   if(!$('#to').value.trim()||!box(+$('#from').value).smtp)throw Error('Choose an SMTP account and recipient.')
   if(!d.files.length&&mentionsFile()&&!await ask('This email mentions an attachment, but no file is attached. Send it anyway?','Send anyway')){markDirty();return}
   if($('#body').textContent?.includes('[?]')&&ownText().includes('[?]')&&!await ask('This email still has a [?] to fill in. Send it anyway?','Send anyway')){markDirty();return}
   $('.modal').inert=true
   $('#saved').textContent='Sending…'
  }
  dirty=false
  const payload=await composeData()
  const id=await api('draft',payload)
  d.previous=payload.revision;d.saved=true
  if(box(payload.acct)?.syncDrafts&&kind!=='send')queueSync(kind==='auto'?12000:1200)
  if(kind==='auto'){$('#saved').textContent=dirty?'Editing…':'Saved locally';return}
  if(dirty){markDirty();return}
  if(kind==='send'){
   const r=await api('send',{...payload,confirmed:true})
   const b=payload.acct;if(box(b)?.twoWay)queueSync();close();acct=b;await reload();change('Sent')
   if(r.refused.length)modal('Some addresses were refused','<p class="error">'+esc(r.refused.join(', '))+'</p>')
   else toast(box(b)?.twoWay?'SMTP accepted · Sent sync pending':'Accepted by SMTP · copy stored locally')
   return
  }
  close();await reload()
  if(kind==='save'){acct=payload.acct;change('Drafts');read(id)}
  toast('Draft saved locally')
 }catch(e){if(activeDraft){dirty=true;$('.modal').inert=false;if($('#saved'))$('#saved').textContent='Check draft · '+e.message}throw e}
 finally{saving=false}
}
let askState=null
const askDate=m=>new Date(m.stamp*1000).toLocaleString('en-GB',{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'})
const askModel=()=>options.model&&!/cloud/i.test(options.model)
const starters=[
 {name:'Order requests',q:'Who last asked me to place an order?'},
 {name:'Unread invoices',q:'Unread invoices'},
 {name:'Quotes · 30 days',q:'Preventivi negli ultimi 30 giorni'},
 {name:'Deliveries this week',q:'Deliveries this week'}
]
const savedQuestions=()=>options.smartQuestions||[]
const smartQuestions=()=>starters.filter(item=>!sidePrefs().hidden?.includes(item.name)).concat(savedQuestions())
function smartActions(){
 const q=$('#askText').value.trim(),i=savedQuestions().findIndex(x=>x.q===q)
 $('#saveSlot').innerHTML=!q?'':i>=0?button('Remove view','smartRemove:'+i):button('Save view','smartSave')
}
function smartSave(){
 const q=$('#askText').value.trim()
 if(!q)return
 const slot=$('#saveSlot')
 slot.innerHTML='<form class="flex examples" id="viewForm"><input aria-label="View name" maxlength="36" required placeholder="View name"><button class="primary">Save</button></form>'
 const field=slot.querySelector('input')
 field.value=q.slice(0,36);field.select()
 $('#viewForm').onsubmit=e=>{
  e.preventDefault()
  const name=field.value.trim()
  if(!name||starters.concat(savedQuestions()).some(x=>x.name.toLowerCase()===name.toLowerCase()))return toast('Choose a unique view name')
  options.smartQuestions=[...savedQuestions(),{name,q}]
  persist();close();toast('Saved to AI Smart Views')
  smartOpen(savedQuestions().at(-1)).catch(failure)
 }
}
// A saved question opens in the mail list, like any other view.
let smartState=null
const smartView=()=>folder.startsWith('smart:')
const newest=()=>mail.reduce((n,m)=>Math.max(n,m.id),0)
function smartOpen(item){
 smartState={name:item.name,question:item.q,account:acct,found:new Set()}
 change('smart:'+item.name)
 return smartSearch()
}
const smartRows=()=>smartState.data.hits.filter(m=>(!smartState.only||m.likely)&&(!smartState.person||m.people?.some(p=>p.address===smartState.person)))
function smartFilter(){
 smartState.answer='';smartState.sources=[]
 smartState.found=new Set(smartRows().map(m=>m.id))
}
async function smartSearch({expand=false,refresh=false}={}){
 const s=smartState
 if(s.busy)return
 s.busy=expand?'Expanding the search with '+options.model+'…':'Searching…';s.error='';s.top=newest()
 if(!refresh)render()
 try{
  const data=await api('askSearch',{question:s.question,account:s.account,expand,near:!expand,translate:!expand&&!refresh&&!!askModel()})
  if(!data.hits.length&&data.near?.length){data.hits=data.near.slice(0,10);data.meaning=true;data.filters=[...data.filters,'Closest in meaning']}
  if(data.hits.some(m=>!byID(m.id)))await reload()
  if(s!==smartState)return
  const first=!s.data
  s.data=data;s.expanded=expand
  if(first||!data.hits.some(m=>m.likely))s.only=data.requests&&data.hits.some(m=>m.likely)
  // Keep a summary while its messages are still the ones listed.
  const before=[...s.found].join()
  if(before!==smartRows().map(m=>m.id).join())smartFilter()
 }catch(e){s.error=e.message}
 finally{s.busy=''}
 if(s===smartState&&smartView()&&!mode)render(!refresh&&!query.value)
}
function smartRefresh(){
 // Include new mail. Questions that need the model are repeated only when opened.
 const s=smartState
 if(smartView()&&!mode&&s?.data&&!s.busy&&!s.expanded&&!s.data.filters.includes('Local AI')&&newest()>s.top)smartSearch({refresh:true}).catch(failure)
}
async function smartSum(){
 const s=smartState,rows=smartRows().slice(0,8)
 if(s.busy||!rows.length)return
 s.busy='Summarising with '+options.model+'…';s.error='';render()
 try{
  s.answer=await api('askSummary',{account:s.account,question:s.question,ids:rows.map(m=>m.id),excerpts:rows.map(m=>m.excerpt),related:Object.fromEntries(rows.map(m=>[m.id,m.related||[]])),near:!!s.data.meaning})
  s.sources=rows.map(m=>m.id)
 }catch(e){s.error=e.message}
 finally{s.busy=''}
 if(s===smartState&&smartView()&&!mode)render()
}
function smartTools(){
 const s=smartState,d=s?.data
 if(!s)return ''
 const likely=d?.hits.filter(m=>m.likely).length||0
 const people=d?.contact?d.contacts.slice(0,8).map((p,i)=>button(p.name||p.address,'smartPerson:'+i,s.person===p.address)).join(''):''
 const actions=!d||s.busy?'':(d.order&&likely?button('Likely requests · '+likely,'smartOnly:1',s.only)+button('All matches · '+d.hits.length,'smartOnly:0',!s.only):'')+people
  +(!d.contact&&askModel()?(s.found.size?button('Summarise','smartSum'):'')+(s.expanded?'':button('Expand with AI','smartExpand')):'')
 const note=s.error||s.busy||(!d?'Searching…':(d.contact?d.contacts.length+' contact'+(d.contacts.length===1?'':'s'):d.scanned.toLocaleString()+' messages checked')+d.filters.map(x=>' · '+x).join(''))
 const answer=s.answer?'<div class="smartAnswer">'+esc(s.answer).replace(/\[(\d)\]/g,(x,n)=>s.sources[n-1]?'<button data-act="read:'+s.sources[n-1]+'" title="Open this email">'+x+'</button>':x)+'</div><div class="meta">AI summary of the newest '+s.sources.length+' · Check the emails</div>':''
 return '<div class="followTools smartTools"><div class="flex"><span title="'+esc(s.question)+'">'+esc(s.question)+'</span></div><div class="meta" role="status">'+esc(note)+'</div>'+(actions?'<div class="flex">'+actions+'</div>':'')+answer+'</div>'
}
function askDialog(initial){
 const q=initial??query.value.trim()
 if(initial!==undefined)askState=null
 if(!askState||askState.account!==acct||q&&q!==askState.question)askState={account:acct,question:q}
 const state=askState
 modal('Ask mail',`<p class="meta">${esc(accounts[acct])} · Downloaded mail · Italian and English</p>
 <form id="askForm" class="flex"><input id="askText" aria-label="Question" maxlength="400" placeholder="Who last asked me to place an order?" required value="${esc(state.question)}"><button type="submit" class="primary">Search</button></form>
 <div class="flex examples">${button('Chi mi ha chiesto di fare un ordine?','askOrders')}${button('Who asked for samples?','askSamples')}</div>
 <div class="flex examples"><span class="meta">Try “Mia at Example”, “Trova Mia di Example” or “PDF di ieri”</span>${grow}<div id="saveSlot"></div></div>
 <div id="askResults" aria-live="polite"></div>`,true)
 $('#askForm').onsubmit=e=>{e.preventDefault();askRun(false)}
 $('#askText').oninput=smartActions
 smartActions()
 $('#askText').select()
 askDraw(state)
}
function contactResults(s,target){
 const {contacts,hits,filters}=s.data
 const list=s.person?hits.filter(m=>m.people.some(p=>p.address===s.person)):hits
 const batch=list.slice(s.offset,s.offset+8)
 const people=contacts.map(({name,address},i)=>
  `<button data-act="contactFilter:${i}" class="${s.person===address?'on':''}" aria-pressed="${s.person===address}">${esc(name||address)}${name&&name!==address?'<small>'+esc(address)+'</small>':''}</button>`).join('')
 target.innerHTML=`<p class="tip">From, To and CC · ${filters.map(esc).join(' · ')} · ${contacts.length} contact${contacts.length===1?'':'s'}</p>
 <div class="askPeople">${people}</div>
 ${!contacts.length?'<p class="tip">No matching addresses in this mailbox. Try a surname, an email address or All accounts.</p>':''}
 <div class="flex askBar">${s.person?button('All contacts','contactFilter:all'):''}<span>${list.length} messages · Newest first</span>${grow}
 ${list.length?s.offset+1+'–'+(s.offset+batch.length)+' / '+list.length:''}
 ${s.offset?btn('ChevronLeft','Previous eight','askPrev'):''}${s.offset+8<list.length?btn('ChevronRight','Next eight','askNext'):''}</div>
 ${batch.map(m=>`<button class="askHit" data-act="askOpen:${m.id}"><span class="flex"><b class="ell">${m.people.filter(p=>!s.person||p.address===s.person).map(p=>esc(p.role+' · '+p.address)).join(' · ')}</b>${grow}<time>${askDate(m)}</time></span><strong>${esc(m.title)}</strong><span>${m.headerOnly?'Header only':esc(m.excerpt)}</span><small>${esc(accounts[m.acct])} · From ${esc(m.name)}</small></button>`).join('')}`
}
function nearNote(d){
 if(d.near_error)return 'Search by meaning is not available: '+esc(d.near_error)+' Showing exact words only.'
 if(options.meaning!==true)return 'Only emails with all your words are found. '+button('Turn on search by meaning','ai')
 return meaningInfo.total&&meaningInfo.done<meaningInfo.total?'Search by meaning has read '+meaningInfo.done.toLocaleString()+' of '+meaningInfo.total.toLocaleString()+' emails so far, newest first.':''
}
function askDraw(s){
 if(s!==askState||!$('#askResults'))return
 const target=$('#askResults')
 if(!s.data){target.innerHTML='<p class="tip">'+esc(s.error||(s.busy?'Searching locally… The first contact search builds an address index.':'Search across folders and subjects. '+(askModel()?'Your local model will summarize up to eight matches at a time.':'Set up a local model in Settings → Local AI for summaries.')) )+'</p>';return}
 if(s.data.contact)return contactResults(s,target)
 const {scanned,partial,order,hits}=s.data
 const matches=hits.filter(m=>m.likely)
 const list=askRows(s),near=s.data.near||[]
 const batch=list.slice(s.offset,s.offset+8)
 const latest=matches[0]
 const nav=`<div class="flex askBar">${near.length?button('Best matches','askNear',s.near):''}${order?button('Likely requests · '+matches.length,'askLikely',s.only):''}${button((near.length?'All words · ':'All matches · ')+hits.length,'askAll',!s.only&&!s.near)}${grow}${list.length?s.offset+1+'–'+(s.offset+batch.length)+' / '+list.length:''}${s.offset?btn('ChevronLeft','Previous eight','askPrev'):''}${s.offset+8<list.length?btn('ChevronRight','Next eight','askNext'):''}</div>`
 target.innerHTML=`<p class="tip">${scanned.toLocaleString()} messages checked${partial?' · '+partial+' header-only messages skipped':''} · ${s.near?'Closest in meaning first. The lower ones may be unrelated':'Newest first'}${s.data.filters.map(x=>' · '+esc(x)).join('')}</p>
 <p class="tip" id="nearNote">${nearNote(s.data)}</p>
 ${s.near?'':latest?`<div class="askLead">Latest likely request · <b>${esc(latest.name)}</b> · ${askDate(latest)}</div>`:order?'<p class="tip">No clear order request identified. Check the broader matches.</p>':''}
 ${nav}
 <div class="askSummary">${esc(s.answer||s.error||(s.busy?'Working with '+options.model+'…':!askModel()?'Set up Settings → Local AI for Qwen summaries.':'Select a message to open it.'))}</div>
 <div class="flex askBar">${s.answer?'<span class="meta">AI summary of this page · Check the sources</span>':''}${grow}${askModel()&&!s.busy?(s.near?'':button('Expand search with AI','askExpand'))+(batch.length?button('Summarize','askSum'):''):''}</div>
 ${batch.map((m,i)=>`<button class="askHit" data-act="askOpen:${m.id}"><span class="flex"><b class="ell">[${i+1}] ${esc(m.name)} · ${esc(m.address)}</b>${grow}<time>${askDate(m)}</time></span><strong>${esc(m.title)}</strong><span>${esc(m.excerpt)}</span><small>${esc(accounts[m.acct])}${m.outgoing?' · Sent':m.likely?' · Likely request':''}</small></button>${m.related.map(byID).filter(Boolean).map(r=>`<button class="askLink" data-act="askOpen:${r.id}">${icon('Reply')}<span class="ell">${esc(r.name)} · ${esc(r.title)}</span><time>${askDate(r)}</time></button>`).join('')}`).join('')||'<p class="tip">No matches. Try a product, supplier or shorter question.</p>'}`
}
async function askRun(expand){
 smartActions()
 const question=$('#askText').value.trim()
 if(!question)return
 const s=askState={question,account:acct,offset:0,busy:true,found:askState?.found}
 askDraw(s)
 if(options.meaning===true)refreshMeaning().catch(()=>{})
 try{
  s.data=await api('askSearch',{question,account:acct,expand,near:!expand})
  // A question about order requests has its own list. Everything else starts with the best match.
  s.only=s.data.requests&&(!s.data.near?.length||s.data.hits.some(m=>m.likely))
  s.near=!s.only&&!!s.data.near?.length
  s.found=new Set(askRows(s).map(m=>m.id))
  s.busy=false
  if(s!==askState||!$('#askResults'))return
  askDraw(s)
  // Show the first matches at once. Then add those for the translated question and answer.
  if(s.near&&askModel()){
   s.busy=true;askDraw(s)
   const data=await api('askSearch',{question,account:acct,near:true,translate:true})
   s.busy=false
   if(s!==askState||!$('#askResults'))return
   if(data.near.length&&s.near&&!s.offset){s.data=data;s.found=new Set(askRows(s).map(m=>m.id))}
   askDraw(s)
  }
  if(!s.data.contact&&askModel()&&askRows(s).length)await askSum()
 }catch(e){s.error=e.message;s.busy=false;askDraw(s)}
}
const askRows=s=>s.near?s.data.near:s.data.hits.filter(m=>(!s.only||m.likely)&&(!s.person||m.people.some(p=>p.address===s.person)))
async function askSum(){
 const s=askState
 const rows=askRows(s).slice(s.offset,s.offset+8)
 if(!rows.length||s.busy)return
 s.busy=true;s.answer='';s.error='';askDraw(s)
 try{
  s.answer=await api('askSummary',{account:s.account,question:s.question,ids:rows.map(m=>m.id),excerpts:rows.map(m=>m.excerpt),related:Object.fromEntries(rows.map(m=>[m.id,m.related])),near:!!s.near})
 }catch(e){s.error=e.message}
 finally{s.busy=false;askDraw(s)}
}
function askPage(k){
 const old=askState
 const s=askState={...old,busy:false,error:'',answer:'',offset:0}
 if(k==='askNext'||k==='askPrev')s.offset=old.offset+(k==='askNext'?8:-8)
 else{s.only=k==='askLikely';s.near=k==='askNear'}
 s.found=new Set(askRows(s).map(m=>m.id))
 askDraw(s)
 if(!s.data.contact&&askModel())askSum()
}
async function askOpen(id){
 if(!byID(id))await reload()
 if(!byID(id)){toast('Message no longer cached.');return}
 askState.found.add(id);close();change('Ask mail');read(id)
}


function aiSettings(){
 settingsPage('Local AI',`<p class="tip">Use a downloaded Ollama model to review follow-ups in either list. Suggestions require your approval. Optional. Leave the model empty to keep AI off. Folio uses Ollama on demand. Eco frees memory after each response and can slow the next request. Ask mail sends your question, up to eight matches and excerpts of linked replies per answer. Summaries and reply drafts use the open conversation, and Polish uses your draft. Attachments are excluded. Choose a locally hosted model.</p>${textField('Model','model',options.model||'','e.g. qwen3.5:9b')}<label>Memory use<select id="aiMemory"><option value="short">Standard · release after 30 seconds</option><option value="eco" ${options.aiMemory==='eco'?'selected':''}>Eco · release immediately</option><option value="warm" ${options.aiMemory==='warm'?'selected':''}>Keep ready for 5 minutes</option></select></label>${checkField('Check new mail in the background and suggest follow-ups','autoReview',options.autoReview===true)}<p class="tip">Folio checks Inbox and Sent mail from the last seven days, one message at a time, while it is open or in the tray. Newsletters are skipped. This uses your computer’s processor or graphics card. Suggestions wait for your approval.</p>${checkField('Search by meaning in Ask mail','meaning',options.meaning===true)}<p class="tip">Find an email when you do not remember its words or who sent it, in Italian and English. This needs a second, small Ollama model (embeddinggemma, about 620 MB). Folio then reads your downloaded mail once in the background, on this computer.</p><div class="flex"><span id="meaningState" class="meta" role="status"></span>${grow}<span id="meaningPull"></span></div><div class="flex formend">${grow}${button('Turn off','aioff')}${button('Save','aimodel',true)}</div>`)
 refreshMeaning().catch(failure)
}
let meaningInfo={state:'off',done:0,total:0,pull:{}}
async function refreshMeaning(data={}){
 meaningInfo=await api('meaning',data)
 const out=$('#meaningState'),{state,done,total,error,pull,enabled}=meaningInfo
 if(!out)return
 out.textContent=pull.running?'Downloading the search model · '+pull.percent+'%':pull.error||(!enabled?(pull.percent===100?'The search model is ready.':''):state==='error'?error:done<total?(state==='waiting'?'Paused · ':'Reading your mail · ')+done.toLocaleString()+' of '+total.toLocaleString():total?'Ready · '+total.toLocaleString()+' emails':'Starting…')
 $('#meaningPull').innerHTML=pull.running||enabled&&state!=='error'?'':button('Download search model','meaningPull')
 clearTimeout(meaningTimer)
 meaningTimer=setTimeout(()=>{if($('#meaningState'))refreshMeaning().catch(()=>{})},2000)
}
let meaningTimer
async function assistantTask(k,m,el){
 if(k==='summary'&&brief){brief=false;reader();return}
 if(!options.model){if(activeDraft)throw Error('Choose an Ollama model in Settings → Local AI first.');aiSettings();return}
 if(k==='suggest'){replyDialog(m);return}
 el.disabled=true;el.classList.add('spin')
 try{
  if(k==='polish'){await polish();return}
  const {text,cut}=await api('write',{task:'summary',ids:threadIds(m)})
  const now=current()
  if(!shade.innerHTML&&m.id===sel&&now){now.summary=text;now.summaryCut=cut;brief=true;reader()}
 }finally{el.disabled=false;el.classList.remove('spin')}
}
// The open message, then earlier ones from new to old.
const threadIds=m=>[m.id,...m.parents.slice().reverse().map(x=>x.id)]
const replyNotes=new Map()
function replyDialog(m){
 modal('Draft reply with AI',`<label class="stack" for="replyNote">What do you want to say? (optional)</label>
 <textarea id="replyNote" class="sig" maxlength="2000" placeholder="e.g. Yes, but only from Tuesday"></textarea>
 <p class="tip">Folio writes the reply on this computer, in the language of the email. You can edit it before sending. Facts that only you know are marked [?].</p>
 <div id="feedback"></div><div class="flex formend"><span id="replyState" class="meta" role="status"></span>${grow}${button('Write draft','replyDraft',true)}</div>`)
 const field=$('#replyNote')
 field.value=replyNotes.get(m.id)||''
 field.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();if(!e.repeat)$('[data-act=replyDraft]').click()}}
}
async function replyDraft(el){
 const field=$('#replyNote'),m=current()
 if(!field||!m||el.disabled)return
 replyNotes.set(m.id,field.value.trim())
 el.disabled=field.disabled=true;$('#replyState').textContent='Writing… this can take a minute.'
 try{
  const {text,cut}=await api('write',{task:'reply',ids:threadIds(m),note:field.value.trim()})
  const now=current()
  if(now?.id===m.id)await loadBody(now)
  // Closing the dialog cancels the draft.
  if(!field.isConnected||sel!==m.id)return
  compose('reply',null,text)
  if(cut)toast('Long conversation. AI did not read all of it.')
 }catch(e){if(field.isConnected)throw e}
 finally{if(field.isConnected){el.disabled=field.disabled=false;$('#replyState').textContent=''}}
}
// What this person wrote in the draft: everything above the signature and the quoted mail.
// The editor can wrap these in new paragraphs, so look at every level.
function ownRange(){
 const body=$('#body'),flat=n=>n.textContent.replace(/\s+/g,''),sig=document.createElement('div')
 sig.innerHTML=signatureMarkup(box(+$('#from').value).signature||'')
 const quote=body.querySelector('blockquote'),intro=quote?.previousElementSibling
 const mark=$('#sigblock')||flat(sig)&&[...body.querySelectorAll('div')].find(n=>flat(n)===flat(sig))
 const above=mark&&(!quote||mark.compareDocumentPosition(quote)&Node.DOCUMENT_POSITION_FOLLOWING)
 const end=above?mark:intro?.nodeName==='DIV'&&/ wrote\s*$/.test(intro.textContent)?intro:quote
 const range=document.createRange()
 range.selectNodeContents(body)
 if(end)range.setEndBefore(end)
 return range
}
const ownText=()=>plainText([...ownRange().cloneContents().childNodes])
function plainText(nodes){
 let out=''
 const line=()=>{if(out&&!out.endsWith('\n'))out+='\n'}
 const walk=n=>{
  if(n.nodeType===3)out+=n.nodeValue
  else if(n.nodeName==='BR')out+='\n'
  else{
   const block=/^(?:DIV|P|LI|UL|OL|H\d|TABLE|TR|PRE)$/.test(n.nodeName)
   if(block)line()
   if(n.nodeName==='LI')out+='- '
   n.childNodes.forEach(walk)
   if(block)line()
  }
 }
 nodes.forEach(walk)
 return out.replace(/\u00a0/g,' ').trim()
}
async function polish(){
 const draft=activeDraft,text=ownText()
 if(!text)throw Error('Write your message first. The signature and quoted mail are not polished.')
 const answer=(await api('write',{task:'polish',text})).text
 const same=()=>draft===activeDraft&&ownText()===text
 if(!same())return
 if(answer===text){toast('Nothing to change');return}
 if(!await ask(answer+'\n\nReplace your text? Bold and other formatting is removed. The signature and quoted mail stay.','Replace')||!same())return
 const fresh=document.createElement('div')
 fresh.innerHTML=esc(answer).replace(/\n/g,'<br>')+'<br>'
 ownRange().deleteContents()
 $('#body').prepend(...fresh.childNodes)
 markDirty()
}
let calData={calendars:[],events:[]}
const calReq=(op,args={})=>api('calendar',{year,month:month+1,op,...args})
// Events by month. A month is read again after five minutes, or sooner after a change.
const calMonths=new Map()
let calWarning=''
function monthsInView(){
 const grid=$('#calGrid'),now=year+'-'+month,found=new Set([now])
 if(grid?.clientHeight)for(const r of grid.children)if(r.offsetTop+r.offsetHeight>grid.scrollTop&&r.offsetTop<grid.scrollTop+grid.clientHeight){
  for(const c of [r.firstElementChild,r.lastElementChild]){const [y,m]=c.dataset.day.split('-');found.add(y+'-'+(m-1))}
 }
 return [...found]
}
async function loadEvents(refresh){
 const seq=++calendarSeq
 if(refresh!=='scroll')calMonths.forEach(x=>x.at=0)
 for(const [n,k] of monthsInView().entries()){
  const [y,m]=k.split('-').map(Number)
  if(refresh==='scroll'&&Date.now()-(calMonths.get(k)?.at??0)<285000)continue
  // Show the saved events first. The server can take a moment.
  for(const op of refresh===true&&!n?['refresh']:calMonths.has(k)?['auto']:['list','auto']){
   const data=await api('calendar',{year:y,month:m+1,op})
   if(mode!==1)return
   if((calMonths.get(k)?.seq??0)<=seq){
    data.events.sort((a,b)=>a.date.localeCompare(b.date)||a.time.localeCompare(b.time))
    calMonths.set(k,{events:data.events,seq,at:op==='list'?0:Date.now()})
    drawMonth(k)
   }
   if(seq!==calendarSeq)return
   calData=data;calendarButtons()
   const warning=data.warnings[0]||(data.servers.some(s=>s.status==='pending')?'Review the calendar server to continue setup.':'')
   if(warning&&(warning!==calWarning||op==='refresh'))toast(warning)
   else if(op==='refresh')toast('Calendar refreshed')
   calWarning=warning
  }
 }
}
function drawMonth(k){
 const [y,m]=k.split('-').map(Number),grid=$('#calGrid'),name=y+'-'+String(m+1).padStart(2,'0')
 if(!grid)return
 grid.querySelectorAll('[data-day^="'+name+'"] .event').forEach(x=>x.remove())
 calMonths.get(k).events.forEach((e,i)=>{
  if(acct&&e.linked&&acct!==e.linked)return
  const cell=grid.querySelector('[data-day="'+e.date+'"]')
  if(!cell)return
  const tag=document.createElement('button');tag.className='event';const hue=accountColor(e.linked??e.sourceId??e.calendar)
  tag.style.borderLeft='4px solid '+hue
  tag.style.background=hue+'24'
  tag.style.color='var(--ink)'
  tag.textContent=[e.time,e.title,accounts[e.linked]||e.calendar].filter(Boolean).join(' · ')
  tag.title=tag.textContent;tag.dataset.act='event:'+k+':'+i;cell.append(tag)
 })
}
function calendarButtons(){
 const open=editable().length>0
 if($('#newEvent'))$('#newEvent').style.display=open?'':'none'
 document.querySelectorAll('#calGrid [data-day]').forEach(x=>{if(open){x.dataset.act='newEvent:'+x.dataset.day;x.title='New event'}else{delete x.dataset.act;x.removeAttribute('title')}})
 if($('#reviewServer'))$('#reviewServer').style.display=calData.servers?.some(s=>s.status==='pending')?'':'none'
}
// Calendars that take changes: iCloud and mail providers. Private links and imported files are read-only.
const editable=()=>calData.calendars.filter(c=>c.writable&&!c.locked&&(!acct||!c.linked||c.linked===acct))
const showDay=d=>new Date(d+'T00:00').toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short',year:'numeric'})
let openEvent=null
const guestName=g=>g.name?(/[",<>@]/.test(g.name)?'"'+g.name.replace(/["\\]/g,'')+'"':g.name)+' <'+g.address+'>':g.address
const guestAnswer={ACCEPTED:'accepted',DECLINED:'declined',TENTATIVE:'maybe'}
async function showEvent(id){
 const [k,i]=id.split(':'),e=calMonths.get(k)?.events[i]
 if(!e)return
 const c=calData.calendars.find(c=>c.id===e.sourceId)
 openEvent=null
 const when=e.first?showDay(e.first)+' – '+showDay(e.last)+(e.time?' · starts '+e.time:''):showDay(e.date)+(e.time?' · '+e.time:'')
 const draw=(note,buttons='')=>modal(e.title,`<p id="eventWhen">${esc(when)}</p>${e.place?'<p>'+esc(e.place)+'</p>':''}<p class="meta">${esc([accounts[e.linked],e.calendar].filter(Boolean).join(' · '))}</p>${note}<div id="feedback" role="status"></div>${buttons}`)
 if(!e.href||!c?.writable||c.locked){draw('<p class="tip">'+(c?.locked?'Unlock the account to change this event.':'This calendar is read-only in Folio.')+'</p>');return}
 draw('<p class="tip">Loading…</p>')
 const page=shade.firstElementChild
 let full
 try{full=await calReq('eventRead',{id:c.id,href:e.href})}
 catch(x){if(page===shade.firstElementChild)draw('<p class="error">'+esc(x.message)+'</p>');return}
 if(page!==shade.firstElementChild)return
 openEvent={...full,id:c.id,calendar:c.name}
 const until=full.allDay||full.repeats||e.first||full.end===full.start?'':'–'+full.end.slice(11)
 const group=full.guests.length>0,series=group&&full.repeats
 const people=!group?'':`<p class="eventGuests"><strong>Guests</strong> · ${full.guests.map(g=>esc(g.name||g.address)+(full.sends==='server'||!full.mine?' <span class="meta">'+(guestAnswer[g.answer]||'no answer yet')+'</span>':'')).join(', ')}</p>`
 const stop=!full.mine?'Organised by '+full.organiser+'. Answer or remove this event in your calendar app.':series?'Folio cannot change a repeating event that has guests. Use your calendar app.':group&&!full.sends?'Folio cannot tell the guests about changes, because this calendar has no account for sending. Use your calendar app.':''
 draw((full.notes?'<p class="eventNotes">'+esc(full.notes)+'</p>':'')+people+(stop?'<p class="tip">'+esc(stop)+'</p>':full.repeats?'<p class="tip">This event repeats. You can change its text here for all dates, or delete the whole series.</p>':group&&full.sends==='mail'?'<p class="tip">Guests answer by email.</p>':''),
  stop?'':`<div class="flex formend">${button(full.repeats?'Delete series':'Delete','deleteEvent')}${grow}${button('Edit','editEvent',true)}</div>`)
 $('#eventWhen').textContent=when+until
}
function eventForm(day,e=null){
 const pad=n=>String(n).padStart(2,'0'),now=new Date()
 if(!e){
  const same=now.getFullYear()===year&&now.getMonth()===month
  const d=day||(same?isoDay():year+'-'+pad(month+1)+'-01'),h=d===isoDay()?Math.min(22,now.getHours()+1):9
  e={title:'',place:'',notes:'',guests:[],allDay:false,start:d+'T'+pad(h)+':00',end:d+'T'+pad(h+1)+':00',key:crypto.randomUUID?.()||Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')}
 }
 openEvent=e
 const list=editable()
 modal(e.href?'Edit event':'New event',`${textField('Title','evTitle',e.title,'','text','maxlength="300"')}
 ${e.repeats?'<p class="tip">Changes apply to all dates of this event. Change its time in your calendar app.</p>':`${checkField('All day','evAll',e.allDay)}
 <div class="split eventTime"><label><span>Starts</span><input id="evDay" type="date" value="${e.start.slice(0,10)}"></label><input id="evTime" type="time" aria-label="Start time" value="${e.start.slice(11)||'09:00'}"></div>
 <div class="split eventTime"><label><span>Ends</span><input id="evLast" type="date" value="${e.end.slice(0,10)}"></label><input id="evUntil" type="time" aria-label="End time" value="${e.end.slice(11)||'10:00'}"></div>`}
 ${textField('Place','evPlace',e.place,'','text','maxlength="300"')}
 ${e.repeats?'':textField('Guests','evGuests',e.guests.map(guestName).join(', '),'Email addresses separated by commas','text','list="guestList"')+'<datalist id="guestList"></datalist><p class="tip" id="guestNote" hidden></p>'}
 <label><span>Notes</span><textarea id="evNotes" rows="4">${esc(e.notes)}</textarea></label>
 ${e.href?'<p class="meta">'+esc(e.calendar)+'</p>':`<label><span>Calendar</span><select id="evCal">${list.map(c=>`<option value="${esc(c.id)}">${esc([c.name,accounts[c.linked]].filter(Boolean).join(' · '))}</option>`).join('')}</select></label>`}
 <div id="feedback" role="status"></div><div class="flex formend">${grow}${button('Cancel','close')}${button('Save','saveEvent',true)}</div>`)
 $('#evTitle').focus()
 if(e.repeats)return
 // Suggest contacts for the last address that is being typed.
 const guests=$('#evGuests'),known=[...new Map(team.filter(([,a])=>a&&splitAddresses(a).length===1).map(([n,a])=>[bareAddress(a),n])).entries()]
 guests.oninput=()=>{
  const text=guests.value,cut=text.lastIndexOf(',')+1,before=text.slice(0,cut)+(cut?' ':''),typed=text.slice(cut).trim().toLowerCase()
  $('#guestList').innerHTML=typed?known.filter(([a,n])=>(n+' '+a).toLowerCase().includes(typed)).slice(0,20).map(([a,n])=>'<option value="'+esc(before+a)+'">'+esc(n)+'</option>').join(''):''
  const any=text.trim()||e.guests.length
  $('#guestNote').hidden=!any
  $('#guestNote').textContent=e.guests.length?'Guests get an email about the change when you save.':'Guests get an invitation by email when you save.'
  $('[data-act=saveEvent]').textContent=!any?'Save':e.guests.length?'Save and tell guests':'Save and invite'
 }
 guests.oninput()
 const times=()=>{for(const id of ['evTime','evUntil'])$('#'+id).hidden=$('#evAll').checked}
 $('#evAll').onchange=times;times()
 // Moving the start keeps the length.
 let from=$('#evDay').value+'T'+$('#evTime').value
 const stamp=v=>Date.parse(v+'Z')
 $('#evDay').onchange=$('#evTime').onchange=()=>{
  const to=$('#evDay').value+'T'+$('#evTime').value,end=stamp($('#evLast').value+'T'+$('#evUntil').value)+stamp(to)-stamp(from)
  if(!Number.isFinite(end))return
  const text=new Date(end).toISOString();$('#evLast').value=text.slice(0,10);$('#evUntil').value=text.slice(11,16);from=to
 }
}
async function saveEvent(el){
 const e=openEvent,whole=e.repeats?e.allDay:$('#evAll').checked
 const at=(d,t)=>$('#'+d).value+(whole?'':'T'+$('#'+t).value)
 const p={title:$('#evTitle').value,place:$('#evPlace').value,notes:$('#evNotes').value,allDay:whole,
  ...(e.repeats?{}:{guests:$('#evGuests').value}),start:e.repeats?e.start:at('evDay','evTime'),end:e.repeats?e.end:at('evLast','evUntil')}
 if(!p.title.trim())throw Error('Enter a title.')
 await changeEvent(el,'eventSave',e.href?{...p,id:e.id,href:e.href,mark:e.mark}:{...p,id:$('#evCal').value,key:e.key},'Event saved')
}
async function deleteEvent(el){
 const e=openEvent
 if(!await ask(e.repeats?'Delete all dates of “'+e.title+'” from '+e.calendar+' and your other devices?':'Delete “'+e.title+'” from '+e.calendar+' and your other devices?'+(e.guests.length?' Guests get a cancellation by email.':''),'Delete')||e!==openEvent)return
 await changeEvent(el,'eventDelete',{id:e.id,href:e.href,mark:e.mark},'Event deleted')
}
async function changeEvent(el,op,p,done){
 el.disabled=true;const out=$('#feedback');out.className='tip';out.textContent='Saving to the calendar…'
 try{
  const saved=await calReq(op,p)
  if(el.isConnected)close()
  if(saved.notice)modal(done,'<p>'+esc(saved.notice)+'</p><p class="tip">The change is saved in your calendar. '+(op==='eventSave'?'To try again, open the event, choose Edit and save it.':'Tell the guests yourself if needed.')+'</p><div class="flex formend">'+grow+button('Done','close',true)+'</div>')
  else toast(done)
  if(mode===1)await loadEvents(false)
  loadToday().catch(()=>{})
 }finally{el.disabled=false}
}
let calendarServers=[]
function serverRow(s,i){
 const approved=s.status==='approved'
 return `<div class="notice" style="overflow-wrap:anywhere;margin:10px 0">
 <strong>${esc(s.name)}</strong> · ${approved?'Approved':s.status==='declined'?'Paused':'Approval needed'}
 <p>Mail · ${esc(s.host)}<br>Calendar · <strong>https://${esc(s.server)}</strong></p>
 ${approved?'':`<p>Allow Folio to send the login and password for ${esc(s.login)} to this server for calendar sync? Verify this hostname and port with your provider before allowing access.</p>`}
 <div class="flex">${approved?button('Revoke access','revoke:'+i):((s.status==='pending'?button('Not now','decline:'+i):'')+grow+button('Allow and sync','approve:'+i,true))}</div></div>`
}
async function serverDecision(op,index,el){
 const {id,server}=calendarServers[index]
 el.disabled=true
 el.textContent=op==='approve'?'Connecting…':'Saving…'
 try{
  const result=await calReq(op,{id,server})
  if(el.isConnected)await calendars(result)
  if(mode===1)await loadEvents(false)
 }finally{el.disabled=false}
}
// Google and Microsoft calendars open to other apps only through a private link, unless an app is registered with them.
const calendarLinks={
 google:{title:'Google Calendar',steps:()=>'<li>Open '+outLink('https://calendar.google.com/calendar/r/settings','Google Calendar settings')+' on a computer.</li><li>On the left, under Settings for my calendars, choose the calendar.</li><li>Scroll to Integrate calendar and copy <strong>Secret address in iCal format</strong>.</li>',
  note:'On a work account this address can be missing if your administrator turned it off.',hint:'https://calendar.google.com/calendar/ical/…/basic.ics'},
 microsoft:{title:'Microsoft calendar',steps:()=>'<li>Open '+outLink('https://outlook.live.com/calendar/0/options/calendar/SharedCalendars','Outlook.com calendar settings')+' or, for work, '+outLink('https://outlook.office.com/calendar/options/calendar/SharedCalendars','Outlook on the web')+'.</li><li>Under Shared calendars → Publish a calendar, choose the calendar and Can view all details, then Publish.</li><li>Copy the <strong>ICS</strong> link, not the HTML one.</li>',
  note:'On a work account this option can be missing if your administrator turned it off.',hint:'https://outlook.live.com/owa/calendar/…/calendar.ics'},
 other:{title:'Calendar link',steps:()=>'<li>In your calendar, look for a private iCal, ICS or webcal link.</li><li>Copy the whole link.</li>',note:'',hint:'https://… or webcal://…'}
}
function calendarLink(k){
 const s=calendarLinks[k]
 settingsPage(s.title,`<ol>${s.steps()}</ol>
 ${textField('Link','linkUrl','',s.hint,'password')}
 ${textField('Name','linkName','','Taken from the calendar if you leave this blank')}
 <p class="tip">You can read events here, not change them. New events appear when the provider updates the link, which can take some hours. Anyone who has this link can read the calendar, so keep it private.${windows?' Folio stores it with Windows account protection.':' Folio forgets it when you quit.'} ${s.note}</p>
 <div id="feedback" role="status"></div><div class="flex formend">${grow}${button('Cancel','calendar')}${button('Add calendar','saveLink',true)}</div>`,'calendar')
 $('#linkUrl').focus()
}
async function saveCalendarLink(el){
 const url=$('#linkUrl').value.trim()
 if(!url)throw Error('Paste the calendar link first.')
 el.disabled=true;$('#feedback').className='tip';$('#feedback').textContent='Reading the calendar…'
 try{
  await calReq('link',{url,name:$('#linkName').value,remember:windows})
  if(el.isConnected){close();action('mode:1')}
 }finally{el.disabled=false}
}
async function calendars(data){
 const origin=shade.firstElementChild
 data=data||await calReq('list')
 calendarServers=data.servers
 rememberedCalendars=data.calendars
 if(origin!==shade.firstElementChild)return
 settingsPage('Calendars',`<p class="tip">Times use this computer’s time zone. Folio refreshes every five minutes and finds the calendars of your mail accounts by itself. You can add and change events in those. Calendars added with a link are read-only.</p>
 ${data.servers.map(serverRow).join('')}
 ${data.warnings.map(x=>'<p class="error">'+esc(x)+'</p>').join('')}
 ${data.calendars.map((c,i)=>`<div class="flex">${icon('CalendarDays')}${esc(c.name)}${grow}${c.linked?button(c.locked?'Unlock account':'Linked · '+accounts[c.linked],'setup:'+c.linked):(c.locked?button('Reconnect',c.link?'calendarLink:other':'prefillCal:'+i):'')+btn('Trash2','Remove from Folio','uncal:'+c.id)}</div>`).join('')}
 ${data.imported?`<div class="flex">Imported calendar${grow}${btn('Trash2','Remove import','uncal:import')}</div>`:''}
 <hr><div class="flex">${button('Google Calendar','calendarLink:google')}${button('Microsoft calendar','calendarLink:microsoft')}${button('Other link','calendarLink:other')}</div>
 <p class="tip">iCloud calendars appear by themselves when you connect iCloud Mail in Accounts.</p>
 <div class="flex">${button('Import .ics','ics')}${grow}${button('Find calendars','findcal')}</div>
 <div id="feedback"></div>
 <details id="manualCal" style="margin-top:16px"><summary style="cursor:pointer">Advanced settings · Connect manually</summary>${textField('Name','calName','','Calendar')}${textField('CalDAV','url','','https://…/calendar/') }${textField('Login','calUser')}${textField('Password','calPass','','Password or app password','password')}
 ${windows?checkField('Remember with Windows account protection','calRemember',false):''}
 <div class="flex formend">${grow}${button('Connect','addcal',true)}</div></details>`)
}
$('#ics').onchange=async e=>{
 const f=e.target.files[0];e.target.value='';if(!f)return
 try{
 if(f.size>2*1048576)throw Error('Calendar exceeds 2 MiB.')
 if(!await ask('Replace the local calendar import with this file?','Replace'))return
 await calReq('import',{data:await as64(f)});close();action('mode:1')
 }catch(e){failure(e)}
}

function handleLive(k,v,el,m){
 const run=p=>p.catch(failure)
 switch(k){
 case 'sidebar':sideAction(v);break
 case 'smartRun':run(smartOpen(smartQuestions()[+v]));if(innerWidth<581)document.body.classList.add('mini');break
 case 'smartOnly':smartState.only=v==='1';smartFilter();render(true);break
 case 'smartPerson':{const p=smartState.data.contacts[+v]?.address;smartState.person=smartState.person===p?null:p;smartFilter();render(true);break}
 case 'smartExpand':run(smartSearch({expand:true}));break
 case 'smartSum':run(smartSum());break
 case 'askNew':askDialog('');break
 case 'smartSave':smartSave();break
 case 'smartRemove':removeQuestion(savedQuestions()[+v]);break
 case 'askMail':askDialog();break
 case 'askOrders':case 'askSamples':$('#askText').value=el.textContent;run(askRun(false));break
 case 'contactFilter':{
  const addr=askState.data.contacts[+v]?.address
  askState.person=askState.person===addr?null:addr
  askPage('contactFilter')
  break
 }
 case 'askOpen':run(askOpen(+v));break
 case 'askLikely':case 'askNear':case 'askAll':case 'askPrev':case 'askNext':askPage(k);break
 case 'askExpand':run(askRun(true));break
 case 'askSum':run(askSum());break
 case 'folders':folderDialog(+v);break
 case 'folderOp':run(folderOp(v,el));break
 case 'moreViews':options.sidebar={...sidePrefs(),more:sidePrefs().more!==true};persist();navigation();break
 case 'fold':{
  const key=treeNodes[+v].key,set=new Set(options.openFolders||[])
  if(set.has(key))set.delete(key);else set.add(key)
  options.openFolders=[...set];persist();navigation();break
 }
 case 'companySig':
  run((async()=>{
   if($('#signature').value.trim()&&!await ask('Replace the signature in this editor with the example template?','Replace'))return
   $('#signature').value=companyTemplate;previewSignature()
  })())
  break
 case 'previewSig':previewSignature();break
 case 'logos':preferences.logos=!preferences.logos;logos.clear();persist();render();settings();break
 case 'autoImages':{
  preferences.autoImages=!preferences.autoImages
  loadedImages.clear();persist()
  el.setAttribute('aria-checked',String(preferences.autoImages))
  el.lastElementChild.outerHTML=icon(preferences.autoImages?'Check':'Minus')
  if(!mode)reader()
  break
 }
 case 'images':loadedImages.add(+v);reader();break
 case 'setup':setup(+v,$('#manualCal')?'calendar':'manage');break
 case 'changes':case 'cancelChange':case 'keepLocal':run(reviewChanges(v,k==='keepLocal'));break
 case 'outbox':run(outbox());break
 case 'backups':case 'backupNow':run(backups(k==='backupNow').catch(e=>{if($('#backupNow'))$('#backupNow').disabled=false;throw e}));break
 case 'backupSave':run(backups(false,{folder:$('#backupFolder').value,keep:+$('#backupKeep').value,full:$('#backupFull').checked}));break
 case 'manage':manage();break
 case 'mailService':mailService(v);break
 case 'calendarLink':calendarLink(v);break
 case 'saveLink':run(saveCalendarLink(el));break
 case 'connect':run(connect(+v,el));break
 case 'forget':run(ask('Remove this profile and delete its local mail, drafts and cached attachments? Server mail stays unchanged.','Remove').then(async ok=>{if(!ok)return;await api('forget',{id:+v});acct=0;close();await reload();change('Inbox')}));break
 case 'import':$('#eml').click();break
 case 'sync':run(syncAll());break
 case 'syncInfo':showSync();break
 case 'portable':transferSettings();break
 case 'exportSettings':run(exportSettings());break
 case 'loadSettings':$('#transferFile').click();break
 case 'applySettings':run(applySettings(el));break
 case 'prefillCal':prefillCalendar(+v);break
 case 'file':run(download(v));break
 case 'body':el.disabled=true;run(api('fetch',{id:+v}).then(()=>reload()).finally(()=>el.disabled=false));break
 case 'plain':plainOnly=!plainOnly;reader();break
 case 'colours':if(!lightMail.delete(m.id))lightMail.add(m.id);reader();break
 case 'design':designChoice.set(m.id,!showsDesign(m));reader();break
 case 'source':run(viewSource(+v));break
 case 'sourceTab':run(viewSource(sourceView.id,v));break
 case 'sourceCopy':run(navigator.clipboard.writeText(sourceView.text).then(()=>toast('Source copied')));break
 case 'sourceSave':saveSource();break
 case 'details':m=byID(v)||m;modal('Message details',`<p>From &nbsp; ${esc(m.address)}</p><p>To &nbsp; ${esc(m.recipients)}</p>${m.cc?'<p>Cc &nbsp; '+esc(m.cc)+'</p>':''}<p>Mailbox &nbsp; ${esc(accounts[m.acct])}</p><p>${esc(new Date(m.stamp*1000).toLocaleString())}</p>`);break
 case 'desktop':{
  const [key,on]=v.split(':')
  run(desktopSettings(key?{[key]:on==='1'}:{}));break
 }
 case 'reviewOne':reviewStart(m);break
 case 'reviewStart':reviewStart();break
 case 'reviewStop':if(reviewSession){reviewSession.stop=true;el.disabled=true;el.textContent='Stopping…'}break
 case 'reviewRun':run(reviewRun(v));break
 case 'reviewApply':case 'reviewSkip':decideReview(+v,k==='reviewApply',el);break
 case 'promise':run(setTracking(m,true,undefined,true));break
 case 'manualTrack':case 'needs':case 'trackReply':{
  const x=v?byID(v):m
  run(setTracking(x,!x.tracked||x.dismissed));break
 }
 case 'flag':case 'unread':case 'pin':case 'muted':{
  const x=v?byID(v):m
  patch(x,{[k]:!x[k]});render();break
 }
 case 'undismiss':{
  const copies=mail.filter(r=>r===m||(m.mid&&m.acct===r.acct&&m.mid.toLowerCase()===r.mid?.toLowerCase()))
  for(const r of copies)r.dismissed=false
  saveDismissal(copies.map(r=>r.id),false);render();break
 }
 case 'setlabel':patch(m,{label:v});render();break
 case 'restore':move('Inbox');break
 case 'trash':move(m.folder==='Trash'?'Inbox':'Trash');break
 case 'archive':move(m.folder==='Archive'?'Inbox':'Archive');break
 case 'snooze':if(m.wake)move('Inbox');else pop(el,[['In one hour','wake:hour','Clock3'],['Tomorrow · 09:00','wake:tomorrow','CalendarDays'],['Next Monday · 09:00','wake:week','CalendarClock']],'Snooze locally');break
 case 'wake':{let d=new Date();if(v==='hour')d.setTime(d.getTime()+3600000);else{d.setDate(d.getDate()+(v==='week'?8-(d.getDay()||7):1));d.setHours(9,0,0,0)}move('Snoozed',d.getTime());break}
 case 'person':acct=0;change(PERSON+team[v][1].toLowerCase());break
 case 'write':close();compose('compose',+v);break
 case 'open':{const x=byID(v);close();acct=0;change(x.folder);if(!visible.some(t=>t.id===x.id)){query.value=x.title;change(x.folder,true)}read(x.id);break}
 case 'compose':case 'edit':case 'reply':case 'replyall':case 'forward':case 'attach':compose(k);break
 case 'signature':$('#body').insertAdjacentHTML('beforeend','<br>'+signatureMarkup(box(+$('#from').value).signature||''));markDirty();break
 case 'save':case 'send':case 'discard':run(saveDraft(k));break
 case 'close':if(activeDraft)run(saveDraft(k));else close();break
 case 'remove':activeDraft.files.splice(+v,1);chips();markDirty();break
 case 'ai':aiSettings();break
 case 'meaningPull':run(refreshMeaning({pull:true}));break
 case 'aioff':options.model='';options.meaning=false;persist();settings();toast('Local AI off');break
 case 'aimodel':options.aiMemory=$('#aiMemory').value;options.model=$('#model').value.trim();options.autoReview=$('#autoReview').checked;options.meaning=$('#meaning').checked;persist();settings();run(pending.then(()=>Promise.all([refreshAssist(),refreshMeaning({retry:true})])));break
 case 'autoReviewOn':options.autoReview=true;persist();render();toast('AI will check new mail and suggest follow-ups');run(pending.then(()=>refreshAssist({retry:true})));break
 case 'assistRetry':assist={...assist,state:'waiting',error:''};render();run(refreshAssist({retry:true}));break
 case 'suggestions':suggestions();break
 case 'suggestOpen':action('open:'+v);break
 case 'due':if(!v)dueMenu(m,el);else if(v==='pick')dueDialog(m);else run(setTracking(m,true,v==='none'?'':v));break
 case 'dueSave':{const value=$('#dueDate').value;if(!value)toast('Choose a date.');else{close();run(setTracking(byID(+v),true,value))}break}
 case 'summary':case 'suggest':case 'polish':if(k!=='polish'&&m.partial)toast('Download this message first.');else run(assistantTask(k,m,el));break
 case 'replyDraft':run(replyDraft(el));break
 case 'calendar':run(calendars());break
 case 'approve':case 'decline':case 'revoke':run(serverDecision(k,+v,el));break
 case 'findcal':el.disabled=true;el.textContent='Searching…';run(calReq('refresh').then(data=>{if(el.isConnected)calendars(data);if(mode===1)return loadEvents(false)}).finally(()=>el.disabled=false));break
 case 'ics':$('#ics').click();break
 case 'calrefresh':run(loadEvents(true));break
 case 'addcal':el.disabled=true;run(calReq('add',{name:$('#calName').value,url:$('#url').value,user:$('#calUser').value,password:$('#calPass').value,remember:!!$('#calRemember')?.checked}).then(()=>{close();action('mode:1')}).finally(()=>el.disabled=false));break
 case 'uncal':run(ask('Remove this calendar from Folio only?','Remove').then(async ok=>{if(!ok)return;await calReq(v==='import'?'clear':'delete',{id:v});close();action('mode:1')}));break
 case 'event':run(showEvent(v));break
 case 'quit':run(quitFolio());break
 case 'update':run(updatePage());break
 case 'installUpdate':run(installUpdate(el));break
 case 'newEvent':eventForm(v);break
 case 'editEvent':eventForm('',openEvent);break
 case 'saveEvent':run(saveEvent(el));break
 case 'deleteEvent':run(deleteEvent(el));break
 default:return false
 }
 return true
}
function autoCalendar(){
 if(mode===1)return loadEvents('auto').catch(failure)
 loadToday('auto').catch(failure)
}
async function start(){
 const more=await applyState(true,true)
 restoreLayout()
 if(more){
  await delay(60)
  await reload()
  statusText='Local';navigation()
 }
 autoCalendar()
 if(desktopMode)updateResult().catch(()=>{})
 if(dueSummary()){
  toast('Follow-ups · '+dueSummary())
  const open=document.createElement('button')
  open.textContent='Open Today';open.onclick=()=>{$('#toast').style.display='none';change(TODAY)}
  $('#toast').append(open)
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').style.display='none',8000)
 }
 refreshAssist().catch(()=>{})
 setInterval(()=>{if(!document.hidden)refreshAssist().catch(()=>{})},20000)
 api('backups').then(b=>{if(b.error)toast('Backup needs attention · see Settings → Backups')}).catch(failure)
 api('history').then(rows=>{if(rows.some(r=>r.status==='Check delivery'))toast('Review uncertain delivery in Settings → Outbox')}).catch(failure)
 setInterval(autoCalendar,300000)
 if(boxes.some(b=>b.unlocked&&b.id>1)&&!(desktopMode&&document.hidden))syncAll(0,true).catch(failure)
 else if(boxes.length>1){statusText='Locked';navigation()}
 setInterval(()=>api('ping').catch(()=>{statusText='Offline';navigation()}),30000)
 // Allow one timer follow-up per job, even on very slow mailboxes.
 let timerJob=''
 setInterval(()=>{
  if(desktopMode&&document.hidden)return
  if(syncing&&timerJob===syncState.job)return
  timerJob=syncing?syncState.job:''
  syncAll(0,true).catch(failure)
 },120000)
 setInterval(()=>{if(desktopMode&&document.hidden)return;if(boxes.some(b=>b.twoWay&&b.unlocked))api('pulse').then(v=>{if(v)queueSync(300)}).catch(()=>{})},5000)
 setInterval(()=>{if(!activeDraft&&mail.some(m=>m.wakeAt&&m.wakeAt<=Date.now()))reload().catch(failure)},15000)
}
start().catch(e=>{main.innerHTML='<div class="empty">'+esc(e.message)+'</div>'})

})();
