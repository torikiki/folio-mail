// Designed mail follows the dark theme: pages darken, text stays readable and bright designs stay.
const {JSDOM}=require('jsdom'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path')
const app=path.resolve(__dirname,'../app'),html=fs.readFileSync(path.join(app,'index.html'),'utf8')
const dom=new JSDOM(html,{url:'http://localhost/#key',runScripts:'outside-only',pretendToBeVisual:true})
const w=dom.window,$=q=>w.document.querySelector(q)
w.HTMLElement.prototype.scrollIntoView=()=>{}
const design='<html><body bgcolor="#eeeeee"><table><tr><td><table style="background-color:#ffffff"><tr><td>News</td></tr></table></td></tr></table></body></html>'
const message={id:1,acct:2,folder:'Inbox',title:'News',files:[],name:'Shop',address:'shop@example.test',recipients:'',cc:'',body:'News',rich:design,stamp:1797900000,unread:false}
w.fetch=async(_,o)=>{
 const r=JSON.parse(o.body),accounts=[{id:1,name:'Local',address:'',kind:'local'},{id:2,name:'Me',address:'me@example.test',boxes:[],selected:[]}]
 return {ok:true,json:async()=>({result:r.opName==='state'?{instance:'x',cursor:1,full:true,deleted:[],messages:[message],settings:{},pending:0,accounts}:[]})}
}
const ui=fs.readFileSync(path.join(app,'ui.js'),'utf8')
w.eval(ui.slice(0,ui.lastIndexOf('start().catch('))+'\nwindow.t={reload,change,action,darken,readColour,contrast}})()')
// Colours in the page after Folio adapted it.
function adapt(body,blocked=false){
 const d=new JSDOM('<html style="background-color:#fff"><head></head><body style="color:#222">'+body+'</body></html>').window.document
 w.t.darken(d,blocked)
 const colour=v=>[...w.t.readColour(v)]
 const ground=el=>{for(;el;el=el.parentElement)if(el.style.backgroundColor)return colour(el.style.backgroundColor)}
 return id=>{
  const el=d.getElementById(id),back=ground(el),ink=colour(el.style.color)
  return {back,ink,light:(back[0]+back[1]+back[2])/765,contrast:w.t.contrast(ink,back)}
 }
}
;(async()=>{
 const at=adapt(`<div id="card" style="background-color:#ffffff"><p id="grey" style="color:#666666">a</p><a id="link" style="color:#0067b8">b</a><p id="secret" style="color:#ffffff">c</p>
  <div id="row" style="background-color:#f2f2f2;border:1px solid #dddddd">d</div><div id="pastel" style="background-color:#fff3cd;color:#664d03">e</div>
  <a id="button" style="background-color:#0078d4;color:#ffffff">f</a><span id="badge" style="background-color:#ffc107">g</span><div id="veil" style="background-color:rgba(0,0,0,.06)">h</div></div>
  <div id="footer" style="background-color:#111111;color:#eeeeee">i</div>`)
 for(const id of ['card','grey','link','row','pastel','veil']){
  const x=at(id)
  assert(x.light<.3,id+' is dark');assert(x.contrast>=4.5,id+' is readable: '+x.contrast)
 }
 assert.deepEqual(at('card').back,[32,35,46,1],'white matches the reading pane')
 assert(at('row').light>at('card').light,'a grey row still differs from the page')
 assert(at('secret').contrast<1.1,'text hidden in the background stays hidden')
 assert.deepEqual([at('button').back,at('button').ink],[[0,120,212,1],[255,255,255,1]],'a bright button stays')
 // The badge keeps its dark text, although the text around it turned light.
 assert.deepEqual([at('badge').back,at('badge').ink],[[255,193,7,1],[34,34,34,1]])
 assert.deepEqual([at('footer').back,at('footer').ink],[[17,17,17,1],[238,238,238,1]],'dark areas stay')
 // A picture keeps its light page and dark text. A blocked one counts as missing.
 const picture='<div id="hero" style="background-image:url(https://img.example.test/a.png)">j</div>'
 const shown=adapt(picture)('hero');assert.deepEqual([shown.back,shown.ink],[[255,255,255,1],[34,34,34,1]])
 const missing=adapt(picture,true)('hero');assert(missing.light<.3&&missing.contrast>=4.5)
 // One message can go back to its own colours. The light theme never changes them.
 await w.t.reload(true);w.t.change('Inbox')
 const dark=()=>$('.mailFrame').matches('.dark'),source=()=>$('.mailFrame').getAttribute('srcdoc')
 const menu=()=>{$('main [data-act="more"]').click();return $('#menu').textContent}
 assert(dark());assert.match(source(),/folioShow/)
 assert.match(menu(),/Original colours/);$('#menu [data-act="colours"]').click()
 assert(!dark());assert.doesNotMatch(source(),/folioShow/)
 assert.match(menu(),/Dark colours/);$('#menu [data-act="colours"]').click();assert(dark())
 w.t.action('theme:Light');assert(!dark());assert.doesNotMatch(menu(),/colours/)
 console.log('Dark mail passed');w.close()
})().catch(e=>{console.error(e);process.exit(1)})
