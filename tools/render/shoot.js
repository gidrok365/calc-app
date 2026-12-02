const {chromium}=require('playwright');
(async()=>{const b=await chromium.launch({args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
const p=await b.newPage({viewport:{width:1600,height:1000}});
p.on('console',m=>console.log('console:',m.text()));p.on('pageerror',e=>console.log('err:',e.message));
const out=process.argv[2];
for(const [L,W,e,v] of [[3,2,'siding','fr'],[3,1.5,'siding','fl'],[3,2,'prof','fr'],[3,1.5,'prof','fl'],[3,1.5,'siding','fr'],[3,2,'prof','fl']]){
 await p.goto(`http://127.0.0.1:8765/tools/render/post.html?L=${L}&W=${W}&e=${e}&v=${v}`);
 await p.waitForFunction(()=>document.title==='ready',null,{timeout:30000});await p.waitForTimeout(500);
 const f=`${out}/post_${L}x${W}_${e}_${v}.png`;await p.screenshot({path:f});console.log(f)}
await b.close()})();
