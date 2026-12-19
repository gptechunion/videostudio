import {Easing, interpolate} from 'remotion';
export const out = Easing.bezier(.2,.8,.2,1);
export const fade = Easing.bezier(.37,0,.63,1);
export const progress = (f:number,start:number,duration:number) => interpolate(f,[start,start+Math.max(1,duration)],[0,1],{extrapolateLeft:'clamp',extrapolateRight:'clamp',easing:out});
export const pop = (f:number,start:number,fps:number) => {const t=progress(f,start,Math.max(2,Math.round(fps*.23))); return {opacity: f<start?0:Math.min(1,t*4),transform:`scale(${interpolate(t,[0,.75,1],[.78,1.05,1])})`};};
export const fadeOut = (f:number,start:number,duration:number) => 1-interpolate(f,[start,start+Math.max(1,duration)],[0,1],{extrapolateLeft:'clamp',extrapolateRight:'clamp',easing:fade});
export const grow = (f:number,start:number,duration:number) => progress(f,start,duration);
