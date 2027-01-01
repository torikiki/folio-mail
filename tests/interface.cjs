// Optional integration test. Requires Node 22+, jsdom 26 and Python.
const {JSDOM}=require('jsdom'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),cp=require('child_process')
const app=path.resolve(__dirname,'../app')
const child=cp.spawn(process.env.PYTHON||'python',['-B','-u','-c',[
'import folio,sys,tempfile','from pathlib import Path','tmp=tempfile.TemporaryDirectory()','s=folio.create(Path(tmp.name))',
'sys.stdout.write(s.addr+" "+s.key+chr(10))','s.serve_forever()'].join('\n')],{cwd:app,stdio:['ignore','pipe','inherit']})
const wait=ms=>new Promise(r=>setTimeout(r,ms))
let count=0
async function test(line){
 const [addr,key]=line.trim().split(' '),url='http://'+addr
 const dom=new JSDOM(fs.readFileSync(path.join(app,'index.html'),'utf8'),{url:url+'/#'+key,runScripts:'outside-only'})
 const w=dom.window,errors=[]
 w.HTMLElement.prototype.scrollIntoView=()=>{}
 w.confirm=()=>{throw Error('Browser dialog used')}
 w.addEventListener('error',e=>errors.push(String(e.error)))
 w.fetch=async (u,o)=>{assert.equal(u,'/api');count++;return fetch(url+u,{...o,headers:{...o.headers,Origin:url}})}
 const post=async data=>(await (await w.fetch('/api',{method:'POST',headers:{'X-Folio':key,'Content-Type':'application/json'},body:JSON.stringify(data)})).json()).result
 const $=sel=>w.document.querySelector(sel),waitFor=async(f)=>{for(let n=0;n<150;n++){if(f())return;await wait(20)}throw Error('Missing '+f+': '+w.document.body.textContent.slice(0,800))}
 const click=a=>{const el=$('[data-act="'+a+'"]');assert(el,a);el.click()}
 const ui=fs.readFileSync(path.join(app,'ui.js'),'utf8').replace('async function start(){','window.drain=()=>pending;window.tmpl=companyTemplate;window.markup=formatted;window.sig=signatureMarkup;window.composeData=composeData;window.showJob=drawProgress;async function start(){')
 try{
 w.eval(ui)
 await waitFor(()=>$('.welcome'))
 click('settings')
 const remote='<img src="https://other.invalid/private.png" onload="bad()">'
 // Automatic loading is opt-in.
 assert(w.markup(remote,{id:4}).includes('Load external images'))
 assert(!w.markup(remote,{id:4}).includes('src='))
 const safe=w.markup(remote,null,true)
 assert(safe.includes('src="https://other.invalid/private.png"'))
 assert(safe.includes('referrerpolicy="no-referrer"')&&!safe.includes('onload='))
 assert(!w.markup('<img src="http://other.invalid/unsafe.png">',{id:4}).includes('src='))
 // Each text size is larger than the last, applies at once and is saved.
 const px=key=>parseInt(w.document.documentElement.style.getPropertyValue(key))
 assert.deepEqual([px('--size'),px('--body')],[12,13])
 let previous=[0,0]
 for(const size of ['Extra small','Small','Standard','Large']){
  click('size:'+size);await w.drain()
  assert(px('--size')>previous[0]&&px('--body')>previous[1],size)
  previous=[px('--size'),px('--body')]
  assert.equal($('[data-act="size:'+size+'"]').getAttribute('aria-pressed'),'true')
  assert.equal((await post({opName:'state'})).settings.appearance.size,size)
 }
 click('autoImages');await w.drain()
 assert.equal((await post({opName:'state'})).settings.appearance.autoImages,true)
 // Even when enabled, a message that was never opened stays blocked.
 assert(!w.markup(remote,{id:4}).includes('src='))
 click('autoImages');await w.drain()
 assert.equal((await post({opName:'state'})).settings.appearance.autoImages,false)
 click('manage')
 $('.modal [data-act="setup"]').click()
 $('#name').value='Private label'
 $('#fromName').value='Studio Nord'
 $('#address').value='mail@example.test'
 $('#address').dispatchEvent(new w.Event('input'))
 assert.equal($('#fromPreview').textContent,'Studio Nord <mail@example.test>')
 click('settingsBack:manage');assert.equal($('.modal h2').textContent,'Accounts')
 click('settingsBack:settings');assert.equal($('.modal h2').textContent,'Settings')
 click('ai');click('settingsBack:settings');assert.equal($('.modal h2').textContent,'Settings')
 click('ai')
 $('#model').value='qwen3.5:9b'
 $('#aiMemory').value='eco';click('aimodel');await w.drain()
 assert.equal((await post({opName:'state'})).settings.aiMemory,'eco')
 assert.equal($('.modal h2').textContent,'Settings')
 click('ai');click('aioff');await w.drain()
 assert.equal($('.modal h2').textContent,'Settings')
 click('close')
 assert.equal((await post({opName:'state'})).settings.model,'')
 // Persisted sidebar controls use the real menu and the same SQLite profile.
 function context(key,command){
  const row=Array.from(w.document.querySelectorAll('nav [data-side]')).find(el=>el.dataset.side===key)
  assert(row,key)
  const ev=new w.MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:132,clientY:130})
  row.dispatchEvent(ev)
  assert(ev.defaultPrevented)
  const b=$('#menu [data-act="sidebar:'+command+'"]')
  assert(b,command)
  b.click()
 }
 $('[data-act="moreViews"]').click()
 context('starter:Unread invoices','pin')
 assert.equal($('nav [data-group=pins]').dataset.side,'starter:Unread invoices')
 context('view:Flagged','pin')
 context('view:Flagged','down')
 assert.equal($('nav [data-group=pins]').dataset.side,'starter:Unread invoices')
 context('ai','up')
 assert.equal($('nav [data-group=sections]').dataset.side,'ai')
 context('view:Drafts','up')
 assert.equal($('nav [data-group=mail]').dataset.side,'view:Drafts')
 const answer=async yes=>{assert($('#sure [role=alertdialog]'));$('#sure '+(yes?'.primary':'.secondary')).click();await wait(0)}
 context('starter:Order requests','delete')
 assert($('[data-side="starter:Order requests"]'),'nothing happens before the answer')
 await answer(true)
 assert(!$('[data-side="starter:Order requests"]'))
 context('ai','restore')
 assert($('[data-side="starter:Order requests"]'))
 click('askNew')
 $('#askText').value='Ada at example'
 $('#askText').dispatchEvent(new w.Event('input'))
 click('smartSave')
 $('#viewForm input').value='My contacts'
 $('#viewForm').dispatchEvent(new w.Event('submit',{cancelable:true}))
 // A saved view opens in the list, not in a dialog.
 assert(!$('.modal'))
 assert.equal($('aside h2').textContent,'My contacts')
 await waitFor(()=>/0 contacts/.test($('.smartTools').textContent))
 context('saved:My contacts','pin')
 context('saved:My contacts','delete')
 // Keys answer the question and never reach the mailbox.
 w.document.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));await wait(0)
 assert(!$('#sure section'))
 assert($('[data-side="saved:My contacts"]'))
 context('saved:My contacts','delete');await answer(true)
 assert.equal($('aside h2').textContent,'Inbox')
 assert(!$('[data-side="saved:My contacts"]'))
 await w.drain()
 const saved=await post({opName:'state'})
 assert.deepEqual(saved.settings.smartQuestions,[])
 assert.deepEqual(saved.settings.sidebar.pins,['starter:Unread invoices','view:Flagged'])
 const job={job:'test',phase:'downloading',running:true,total:100,done:28,added:28,account:'A',folder:'Inbox',checked:100,checks:100,scanned:1,folders:1,alerts:[],bytes:4980000,elapsed:12,eta:36,headers:0,skipped:0}
 w.showJob(job)
 assert.equal($('#syncMeter').hidden,false)
 assert($('#syncMeter').textContent.includes('28%'))
 assert($('#syncMeter').textContent.includes('36s left'))
 click('syncInfo');assert($('#syncDetails').textContent.includes('72'))
 w.showJob({...job,eta:null,quiet:15})
 assert($('#syncMeter').textContent.includes('Waiting for server'))
 w.showJob({...job,phase:'complete',done:100,added:100,running:false,finished:Date.now()})
 assert.equal($('#syncMeter').hidden,true)
 assert($('#syncDetails').textContent.includes('Sync complete'));click('close')
 // A chosen backup folder is saved with the number of copies, and errors keep the old choice.
 const target=fs.mkdtempSync(path.join(require('os').tmpdir(),'folio-backup-'))
 click('settings');click('backups');await waitFor(()=>$('#backupFolder'))
 assert.equal($('#backupKeep').value,'2')
 $('#backupFolder').value='not/a/full/path';click('backupSave');await wait(80)
 assert.equal((await post({opName:'backups'})).folder,'')
 $('#backupFolder').value=target;$('#backupKeep').value='7';$('#backupFull').checked=true;click('backupSave')
 await waitFor(()=>$('#backupFolder')?.getAttribute('value')===target)
 assert.equal($('#backupKeep').value,'7')
 assert($('#backupFull').checked);$('#backupFull').checked=false
 $('#backupFolder').value='';click('backupSave');await waitFor(()=>$('#backupFolder')?.getAttribute('value')==='')
 for(let n=0;n<100&&(await post({opName:'backups'})).busy;n++)await wait(20)
 fs.rmSync(target,{recursive:true})
 click('close')
 click('settings');click('portable')
 const transfer=await post({opName:'exportSettings'})
 assert.equal(transfer.format,'Folio settings')
 assert.equal(transfer.settings.appearance.autoImages,false)
 assert.equal(transfer.settings.appearance.size,'Large')
 transfer.settings.appearance.density='Dense'
 const picker=$('#transferFile')
 Object.defineProperty(picker,'files',{value:[{size:512,text:async()=>JSON.stringify(transfer)}]})
 picker.dispatchEvent(new w.Event('change'))
 await waitFor(()=>$('[data-act=applySettings]'))
 click('applySettings')
 await waitFor(()=>$('.modal h2')?.textContent==='Settings imported')
 assert(w.document.body.classList.contains('tight'))
 click('close')
 click('setup')
 assert.equal($('#name').value,'')
 assert.equal($('#host').value,'')
 assert.equal($('#smtp').value,'')
 click('mailService:domino');assert.equal($('#host').value,'mail.domino.it');assert.equal($('#port').value,'143');assert.equal($('#smtpPort').value,'465');assert.equal($('#password').value,'')
 assert.equal($('#limit option[value="0"]').textContent,'Sync all mail · no date limit')
 $('#allFolders').click();assert($('#allFolders').checked);assert($('#autoCal').checked)
 click('companySig')
 assert.equal($('#signaturePreview strong').textContent,'Your name')
 assert.equal($('#placeholderNote').hidden,false)
 assert.equal($('#signaturePreview img'),null)
 // Exercise embedded images without shipping a real signature.
 const pixel='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
 const sample=w.tmpl+'<a href="tel:+12025550123"><img src="'+pixel+'" width="12" alt="Example"></a>'
 $('#signature').value=sample
 click('previewSig')
 assert.equal($('#signaturePreview a[href^="tel:"] img').src,pixel)
 assert.equal($('#signaturePreview img').width,12)
 assert(w.markup('<img src="https://other.invalid/private.png" onload="bad()">',{id:4}).includes('Load external images'))
 assert(!w.markup('<img src="https://other.invalid/private.png">',{id:4}).includes('src='))
 click('mailService:other');assert.equal($('#host').value,'');click('close')
 click('compose')
 $('#body').innerHTML=w.sig(sample.replaceAll('><','>\n   <'))
 assert.equal(w.getComputedStyle($('#body table')).whiteSpace,'normal')
 assert(!/>\s*\n\s*</.test($('#body').innerHTML))
 const outbound=await w.composeData()
 assert.equal((outbound.html.match(/<img /g)||[]).length,1)
 assert.equal((outbound.html.match(/src="data:image/g)||[]).length,1)
 assert(outbound.html.includes('border-top:2px solid #718096'))
 assert(!outbound.html.includes('background-color'))
 assert(!w.sig('<html><head><title>TestTitle</title></head><body>'+w.tmpl+'</body></html>').includes('TestTitle'))
 $('#title').value='Autumn';$('#body').textContent='Test';click('save')
 await waitFor(()=>$('.entry')&&$('h1')?.textContent==='Autumn')
 assert.equal((await post({opName:'state'})).messages[0].folder,'Drafts')
 click('edit');click('discard');await waitFor(()=>$('#sure section'));await answer(true);await waitFor(()=>!$('.modal')&&!$('.entry'))
 const raw='From: User <person@example.test>\r\nMessage-ID: <test@example.test>\r\nTo: me@demo.test\r\nSubject: <b>News</b>\r\n\r\nReview? <script>bad</script>'
 await post({opName:'import',data:Buffer.from(raw).toString('base64')})
 await post({opName:'import',data:Buffer.from(raw.replace('User','Person').replace('test@example.test','b@example.test').replace('Subject: ','Subject: Re: ')).toString('base64')})
 click('settings');click('size:Standard');click('close')
 assert.equal((await post({opName:'state'})).messages.length,2)
 await w.drain()
 const next=new JSDOM(fs.readFileSync(path.join(app,'index.html'),'utf8'),{url:url+'/#'+key,runScripts:'outside-only'})
 const t=next.window;t.fetch=w.fetch;t.HTMLElement.prototype.scrollIntoView=()=>{}
 t.addEventListener('error',e=>errors.push(String(e.error)));t.eval(ui)
 const sel=q=>t.document.querySelector(q),act=a=>{let el=sel('[data-act="'+a+'"]');assert(el,a);el.click()}
 try{
 await waitFor(()=>sel('h1')?.textContent==='Re: <b>News</b>')
 assert(!sel('main script'));assert(!sel('h1 b'))
 assert.equal(sel('.threadnum').textContent,'2')
 assert(sel('.thread').firstElementChild.matches('article.message'))
 act(sel('.entry').dataset.act)
 assert.equal(t.document.querySelectorAll('.childMail').length,2)
 act(t.document.querySelectorAll('.childMail')[1].dataset.act)
 assert.equal(t.document.querySelectorAll('article').length,1)
 act('mode:2');act(sel('.contact').dataset.act);assert.equal(t.document.querySelectorAll('.entry').length,2)
 act('view:Inbox')
 const menuEvent=new t.MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:240,clientY:120})
 sel('.entry').dispatchEvent(menuEvent);assert(menuEvent.defaultPrevented)
 assert.equal(sel('#menu').style.display,'block')
 sel('#menu [data-act="flag"]').click()
 act('view:Flagged');assert(sel('.entry'))
 act('reply');assert.equal(sel('#to').value,'person@example.test');act('close')
 act('view:Inbox');act('snooze');act('wake:hour');act('view:Snoozed');assert(sel('.notice'))
 act('mode:1');await waitFor(()=>sel('#calGrid'));act('calendar');await waitFor(()=>sel('#calName'));act('close');act('mode:2');assert(sel('.contact'));act('mode:0')
 await t.drain()
 const snap=await post({opName:'state'})
 assert(snap.messages.some(m=>m.folder==='Snoozed'))
 const testMail='Subject: Test PDF\r\nFrom: a@example.test\r\nContent-Type: multipart/mixed; boundary=example\r\n\r\n--example\r\nContent-Type: text/plain\r\n\r\nRead the document\r\n--example\r\nContent-Type: application/pdf\r\nContent-Disposition: attachment; filename=test.pdf\r\n\r\nPDF\r\n--example--'
 await post({opName:'import',data:Buffer.from(testMail).toString('base64')})
 const u=new JSDOM(fs.readFileSync(path.join(app,'index.html'),'utf8'),{url:url+'/#'+key,runScripts:'outside-only'})
 try{
 u.window.fetch=w.fetch;u.window.eval(ui)
 await waitFor(()=>u.window.document.querySelector('article .files + .copy'))
 await u.window.drain();await wait(100)
 }finally{u.window.close()}
 assert.equal(sel('nav [data-group=sections]').dataset.side,'ai')
 assert.equal(sel('nav [data-group=pins]').dataset.side,'starter:Unread invoices')
 assert.equal(sel('nav [data-group=mail]').dataset.side,'view:Drafts')
 assert(!sel('[data-side="saved:My contacts"]'))
 // Folio selects the newest message by itself. Its images wait for the reader.
 const picture='From: Shop <shop@example.test>\r\nMessage-ID: <NAME@example.test>\r\nSubject: NAME\r\nContent-Type: text/html\r\n\r\n<p>Hi</p><img src="https://other.invalid/NAME.png">'
 for(const name of ['Offer','Coupon'])await post({opName:'import',data:Buffer.from(picture.replaceAll('NAME',name)).toString('base64')})
 const view=async run=>{
  const v=new JSDOM(fs.readFileSync(path.join(app,'index.html'),'utf8'),{url:url+'/#'+key,runScripts:'outside-only'})
  v.window.fetch=w.fetch;v.window.HTMLElement.prototype.scrollIntoView=()=>{}
  const q=s=>v.window.document.querySelector(s),press=a=>{const el=q('[data-act="'+a+'"]');assert(el,a);el.click()}
  try{
   v.window.eval(ui)
   await waitFor(()=>q('main .showImages'))
   await run(q,press);await v.window.drain()
  }finally{v.window.close()}
 }
 const selected=q=>q('.entry.chosen').dataset.act
 await view(async(q,press)=>{
  assert(!q('main .rich img'))
  press(selected(q));assert(!q('main .rich img'))
  press('settings');press('autoImages');press('close')
 })
 await view(async(q,press)=>{
  assert.equal(q('h1').textContent,'Coupon');assert(!q('main .rich img'))
  press(selected(q))
  assert.equal(q('main .rich img').src,'https://other.invalid/Coupon.png');assert(!q('main .showImages'))
  // Archiving selects the next message without opening it.
  press('archive');await waitFor(()=>q('h1').textContent==='Offer')
  await waitFor(()=>q('main .showImages'));assert(!q('main .rich img'))
  press('archive')
 })
 await post({opName:'settings',...(await post({opName:'state'})).settings,appearance:{autoImages:false}})
 for(const addr of ['one','two']){
  const msg='From: Ada Vale <'+addr+'@example.nl>\r\nTo: me@demo.test\r\nSubject: Contact '+addr+'\r\n\r\nNote'
  await post({opName:'import',data:Buffer.from(msg).toString('base64')})
 }
 act('askNew')
 sel('#askText').value='Search for an Ada with an example email address'
 sel('#askForm').dispatchEvent(new t.Event('submit',{cancelable:true}))
 await waitFor(()=>sel('.askPeople'))
 assert.equal(t.document.querySelectorAll('.askPeople button').length,2)
 act('contactFilter:0')
 assert.equal(t.document.querySelectorAll('.askHit').length,1)
 act('contactFilter:all')
 assert.equal(t.document.querySelectorAll('.askHit').length,2)
 // Save the question. It opens as a view with its emails in the main list.
 act('smartSave')
 sel('#viewForm').dispatchEvent(new t.Event('submit',{cancelable:true}))
 assert(!sel('.modal'))
 await waitFor(()=>t.document.querySelectorAll('aside .entry').length===2)
 assert(sel('nav .navrow.on[data-act^="smartRun:"]'))
 assert(/^Contact/.test(sel('main h1').textContent))
 act('smartPerson:0');assert.equal(t.document.querySelectorAll('aside .entry').length,1)
 act('smartPerson:0');assert.equal(t.document.querySelectorAll('aside .entry').length,2)
 sel('aside .entry').click();assert.equal(t.document.querySelectorAll('aside .entry').length,2)
 // A row check must not open the message or enqueue any IMAP actions.
 act('view:Needs attention')
 assert(!sel('aside .dismissRow'))
 act('view:Inbox')
 act('more')
 sel('#menu [data-act="needs"]').click()
 await t.drain()
 act('view:Needs attention')
 const dismiss=sel('aside .dismissRow')
 assert(dismiss)
 const dismissedId=Number(dismiss.dataset.act.split(':')[1])
 const message=async()=>(await post({opName:'state'})).messages.find(m=>m.id===dismissedId)
 const before=await message()
 dismiss.click();await t.drain()
 assert.deepEqual(await message(),{...before,dismissed:true})
 assert(!sel('[data-act="dismiss:'+dismissedId+'"]'))
 sel('#toast button').click();await t.drain()
 assert.deepEqual(await message(),{...before,dismissed:false})
 assert(sel('[data-act="dismiss:'+dismissedId+'"]'))
 assert.deepEqual(errors,[])
 }finally{t.close()}
 }finally{w.close()}
 console.log('PASS · DOM and SQLite integration · '+count+' local API requests')
}
child.stdout.once('data',d=>test(d.toString()).catch(e=>{console.error(e);process.exitCode=1}).finally(()=>child.kill()))
