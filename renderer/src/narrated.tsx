import React from 'react';
import {AbsoluteFill, Audio, Img, staticFile, useCurrentFrame} from 'remotion';
import {Icon} from './icons';
import {EditorialPlan} from './editorial';

type Shot = EditorialPlan['scenes'][number];
const ink = '#0b0b0d';
const paper = '#fff';
const colors = ['#ff368b', '#b6ef43', '#ff8a00'];
const clamp = (v:number) => Math.min(1, Math.max(0, v));
const ease = (t:number) => 1 - Math.pow(1 - clamp(t), 4);
const center: React.CSSProperties = {display:'flex', alignItems:'center', justifyContent:'center', textAlign:'center'};
const region = (y:number, w:number, h:number):React.CSSProperties =>
  ({position:'absolute', left:540 - w/2, top:y - h/2, width:w, height:h, ...center});

// The exact loaded Inter glyphs define the line breaks. Balance a short last line
// and keep Russian prepositions with their object. All text boxes have hard budgets.
function fit(value:string, width:number, height:number, max:number, weight:number) {
  const ctx = document.createElement('canvas').getContext('2d')!;
  const words = value.trim().replace(/(^|\s)(в|с|к|на|от|до|за|по|и|не|из|для)\s+/gi, '$1$2\u00a0').split(/ +/);
  ctx.font = weight + ' 100px Inter';
  const widths = words.map(w => ctx.measureText(w).width / 100);
  const space = ctx.measureText(' ').width / 100;
  for(let size=max;size>=30;size-=2) {
    const limit = width/size;
    if (Math.max(...widths) > limit) continue;
    const lines:string[] = [];
    let start=0;
    while(start<words.length){
      let end=start+1, n=widths[start];
      while(end<words.length && n+space+widths[end]<=limit) n+=space+widths[end++];
      if (end===words.length-1 && end-start>2 && widths[end-1]+space+widths[end]<=limit) end--;
      lines.push(words.slice(start,end).join(' '));
      start=end;
    }
    if (lines.length*size*1.09<=height) return {size,lines};
  }
  throw new Error('Для безопасной зоны сократите надпись «'+value+'»');
}

function copy(value:string,w:number,h:number,max:number,weight=900,marker='#b6ef43') {
  if(!value) return null;
  const {size,lines}=fit(value.replace(/\*/g,''),w,h,max,weight);
  const marked=value.match(/\*([^*]+)\*/);
  // Track character offsets across a line break, including nonbreaking spaces.
  let offset=0;
  const highlight=(line:string)=>{
    if(!marked)return line;
    const left=(marked.index ?? 0)-offset;
    offset+=line.length+1;
    const from=Math.max(0,left), to=Math.min(line.length,left+marked[1].length);
    if(from>=to)return line;
    return <>{line.slice(0,from)}<span style={{background:'linear-gradient(transparent 78%, '+marker+' 78%, '+marker+' 93%, transparent 93%)'}}>{line.slice(from,to)}</span>{line.slice(to)}</>;
  };
  return <div style={{fontWeight:weight,fontSize:size,letterSpacing:weight===900?'-.045em':'-.015em',
    lineHeight:1.09,textAlign:'center',whiteSpace:'nowrap'}}>
    {lines.map((line,i)=><div key={i}>{highlight(line)}</div>)}
  </div>;
}

function ObjectArt({s,t}:{s:Shot;t:number}) {
  const question=s.layout==='question';
  const r=s.circle?.radius ?? 288;
  const stroke=s.circle?.stroke ?? 0;
  const y=s.circle?.y ?? 1170;
  const a=ease(t/.36);
  const size = r*(question?1.06:1.18);
  const photo=!!s.photo;
  return <div style={{...region(y,r*2,r*2),boxSizing:'border-box',borderRadius:'50%',
    background:question?paper:s.accent,border:stroke?stroke+'px solid '+ink:undefined,
    overflow:'hidden',transform:'scale('+(.88+.12*a)+')',opacity:a}}>
    <div style={{...center,transform:'scale('+(.84+.16*ease((t-.04)/.37))+')'}}>
      {photo ? <Img src={staticFile('photo-'+s.photo+'.png')}
          style={{objectFit:'contain',width:r*1.34,height:r*1.34,borderRadius:28}}/> :
        <Icon name={s.icon} color={ink} size={size} weight={3.5}/>}
    </div>
  </div>;
}

function Diagram({s,t}:{s:Shot;t:number}) {
  const bars=s.layout==='bars', steps=s.layout==='steps';
  return <div style={{...region(1160,888,706),flexDirection:'column',gap:24}}>
    {s.labels.map((label,i)=>{
      const a=ease((t-.09*i)/.32);
      return <div key={i} style={{width:'100%',boxSizing:'border-box',background:steps?colors[i]:paper,
        border:steps?'none':'5px solid '+ink,borderRadius:38,padding:'24px 36px',opacity:a,
        transform:'scale('+(.92+.08*a)+')'}}>
        <div style={{...center,justifyContent:'space-between',minHeight:86}}>
          {steps?<><div style={{...center,width:82,height:82,borderRadius:41,background:ink,color:paper}}>
            {copy(String(i+1),64,72,48)}</div>{copy(label,670,108,66)}</>:
            <>{copy(label,412,110,54,600)}{copy(s.numbers[i],352,110,80)}</>}
        </div>
        {bars && <div style={{marginTop:12,borderRadius:15,height:28,background:'#efeff1'}}>
          <div style={{height:'100%',borderRadius:15,background:colors[i],width:100*s.ratios[i]*ease((t-.1*i)/.55)+'%'}}/>
        </div>}
      </div>;
    })}
  </div>;
}

function scene(s:Shot,t:number) {
  const question=s.layout==='question', stat=s.layout==='stat';
  const chart=['bars','receipt','steps'].includes(s.layout);
  const a=ease(t/.28);
  return <AbsoluteFill style={{background:question?s.accent:paper,color:ink,fontFamily:'Inter, sans-serif'}}>
    <div style={{...region(s.detail?418:474,896,344),opacity:a,transform:'scale('+(.94+.06*a)+')'}}>
      {copy(s.title,896,344,146,900,question?paper:'#b6ef43')}
    </div>
    {s.detail && <div style={{...region(702,852,184),opacity:ease((t-.04)/.26)}}>
      {copy(s.detail,852,184,62,500)}
    </div>}
    {stat ? <div style={{...region(1152,892,456),borderRadius:72,background:s.accent,
        opacity:a,transform:'scale('+(.81+.19*ease(t/.38))+')'}}>
        {copy(s.numbers[0],804,358,260)}
      </div> : chart ? <Diagram s={s} t={t}/> : <ObjectArt s={s} t={t}/>}
  </AbsoluteFill>;
}

export function NarratedMovie({plan}:{plan:EditorialPlan}) {
  const f=useCurrentFrame();
  const i=plan.scenes.findIndex(s=>s.endFrame>f);
  const current=plan.scenes[i];
  const t=i===0?1:(f-current.startFrame)/plan.fps;
  // Incoming cut is never empty. No lateral camera motion or decorative wipes.
  return <AbsoluteFill>
    <Audio src={staticFile('score.wav')}/>
    {scene(current,t+.06)}
  </AbsoluteFill>;
}
