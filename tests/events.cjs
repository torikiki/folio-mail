// Events and updates in the real interface with a simulated backend.
const {JSDOM}=require('jsdom'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path')
const app=path.resolve(__dirname,'../app'),wait=(ms=30)=>new Promise(r=>setTimeout(r,ms))
const dom=new JSDOM(fs.readFileSync(path.join(app,'index.html'),'utf8'),{url:'http://localhost/#key',runScripts:'outside-only',pretendToBeVisual:true})
const w=dom.window,$=q=>w.document.querySelector(q),requests=[]
w.HTMLElement.prototype.scrollIntoView=()=>{}
const now=new Date(),pad=n=>String(n).padStart(2,'0'),day=d=>now.getFullYear()+'-'+pad(now.getMonth()+1)+'-'+pad(d)
const event=(n,more={})=>({date:day(n),time:'09:30',title:'Event '+n,place:'',calendar:'Work',sourceId:'c1',linked:2,href:'/w/'+n+'.ics',...more})
const calendar={events:[event(3),event(4),event(5,{sourceId:'c2',calendar:'Google',href:undefined,linked:undefined})],servers:[],warnings:[],
 calendars:[{id:'c1',name:'Work',linked:2,writable:true,locked:false},{id:'c2',name:'Google',link:true,writable:false,locked:false}]}
const full={href:'/w/3.ics',mark:'"1"',title:'Event 3',place:'Room',notes:'Line <b>1</b>\nLine 2',allDay:false,start:day(3)+'T09:30',end:day(3)+'T10:00',repeats:false}
full.guests=[];full.mine=true;full.sends=''
const job={job:'j1',running:true,phase:'downloading',account:'Sam',folder:'Inbox',accounts:1,folders:1,folderNumber:1,scanned:1,checked:0,checks:9,total:9,done:1,added:1,written:0,skipped:0,headers:0,bytes:9,alerts:[],finished:0,elapsed:1,quiet:0,eta:null}
let read=full,notice='',failing='',latest={current:'0.0.1',version:'0.0.2',newer:true,notes:'Better <i>things</i>',size:15e6,can:true,page:'https://github.com/x'}
w.fetch=async(_,o)=>{
 const r=JSON.parse(o.body);requests.push(r)
 const state={desktop:true,instance:'x',cursor:1,full:true,deleted:[],messages:[],settings:{},pending:0,accounts:[{id:1,name:'Local',address:'',kind:'local'},{id:2,name:'Sam',address:'sam@example.test',kind:'imap',unlocked:true,selected:['INBOX'],boxes:[]}]}
 if(['sync','progress'].includes(r.opName))return {ok:true,json:async()=>({result:{...job}})}
 if(failing&&(r.op?.startsWith('event')||r.install||r.opName==='quit'))return {ok:true,json:async()=>({error:failing})}
 const result=r.opName==='state'?state:r.opName==='calendar'?(r.op==='eventRead'?read:r.year===now.getFullYear()&&r.month===now.getMonth()+1?{...calendar,notice:r.op==='eventSave'?notice:''}:{...calendar,events:[]}):r.opName==='update'?(r.result?null:r.install?{version:r.install}:latest):[]
 return {ok:true,json:async()=>({result:JSON.parse(JSON.stringify(result))})}
}
const ui=fs.readFileSync(path.join(app,'ui.js'),'utf8')
w.eval(ui.slice(0,ui.lastIndexOf('start().catch('))+'\nwindow.t={reload,change,action,syncAll}})()')
const click=async q=>{const el=typeof q==='string'?$(q):q;assert(el,'Missing '+q);el.click();await wait()}
const sent=op=>requests.filter(r=>r.op===op),events=()=>[...w.document.querySelectorAll('.event')]
const set=(id,v)=>{$('#'+id).value=v;$('#'+id).dispatchEvent(new w.Event('change'))}
const sure=async yes=>{await wait();$('#sure .'+(yes?'primary':'secondary')).click();await wait()}
;(async()=>{
 await w.t.reload(true);w.t.action('mode:1');await wait(60)
 assert.equal(events().length,3);assert.equal($('#newEvent').style.display,'')
 // A day opens a new event on that day. The end follows the start.
 await click('[data-day="'+day(12)+'"]');assert.equal($('#evDay').value,day(12));assert.equal($('#evCal').options.length,1,'only writable calendars')
 set('evTime','14:00');set('evUntil','15:30');set('evTime','16:15');assert.equal($('#evUntil').value,'17:45')
 set('evTime','23:30');assert.equal($('#evLast').value,day(13));assert.equal($('#evUntil').value,'01:00')
 await click('[data-act=saveEvent]');assert.match($('#feedback').textContent,/Enter a title/);assert.equal(sent('eventSave').length,0)
 $('#evTitle').value='Dentist';failing='Connection timed out';await click('[data-act=saveEvent]')
 assert.match($('#feedback').textContent,/timed out/);assert.equal($('#evTitle').value,'Dentist','a failed save keeps the form')
 failing='';await click('[data-act=saveEvent]');const [a,b]=sent('eventSave')
 assert.equal(a.key,b.key,'a retry is the same event');assert.match(b.key,/^[0-9a-f-]{32,36}$/)
 assert.deepEqual([b.id,b.title,b.start,b.end,b.allDay],['c1','Dentist',day(12)+'T23:30',day(13)+'T01:00',false]);assert.equal($('.modal'),null)
 // Open, edit as a whole day, and send the version that was read.
 await click(events()[0]);assert.match($('#eventWhen').textContent,/09:30–10:00/);assert.equal($('.eventNotes').textContent,full.notes)
 await click('[data-act=editEvent]');assert.equal($('#evNotes').value,full.notes);$('#evAll').click();assert($('#evTime').hidden)
 await click('[data-act=saveEvent]');const c=sent('eventSave').at(-1)
 assert.deepEqual([c.href,c.mark,c.start,c.end,c.allDay,c.key],['/w/3.ics','"1"',day(3),day(3),true,undefined])
 // Deleting asks first.
 await click(events()[0]);await click('[data-act=deleteEvent]');await sure(false);assert.equal(sent('eventDelete').length,0)
 await click('[data-act=deleteEvent]');await sure(true);assert.deepEqual([sent('eventDelete')[0].href,sent('eventDelete')[0].mark],['/w/3.ics','"1"'])
 // Repeating events keep their times. Events with guests and linked calendars have no buttons.
 read={...full,repeats:true};await click(events()[0]);assert.equal($('[data-act=deleteEvent]').textContent,'Delete series')
 await click('[data-act=editEvent]');assert.equal($('#evDay'),null);await click('[data-act=saveEvent]');assert.equal(sent('eventSave').at(-1).start,full.start)
 // Guests: the button says that people get an email.
 const people=[{address:'ada@example.test',name:'Vale, Ada',answer:'ACCEPTED'},{address:'bob@example.test',name:'',answer:'NEEDS-ACTION'}]
 await click('[data-day="'+day(12)+'"]');$('#evTitle').value='Fair';const type=v=>{$('#evGuests').value=v;$('#evGuests').dispatchEvent(new w.Event('input'))}
 assert.equal($('[data-act=saveEvent]').textContent,'Save');type('ada@example.test');assert.equal($('[data-act=saveEvent]').textContent,'Save and invite');assert(!$('#guestNote').hidden)
 type('');assert.equal($('[data-act=saveEvent]').textContent,'Save');type('ada@example.test, bob@example.test');notice='The invitation may not have been sent.'
 await click('[data-act=saveEvent]');assert.equal(sent('eventSave').at(-1).guests,'ada@example.test, bob@example.test');assert.match($('.modal').textContent,/may not have been sent.*saved in your calendar/s);notice=''
 read={...full,guests:people,sends:'server'};await click(events()[0]);assert.match($('.eventGuests').textContent,/Vale, Ada accepted, bob@example.test no answer yet/)
 await click('[data-act=editEvent]');assert.equal($('#evGuests').value,'"Vale, Ada" <ada@example.test>, bob@example.test');assert.equal($('[data-act=saveEvent]').textContent,'Save and tell guests');await click('[data-act=close]')
 await click(events()[0]);await click('[data-act=deleteEvent]');assert.match($('#sure').textContent,/cancellation by email/);await sure(false)
 for(const [more,text] of [[{mine:false,organiser:'Boss'},/Organised by Boss/],[{repeats:true},/repeating event that has guests/],[{sends:''},/no account for sending/]]){
  read={...full,guests:people,sends:'server',...more};await click(events()[0]);assert.match($('.modal').textContent,text);assert.equal($('[data-act=editEvent]'),null)}
 const before=sent('eventRead').length;await click(events()[2]);assert.match($('.modal').textContent,/read-only/);assert.equal(sent('eventRead').length,before);await click('[data-act=close]')
 // Without a writable calendar there is nothing to create.
 calendar.calendars[0].writable=false;w.t.action('mode:1');await wait(60);assert.equal($('#newEvent').style.display,'none');assert.equal($('[data-day="'+day(12)+'"]').dataset.act,undefined)
 // Months are read when they come into view, and the title follows.
 const title=$('#calTitle').textContent,months=new Set(requests.filter(r=>r.opName==='calendar').map(r=>r.year+'-'+r.month)).size
 await click('[data-act="month:1"]');assert.notEqual($('#calTitle').textContent,title);assert.equal(new Set(requests.filter(r=>r.opName==='calendar').map(r=>r.year+'-'+r.month)).size,months+1)
 assert.equal(events().length,3,'the first month keeps its events');for(let i=0;i<20;i++)await click('[data-act="month:1"]');await click('[data-act=today]');assert.equal($('#calTitle').textContent,title);assert.equal(events().length,3)
 // Updates: only on request, with the notes as plain text.
 assert(!requests.some(r=>r.opName==='update'));w.t.action('settings');await click('[data-act=update]')
 assert.match($('.modal').textContent,/Folio 0\.0\.2 is available.*Better <i>things<\/i>/s)
 failing='Not enough free disk space';await click('[data-act=installUpdate]');assert.match($('#feedback').textContent,/disk space/);assert(!requests.some(r=>r.opName==='quit'))
 failing='';latest.newer=false;w.t.action('update');await wait();assert.match($('.modal').textContent,/latest version, 0\.0\.1/)
 latest={...latest,newer:true,can:false};w.t.action('update');await wait();assert.equal($('[data-act=installUpdate]'),null);assert.equal($('.modal a').target,'_blank')
 // A sync does not hold up quitting. If quitting fails, the sync display goes on.
 w.t.syncAll(0,true).catch(()=>{});await wait();assert(!$('#syncMeter').hidden)
 const toastText=()=>$('#toast').style.display==='none'?'':$('#toast').textContent,quits=()=>requests.filter(r=>r.opName==='quit').length
 failing='Wait for pending write settings';w.t.action('close');w.t.action('quit');assert.equal(toastText(),'Stopping sync…');await wait()
 assert.equal(quits(),1);assert.match(toastText(),/pending write settings/);failing=''
 const polls=requests.filter(r=>r.opName==='progress').length;await wait(1400);assert(requests.filter(r=>r.opName==='progress').length>polls);assert(!$('#syncMeter').hidden)
 latest.can=true;w.t.action('update');await wait();await click('[data-act=installUpdate]');await wait(60)
 assert.equal(quits(),2)
 assert.equal(requests.findLast(r=>r.install).install,'0.0.2');assert.equal(requests.at(-1).opName,'quit');assert.equal(requests.at(-1).update,true)
 assert.match(w.document.body.textContent,/opens again in a moment/)
 console.log('Events and updates passed');w.close()
})().catch(e=>{console.error(e);process.exit(1)})
