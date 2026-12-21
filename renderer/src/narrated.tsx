import React from 'react';
import {AbsoluteFill, Img, staticFile} from 'remotion';
import {Icon} from './icons';
import type {EditorialPlan} from './editorial';

type Shot = EditorialPlan['scenes'][number];
const ink = '#0b0b0d';
const paper = '#fff';
const colors = ['#ff368b', '#b6ef43', '#ff8a00'];
const textOn = (background?:string) => background===colors[0] ? paper : ink;
const clamp = (v:number) => Math.min(1, Math.max(0, v));
export const ease = (t:number) => 1 - Math.pow(1 - clamp(t), 4);
export const center: React.CSSProperties = {display:'flex', alignItems:'center', justifyContent:'center', textAlign:'center'};
export const region = (y:number, w:number, h:number):React.CSSProperties =>
  ({position:'absolute', left:540 - w/2, top:y - h/2, width:w, height:h, ...center});

// The exact loaded Inter glyphs define the line breaks. Balance a short last line
// and keep Russian prepositions with their object. All text boxes have hard budgets.
function fit(value:string, width:number, height:number, max:number, weight:number, font:string) {
  const ctx = document.createElement('canvas').getContext('2d')!;
  const words = value.trim().replace(/(^|\s)(в|с|к|на|от|до|за|по|и|не|из|для)\s+/gi, '$1$2\u00a0').split(/ +/);
  ctx.font = weight + ' 100px ' + font;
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

export function copy(value:string,w:number,h:number,max:number,weight=900,marker='#b6ef43',font='Inter') {
  if(!value) return null;
  const {size,lines}=fit(value.replace(/\*/g,''),w,h,max,weight,font);
  const marked=value.match(/\*([^*]+)\*/);
  // Track character offsets across a line break, including nonbreaking spaces.
  let offset=0;
  const highlight=(line:string)=>{
    if(!marked)return line;
    const left=(marked.index ?? 0)-offset;
    offset+=line.length+1;
    const from=Math.max(0,left), to=Math.min(line.length,left+marked[1].length);
    if(from>=to)return line;
    // On pink, keep the white underline clear of the white glyphs.
    const underline: React.CSSProperties=marker===paper
      ? {textDecoration:'underline',textDecorationThickness:'.045em',textUnderlineOffset:'.075em'}
      : {background:'linear-gradient(transparent 78%, '+marker+' 78%, '+marker+' 93%, transparent 93%)'};
    return <>{line.slice(0,from)}<span style={underline}>{line.slice(from,to)}</span>{line.slice(to)}</>;
  };
  return <div style={{fontFamily:font,fontWeight:weight,fontSize:size,letterSpacing:weight===900?'-.045em':'-.015em',
    lineHeight:1.09,textAlign:'center',whiteSpace:'nowrap'}}>
    {lines.map((line,i)=><div key={i}>{highlight(line)}</div>)}
  </div>;
}

export function ObjectArt({s,t}:{s:Shot;t:number}) {
  const question=s.layout==='question';
  const r=s.circle?.radius ?? 288;
  const stroke=s.circle?.stroke ?? 0;
  const y=s.circle?.y ?? 1170;
  const a=ease(t/.36);
  const size = r*(question?1.06:1.18);
  const photo=!!s.photo;
  const item=s.motion?.items[0];
  return <div style={{...region(y,r*2,r*2),boxSizing:'border-box',borderRadius:'50%',
    background:question?paper:s.accent,border:stroke?stroke+'px solid '+ink:undefined,
    overflow:'hidden',transform:'scale('+(.88+.12*a)+')',opacity:a}}>
    <div style={{...center,transform:'scale('+(.84+.16*ease((t-.04)/.37))+')'}}>
      {photo ? <Img src={staticFile('photo-'+s.photo+'.png')}
          style={{objectFit:'contain',width:r*1.34,height:r*1.34,borderRadius:28}}/> :
        item ? <Product name={item} size={r*1.5}/> : <Icon name={s.icon} color={ink} size={size} weight={3.5}/>}
    </div>
  </div>;
}

function Diagram({s,t}:{s:Shot;t:number}) {
  const bars=s.layout==='bars', steps=s.layout==='steps';
  return <div style={{...region(1160,888,706),flexDirection:'column',gap:24}}>
    {s.labels.map((label,i)=>{
      const a=ease((t-.09*i)/.32);
      return <div key={i} style={{width:'100%',boxSizing:'border-box',background:steps?colors[i]:paper,
        color:steps?textOn(colors[i]):ink,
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

function Ribbon({t,top,phase}:{t:number;top:number;phase:number}){
  return ['#ff8a00','#ff368b','#b6ef43'].map((background,i)=>
    <div key={i} style={{position:'absolute',top:top+i*134,left:-175,width:1450,height:1320,
      background,borderRadius:155,transformOrigin:'50% 12%',
      transform:'translateY('+((1-ease((t-i*.045)/.52))*820)+'px) rotate('+((phase===2?1:-1)*(9-1.7*i)+Math.sin(t*1.9+i))+ 'deg)'}}/>);
}

function Stroke({t,color,ring=false}:{t:number;color:string;ring?:boolean}){
  return <svg viewBox="0 0 600 190" style={{position:'absolute',width:'100%',height:'100%',overflow:'visible',inset:0}} preserveAspectRatio="none">
    <path d={ring?'M480 12C130 -28 -54 52 10 133C83 227 612 193 600 87C597 47 542 24 450 16':
      'M8 100 Q276 37 592 87'} pathLength={1} strokeDasharray={1} strokeDashoffset={1-ease(t/.65)}
      fill="none" stroke={color} strokeWidth={ring?13:18} strokeLinecap="round" vectorEffect="non-scaling-stroke"/>
  </svg>;
}

function Product({name,size}:{name:string;size:number}){
  return <Img src={staticFile('photo-'+name+'.png')} style={{width:size,height:size,objectFit:'contain'}}/>;
}

export function StillLife({s,t,y,size}:{s:Shot;t:number;y:number;size:number}){
  const {items=[],entry=0,kind}=s.motion||{};
  const join=entry>0 ? ease((t-entry)/.47) : 1;
  const count=items.length;
  const z=kind==='poster'?1.08:1;
  return <div style={{...region(y,1000,size),transform:'scale('+z+')'}}>
    <div style={{position:'absolute',bottom:'-1%',width:size*.87,height:size*.08,
      borderRadius:'100%',background:'radial-gradient(ellipse,#2b160447,transparent 68%)'}}/>
    {s.photo ? <Img src={staticFile('photo-'+s.photo+'.png')} style={{width:'94%',height:'100%',objectFit:'contain',
      borderRadius:46,transform:'translateY('+((1-ease(t/.5))*110)+'px)'}}/> :
    count ? items.map((name,i)=>{
      const main=i===0;
      const fraction=main ? 1-join*(count===3 ? .32 : count===2 ? .25 : 0) : count===2 ? .67 : .58;
      const d=size*fraction;
      const x=(count===2?(main?-.19:.235):main?0:i===1?-.33:.33)*size;
      const a=main?1:ease((t-entry-(i-1)*.09)/.45);
      const lift=count===3 && !main ? .17 : count===2 && !main ? .04 : 0;
      return <div key={name} style={{position:'absolute',left:500-d/2+x*a*join,bottom:size*lift,
        width:d,height:d,zIndex:main?2:1,opacity:a,transformOrigin:'50% 95%',
        transform:'translateY('+((1-a)*124+Math.sin(t*2+i)*4)+'px) rotate('+((main?0:i===1?-8:7)*a)+'deg)'}}>
        <Product name={name} size={d}/>
      </div>;
    }) : <div style={{...center,background:paper,border:'12px solid '+ink,width:size*.76,height:size*.76,
      borderRadius:kind==='poster'?'50%':'21%',transform:'rotate('+(-6+Math.sin(t*2)*2)+'deg) scale('+(.8+.2*ease(t/.4))+')'}}>
      <Icon name={s.icon} size={size*.5} color={ink} weight={3.5}/>
    </div>}
  </div>;
}

// Thousands and the currency form one typographic unit. Shrink to the cell, never wrap digits.
export const amount = (text:string) => text.replace(/\s+/g,'\u00a0');

export function Bill({s,t,tint}:{s:Shot;t:number;tint?:string}){
  const total=!!s.bill;
  const {values,labels,pictures}=s.bill||{values:s.numbers,labels:s.labels,pictures:s.motion!.pictures};
  const cues=s.motion!.cues;
  const starts=values.map((_,i)=>i===0 ? 0 : s.carried ? .48 : Math.max(.22,cues[i]-.44));
  const current=starts.filter(start=>start<=t).length-1;
  const sum=total?ease((t-cues[0]+.17)/.3):0;
  // Unroll the paper first. Never let an entering row paint over the barcode.
  const height=235+starts.reduce((n,start,i)=>n+192*(total || i===0 ? 1 : ease((t-start+.21)/.2)),0)
    +(total?160*ease((t-cues[0]+.4)/.22):0);
  const teeth=Array.from({length:35},(_,i)=>i*25+','+(i%2?13:0)).join(' ');
  return <div style={{position:'absolute',left:115,top:625,width:850,height:1000,
    transform:'rotate('+(-2.3+(total?sum*2.3:0))+'deg)'}}>
    <div style={{position:'relative',height}}>
      <div style={{position:'absolute',inset:'13px 0 0',background:paper,boxShadow:'0 16px 28px #71340026'}}/>
      <svg width={850} height={16} style={{position:'absolute',top:0,left:0}}>
        <polygon points={teeth+' 850,16 0,16'} fill={paper}/>
      </svg>
      <div style={{position:'absolute',left:50,top:55,width:750,borderBottom:'5px dotted #bdbdbd'}}/>

      {values.map((value,i)=>{
        const active=!total && current===i, bg=active?(tint || [colors[1],colors[2],colors[0]][i]):paper;
        if(!total && t<starts[i]) return null;
        return <div key={i} style={{...center,position:'absolute',top:84+i*192,left:30,width:790,height:175,
          borderRadius:29,background:bg,color:textOn(bg)}}>
          {pictures[i] && <Product name={pictures[i]} size={150}/>}
          <div style={{...center,justifyContent:'flex-start',paddingLeft:10,width:pictures[i]?263:413}}>
            {copy(labels[i],pictures[i]?250:400,142,55,700)}
          </div>
          <div style={{...center,width:332,justifyContent:'flex-end',opacity:total?1:ease((t-(s.carried?starts[i]:cues[i])+.12)/.24)}}>
            {copy(amount(value),326,120,72)}
          </div>
        </div>;
      })}
      {total && <div style={{...center,position:'absolute',left:30,top:89+values.length*192,width:790,height:148,
        justifyContent:'space-between',color:ink,background:tint||colors[1],padding:'0 38px',opacity:sum}}>
        {copy('ИТОГО',260,112,63)}{copy(amount(s.numbers[0]),440,115,94)}
      </div>}
      <div style={{position:'absolute',bottom:43,left:146,width:558,height:65,background:
        'repeating-linear-gradient(90deg,#101010 0 7px,white 7px 12px,#101010 12px 15px,white 15px 20px,#101010 20px 33px,white 33px 39px)'}}/>
    </div>
  </div>;
}
function Bars({s,t}:{s:Shot;t:number}){
  const withArt=!!(s.motion?.items.length || s.photo);
  return <>
    {withArt && <StillLife s={s} t={t} y={s.numbers.length===3?847:881} size={s.numbers.length===3?414:500}/>}
    <div style={{...region(withArt?1400:1140,874,750),flexDirection:'column',gap:40}}>
      {s.numbers.map((value,i)=>{
        const a=ease((t-s.motion!.cues[i]+.16)/.47);
        return <div key={i} style={{width:'100%'}}>
          <div style={{...center,justifyContent:'space-between',height:100}}>
            {copy(s.labels[i],540,99,57,600)}
            <div style={{opacity:a}}>{copy(amount(value),365,99,81)}</div>
          </div>
          <div style={{height:53,background:'#eee',borderRadius:14,marginTop:7}}>
            <div style={{background:[colors[1],colors[0],colors[2]][i],width:100*s.ratios[i]*a+'%',height:'100%',borderRadius:14}}/>
          </div>
        </div>;
      })}
    </div>
  </>;
}

export function narratedScene(s:Shot,time:number,opening=false) {
  const kind=s.motion?.kind||s.layout;
  const question=kind==='question', stat=kind==='stat';
  const receipt=kind==='receipt'||kind==='total';
  const t=opening?time:time+.06;
  const phase=s.motion?.phase||0;
  const art=!!(s.motion?.items.length || s.photo);
  const background=question?s.accent:receipt?colors[2]:kind==='poster'?colors[1]:paper;
  const a=opening?1:ease(t/.28);
  const detail=!receipt && kind!=='bars' && !s.oldPrice && s.detail;
  const mark=(!detail && !s.title.includes('*') && !receipt && !question && !s.oldPrice);
  const lift=opening?1:t;
  const reveal=s.motion?.cues[0]||0;
  return <AbsoluteFill style={{background,color:textOn(background),fontFamily:'Inter, sans-serif'}}>
    {question && [740,1050,1360,1670].map(d=><div key={d} style={{...region(1180,d,d),border:'3px solid #ffffff40',borderRadius:'50%'}}/>)}
    {(kind==='hero'||(stat&&art)) && <Ribbon t={lift} top={stat?1395:1160} phase={phase}/>}
    <div style={{...region(418,896,344),opacity:a,transform:'scale('+(.94+.06*a)+')'}}>
      <div style={{position:'relative'}}>
        {copy(s.title,s.compactTitle?796:896,344,s.compactTitle?122:146,900,question?paper:'#b6ef43')}
        {mark && <div style={{position:'absolute',width:'84%',height:62,top:'100%',left:'8%'}}>
          <Stroke t={t} color={phase===1?colors[2]:colors[0]}/>
        </div>}
      </div>
    </div>
    {detail && <div style={{...region(702,852,184),opacity:ease((t-.04)/.26)}}>
      {copy(detail,852,184,62,500)}
    </div>}
    {receipt ? <Bill s={s} t={t}/> : kind==='bars' && s.motion ? <Bars s={s} t={t}/> :
      question ? <ObjectArt s={s} t={lift}/> : kind==='steps'||kind==='bars' ? <Diagram s={s} t={t}/> :
      stat ? <>
        {s.oldPrice && <div style={{...region(700,470,140),color:'#676767'}}>
          {copy(s.oldPrice,465,130,109)}
          <div style={{position:'absolute',width:'78%',height:40,transform:'rotate(-8deg)'}}><Stroke color={colors[0]} t={t-.2}/></div>
        </div>}
        <div style={{...region(art?945:1160,818,art?262:365),background:s.accent,color:textOn(s.accent),
          borderRadius:61,opacity:s.oldPrice?ease((t-reveal+.48)/.32):1,transform:'rotate(-3deg) scale('+(1+.06*Math.sin(Math.PI*clamp((t-reveal+.1)/.38)))+')'}}>
          {copy(amount(s.numbers[0]),746,art?232:320,art?204:260)}
        </div>
        {art && <StillLife s={s} t={t} y={1420} size={604}/>}
        {!art && <div style={region(1160,930,490)}><Stroke color={ink} ring t={t-reveal}/></div>}
      </> :
      <>{kind==='focus' && <div style={region(1240,932,835)}><Stroke color={colors[0]} ring t={t-.3}/></div>}
        <StillLife s={s} t={t} y={detail?1235:1175} size={detail?790:880}/>
      </>}
  </AbsoluteFill>;
}
