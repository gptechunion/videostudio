import React from 'react';
import {AbsoluteFill, Img} from 'remotion';
import catalog from './templates.json';
import type {EditorialPlan} from './editorial';
import {amount, Bill, center, copy, ease, ObjectArt, region, StillLife} from './narrated';
import {Icon} from './icons';

export type Design = {template:keyof typeof catalog; name?:string; logo?:string};
type Shot = EditorialPlan['scenes'][number];

export function PageLabel({design}:{design:Design}) {
  const {paper,ink} = catalog[design.template];
  return <div style={{...region(146,900,88),gap:20}}>
    <div style={{...center,background:paper,color:ink,borderRadius:52,gap:16,padding:'10px 28px'}}>
      {design.logo && <Img style={{width:62,height:62,objectFit:'contain'}} src={'data:image/png;base64,'+design.logo}/>}
      {copy(design.name||'',700,64,42,600)}
    </div>
  </div>;
}

export function StyledTransition({design,dt}:{design:Design;dt:number}) {
  const {accent,paper}=catalog[design.template];
  const travel = Math.max(-1, Math.min(1, dt/.23));
  return <AbsoluteFill style={{background:paper,borderLeft:'46px solid '+accent,
    transform:'translateX('+(-travel*115)+'%)'}}/>;
}

