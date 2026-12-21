// Rebuild the gallery from the same composition as the production renderer.
import {bundle} from '@remotion/bundler';
import {openBrowser, renderStill, selectComposition} from '@remotion/renderer';
import {readFile, mkdtemp, mkdir, rm, copyFile} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {tmpdir} from 'node:os';
const root = path.dirname(fileURLToPath(import.meta.url));
const temp=await mkdtemp(path.join(tmpdir(),'studio-themes-'));
const publicDir=path.join(temp,'assets');
const out=path.resolve(root,'../web/templates');
const browserExecutable=process.argv[2] || undefined;
const browser=await openBrowser('chrome',{browserExecutable});
try {
  await mkdir(publicDir);
  await mkdir(out,{recursive:true});
  const templates=JSON.parse(await readFile(path.join(root,'src/templates.json'),'utf8'));
  const items=['coffee','apple','croissant','cola','burger','fries'];
  for(const item of items)await copyFile(path.join(root,'src',item+'.png'),path.join(publicDir,'photo-'+item+'.png'));
  const serveUrl=await bundle({entryPoint:path.join(root,'src/index.tsx'),publicDir,outDir:path.join(temp,'bundle'),
    webpackOverride:config=>({...config,resolve:{...config.resolve,modules:[path.join(root,'node_modules'),...(config.resolve.modules??['node_modules'])]}})});
  for(const [i,template] of Object.keys(templates).entries()){
    const scenes=['hero','stat','steps'].map((kind,j)=>({
      id:'s0'+(j+1),layout:kind,startFrame:j*72,endFrame:(j+1)*72,photo:0,icon:'coffee',
      title:[['Цена кофе','Простой выбор','Вкус роскоши','Новая формула','Цены растут','Сила привычки'][i],'Рост продаж','Путь клиента'][j],
      detail:'',labels:j===2?['Внимание','Интерес','Покупка']:[],numbers:j===1?['32%']:[],ratios:[],
      accent:templates[template].accent,motion:{kind,items:j?[]:[items[i]],pictures:[],entry:0,phase:0,cues:[0]}
    }));
    const inputProps={plan:{design:{template},profile:'editorial',soundtrack:'silent',narrated:true,scenes,fps:24,durationFrames:216}};
    const opts={serveUrl,inputProps,browserExecutable,puppeteerInstance:browser};
    const composition=await selectComposition({...opts,id:'Main'});
    for(let j=0;j<3;j++) await renderStill({...opts,composition,frame:j*72+36,scale:0.5,
      imageFormat:'jpeg',jpegQuality:92,output:path.join(out,template+'-'+j+'.jpg')});
    console.log(template);
  }
}finally{
  await browser.close({silent:true});
  await rm(temp,{recursive:true,force:true});
}
