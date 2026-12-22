const fs0=require('node:fs')
let s=fs0.readFileSync(__dirname+'/selection.cjs','utf8').split('function click(act')[0].replace('return {innerHTML','return {focus(){},content:{childNodes:[]},innerHTML').replace('document:{body:','document:{createElement:stub,body:').replace('hydrate,render,action','hydrate,render,action,compose,addFiles,saveDraft')
s+=`
env.crypto=require('node:crypto')
env.fetch=async(_,init)=>{
 const r=JSON.parse(init.body);requests.push(r)
 const n=['A','B','C'][r.index]
 const result=r.opName==='file'?{name:n+'.csv',data:Buffer.from(n).toString('base64')}:true
 return {ok:true,json:async()=>({result})}
}
env.File=File
env.FileReader=class {readAsDataURL(f){this.result='data:application/octet-stream;base64,RA==';this.onload()}}
;(async()=>{
 const state={accounts:[{id:2,address:'me@example.test',name:'Test',smtp:'smtp.example.test'}],messages:[{id:1,acct:2,folder:'Drafts',title:'Meeting',recipients:'person@example.test',key:'test-draft1',stamp:1797900000,address:'me@example.test',name:'Me',body:'Hi',files:['A','B','C'].map(n=>[n+'.csv',1])}]}
 t.hydrate(state);t.action('view:Drafts');node('#from').value='2';t.compose('edit')
 node('#from').value='2';node('#to').value='person@example.test';node('#title').value='Meeting';node('#body').innerText='Hi'
 t.action('remove:0');t.addFiles([new File(['D'],'D.csv')])
 await t.saveDraft('auto')
 try{await t.saveDraft('send')}catch(e){if(!requests.find(x=>x.opName==='send'))throw e}
 const reqs=requests.filter(r=>['draft','send'].includes(r.opName))
 console.log(reqs.map(x=>[x.opName,JSON.stringify(x.files)]))
 assert.equal(reqs.length,3)
 for(const r of reqs)assert.deepEqual(r.files.map(x=>Buffer.from(x.data,'base64').toString()),['B','C','D'])
 if(process.argv[2])fs.writeFileSync(process.argv[2],JSON.stringify(reqs))
})().catch(e=>{console.error(e);process.exitCode=1})
`
eval(s)