export function StyledScene({s,t,index,design,duration}:{
  s:Shot;t:number;index:number;design:Design;duration:number;
}) {
  const key=design.template;
  const {paper,ink,accent,secondary}=catalog[key];
  const luxe=key==='premium', print=key==='editorial', news=key==='news', tech=key==='tech';
  const font=luxe||print?'Georgia, serif':news?'"Inter Tight"':'Inter';
  const kind=s.motion?.kind||s.layout;
  const entry=index===0?1:ease(t/(luxe?.56:.32));
  const art=!!(s.photo||s.motion?.items.length);
  const receipt=kind==='receipt'||kind==='total';
  const rounded=tech?24:news?0:print?12:80;
  const tagInk=luxe||tech?paper:'#ffffff';
  const ctaTime=Math.max(t,2.7*t/duration);
  const clicked=ctaTime>=1.48;
  const detail=!!s.detail && !receipt && kind!=='bars' && !s.oldPrice;
  const stageY=detail?1230:1150;
  const rise=(1-entry)*(tech?110:58);
  const progress=(t/duration)*100;
  return <AbsoluteFill style={{background:paper,color:ink,overflow:'hidden',fontFamily:'Inter'}}>
    {tech && <AbsoluteFill style={{background:
      'radial-gradient(ellipse at 55% 60%,#4334beaa,transparent 54%),linear-gradient(#9083ff1c 2px,transparent 2px),linear-gradient(90deg,#9083ff1c 2px,transparent 2px)',
      backgroundSize:'100% 100%,84px 84px,84px 84px',backgroundPosition:'center,'+(t*12)+'px 0,'+(t*12)+'px 0'}}/>}
    {luxe && <AbsoluteFill style={{background:'radial-gradient(ellipse at 50% 68%,#59462d88,transparent 58%)'}}>
      {[62,76].map(y=><div key={y} style={{...region(y,904,2),background:accent}}/>)}
      <div style={{...region(1765,180,4),background:accent}}/>
    </AbsoluteFill>}
    {news && <>
      <div style={{...region(65,1080,22),background:accent}}/>
      <div style={{position:'absolute',left:-170,bottom:-320,width:1500,height:740,transform:'rotate(-10deg)',background:secondary}}/>
      <div style={{position:'absolute',left:-100,bottom:-240,width:1500,height:400,transform:'rotate(-10deg)',background:accent}}/>
    </>}
    {print && <>
      <div style={{...region(80,910,5),background:ink}}/>
      <div style={{...region(1720,910,4),background:ink}}/>
      <div style={{...region(1780,210,78),color:accent,fontFamily:font,fontSize:48}}>— {String(index+1).padStart(2,'0')} —</div>
    </>}
    {key==='minimal' && <div style={{...region(1730,216,6),background:secondary}}>
      <div style={{height:6,width:progress+'%',background:accent}}/>
    </div>}
    {s.subscribe ? <>
      <div style={{...region(510,440,440),borderRadius:'50%',border:'6px solid '+accent,
        transform:'scale('+(.86+.14*ease(t/.42))+')'}}>
        <Icon name="check" size={280} weight={3} color={accent}/>
      </div>
      <div style={region(1015,894,312)}>{copy(s.title,880,296,122,700,accent,font)}</div>
      <div style={{...region(1390,810,182),borderRadius:rounded,background:clicked?ink:accent,color:clicked?paper:tagInk,
        transform:'scale('+(ease((ctaTime-.15)/.4)*(1-.08*Math.exp(-((ctaTime-1.48)**2)/.006)))+')'}}>
        {copy(clicked?'Вы подписаны':'Подписаться',730,152,76,700)}
        <svg viewBox="0 0 160 180" width="124" height="140" style={{position:'absolute',left:575+500*(1-ease((ctaTime-.66)/.7)),top:112+600*(1-ease((ctaTime-.66)/.7))+610*ease((ctaTime-1.95)/.7)}}>
          <path d="M14 12L144 94L91 104L127 154L91 173L59 117L22 155Z" fill="white" stroke="#111" strokeWidth="9"/>
        </svg>
      </div>
    </> : <>
      <div style={{...region(416,900,340),opacity:entry,transform:'translateY('+rise+'px)'}}>
        {copy(news?s.title.toUpperCase():s.title,s.compactTitle?788:886,338,print?144:luxe?133:126,
          luxe||news||print?700:key==='minimal'?600:900,accent,font)}
      </div>
      <div style={{...region(610,(news?850:luxe?190:110)*entry,news?15:luxe?3:8),background:accent}}/>
      {detail && <div style={{...region(727,854,175),opacity:ease((t+.04)/.38)}}>
        {copy(s.detail,850,168,56,500,accent)}
      </div>}
      {receipt ? <Bill s={s} t={t} tint={luxe||tech?accent:print?secondary:'#cae4f9'}/> :
       kind==='question' ? <>
         <div style={{...region(s.circle?.y||1180,724,724),background:news?'#acc8ff':luxe||tech?accent:secondary,borderRadius:'50%'}}/>
         <ObjectArt s={s} t={t}/>
       </> : kind==='stat' ? <>
         {s.oldPrice && <div style={{...region(716,700,136),textDecoration:'line-through'}}>{copy(s.oldPrice,640,128,86,600)}</div>}
         <div style={{...region(art?976:stageY,896,art?245:356),background:accent,color:tagInk,
           borderRadius:rounded,boxShadow:tech?'0 0 85px #59f7ee44':'none',
           transform:'scale('+(1+.035*Math.sin(Math.PI*Math.min(1,Math.max(0,(t-(s.motion?.cues[0]||0))/.45))))+')'}}>
           {copy(amount(s.numbers[0]),812,art?216:312,230,900)}
         </div>
         {art && <StillLife s={s} t={t} y={1408} size={564}/>}
       </> : kind==='steps'||kind==='bars' ? <div style={{...region(stageY,876,780),flexDirection:'column',gap:28}}>
         {s.labels.map((label,i)=>{
           const bars=kind==='bars';
           const a=ease((t-(bars?(s.motion?.cues[i]||0):i*.08)+.12)/.36);
           return <div key={i} style={{width:856,opacity:bars?1:a,transform:'translateY('+((1-entry)*60)+'px)'}}>
             <div style={{...center,gap:22,justifyContent:'space-between',height:138}}>
               {!bars && <div style={{...center,width:116,height:116,borderRadius:rounded,background:accent,color:tagInk,fontSize:56}}>{i+1}</div>}
               {copy(label,bars?430:682,128,62,600)}
               {bars && <div style={{opacity:a}}>{copy(amount(s.numbers[i]),384,122,75,900)}</div>}
             </div>
             <div style={{height:bars?38:3,background:secondary}}>
               {bars && <div style={{width:100*s.ratios[i]*a+'%',height:'100%',background:accent}}/>}
             </div>
           </div>;
         })}
       </div> : <>
         <div style={{...region(stageY,news?960:782,782),borderRadius:news?0:print?'50% 50% 4% 4%':'50%',
            background:luxe?'transparent':secondary,border:luxe?'4px solid '+accent:'none',
            transform:'scale('+(.94+.06*entry+.008*Math.sin(t*2))+')'}}/>
         {art?<StillLife s={s} t={t} y={stageY} size={742}/>:
           <div style={{...region(stageY,680,680),transform:'scale('+(.85+.15*entry)+')'}}>
             <Icon name={s.icon} size={456} color={luxe?accent:ink} weight={luxe?2:3.5}/>
           </div>}
       </>}
    </>}
  </AbsoluteFill>;
}
