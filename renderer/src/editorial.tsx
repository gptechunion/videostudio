import React from 'react';
import { AbsoluteFill, Audio, Img, staticFile, useCurrentFrame } from 'remotion';
import '@fontsource/inter/900.css';
import { Icon } from './icons';
import { Design, PageLabel, StyledScene, StyledTransition } from './styled';
import { narratedScene } from './narrated';

type Scene = {
  id: string;
  layout: string;
  startFrame: number;
  endFrame: number;
  title: string;
  detail: string;
  labels: string[];
  numbers: string[];
  ratios: number[];
  icon: string;
  photo: number;
  compactTitle?: boolean;
  carried?: boolean;
  motion?: {kind:string;items:string[];cues:number[];pictures:string[];entry:number;phase:number};
  bill?: {labels:string[];values:string[];pictures:string[]};
  oldPrice?: string;
  collage?: number[];
  variant?: number;
  thumbnails?: boolean;
  threshold?: boolean;
  composition?: number;
  subscribe?: boolean;
  entrance?: 'lift' | 'slide' | 'unfold';
  accent?: string;
  circle?: { x: number; y: number; radius: number; stroke: number };
  transition?: string;
  columns?: boolean;
  timeline?: boolean;
};
export type EditorialPlan = {
  narrated?: boolean;
  design?: Design;
  profile: 'editorial';
  fps: number;
  soundtrack: string;
  scenes: Scene[];
  durationFrames: number;
};
const orange = '#ff8a00',
  pink = '#ff368b',
  lime = '#b6ef43',
  ink = '#0b0b0d',
  white = '#fff';
const clamp = (v: number) => Math.max(0, Math.min(1, v));
const ease = (t: number, d = 0.48) => 1 - (1 - clamp(t / d)) ** 4;
const pop = (t: number) => {
  const k = clamp(t / 0.52) - 1;
  return 1 + 2.5 * k ** 3 + 1.5 * k ** 2;
};
const box = (
  left: number,
  top: number,
  width: number,
  height: number,
  extra: React.CSSProperties = {},
): React.CSSProperties => ({
  position: 'absolute',
  left,
  top,
  width,
  height,
  boxSizing: 'border-box',
  ...extra,
});
const transform = (y = 0, r = 0, s = 1) => `translateY(${y}px) rotate(${r}deg) scale(${s})`;
const Center: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  textAlign: 'center',
};

// Measure using the same loaded font as the final frame, including long words and currency.
function fit(text: string, w: number, h: number, max: number, weight: number, leading: number) {
  const ctx = document.createElement('canvas').getContext('2d')!;
  const words = text.trim().split(/\s+/);
  for (let size = max; size >= 14; size -= 2) {
    ctx.font = weight + ' ' + size + 'px Inter';
    const lines: string[] = [];
    let line = '';
    for (const word of words) {
      const next = line ? line + ' ' + word : word;
      if (line && ctx.measureText(next).width > w) {
        lines.push(line);
        line = word;
      } else line = next;
    }
    lines.push(line);
    if (lines.length * size * leading <= h && lines.every((l) => ctx.measureText(l).width <= w))
      return { lines, size };
  }
  throw new Error('Слишком длинный текст для выбранного шаблона');
}

function text(
  value: string,
  t: number,
  y: number,
  height: number,
  max: number,
  width = 900,
  x = 540,
  weight = 900,
  entrance: Scene['entrance'] = 'lift',
  left = false,
) {
  if (!value) return null;
  const leading = weight === 900 ? 1 : 1.13;
  const { lines, size } = fit(value, width, height, max, weight, leading);
  return (
    <div
      style={box(x - width / 2, y, width, height, {
        ...Center,
        flexDirection: 'column',
        alignItems: left ? 'flex-start' : 'center',
        fontWeight: weight,
        letterSpacing: weight === 900 ? '-.055em' : '-.027em',
        fontSize: size,
        lineHeight: leading,
      })}
    >
      {lines.map((line, i) => {
        const p = ease(t - i * 0.065);
        return (
          <div key={i} style={{ clipPath: 'inset(-12% -15% -12% -15%)' }}>
            <div
              style={{
                whiteSpace: 'pre',
                opacity: p,
                transform:
                  entrance === 'slide'
                    ? 'translateX(' + (p - 1) * 160 + 'px)'
                    : entrance === 'unfold'
                      ? 'scale(' + (0.9 + 0.1 * p) + ')'
                      : transform((1 - p) * size * 1.18),
                clipPath: entrance === 'unfold' ? 'inset(-10% ' + 100 * (1 - p) + '% -10% -10%)' : undefined,
              }}
            >
              {line}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function marker(t: number, top: number, color = pink, ring = false) {
  return (
    <svg viewBox="0 0 900 400" style={box(90, top, 900, 400, { overflow: 'visible' })}>
      <path
        d={ring ? 'M765 53C-78 -54 -188 348 318 371C1015 426 1086 -17 477 33' : 'M106 31 Q450 -4 800 21'}
        fill="none"
        stroke={color}
        strokeLinecap="round"
        strokeWidth={18}
        pathLength={1}
        opacity={t > 0 ? 1 : 0}
        strokeDasharray={1}
        strokeDashoffset={1 - clamp(t / 0.48)}
      />
    </svg>
  );
}

const layers = (t: number, top: number) =>
  [orange, pink, lime].map((background, i) => (
    <div
      key={i}
      style={box(-40 - i * 55, top + 124 * i, 1240 + 115 * i, 1480, {
        background,
        borderRadius: 154,
        transformOrigin: '50% 15%',
        transform: transform(1290 * (1 - ease(t - 0.065 * i, 0.75)), -10 + i * 2 + 1.4 * Math.sin(2 * t + i)),
      })}
    />
  ));

function subject(s: Scene, t: number, y: number, size: number, opening = false) {
  const k = opening ? 1 : s.entrance === 'lift' ? pop(t) : 0.85 + 0.15 * ease(t);
  const x = !opening && s.entrance === 'slide' ? 1040 * (1 - ease(t, 0.62)) : 0;
  const tilt = -4 + Math.sin(2 * t) * 2;
  return (
    <div
      style={box(540 - size / 2, y - size / 2, size, size, {
        ...Center,
        transform: 'translateX(' + x + 'px) ' + transform(10 * Math.sin(3 * t), tilt, k),
        clipPath:
          !opening && s.entrance === 'unfold' ? 'circle(' + ease(t, 0.56) * 110 + '% at 50% 50%)' : undefined,
      })}
    >
      {s.collage?.length ? (
        s.collage.map((photo, i, photos) => {
          const primary = i === photos.length - 1;
          const pos = primary ? 0 : i === 0 ? -1 : 1;
          const width = size * (primary ? 0.89 : 0.72);
          const k = opening && primary ? 1 : pop(t - 0.14 * i);
          return (
            <Img
              key={photo}
              src={staticFile('photo-' + photo + '.png')}
              style={box(
                (size - width) / 2 + pos * size * 0.32,
                (size - width) / 2 + (primary ? 0.13 : -0.14) * size,
                width,
                width,
                {
                  objectFit: 'contain',
                  borderRadius: 45,
                  transform: transform(9 * Math.sin(2 * t + i), pos * 11, k),
                },
              )}
            />
          );
        })
      ) : s.photo ? (
        <Img
          src={staticFile('photo-' + s.photo + '.png')}
          style={{ width: '100%', height: '100%', objectFit: 'contain', borderRadius: 68 }}
        />
      ) : (
        <div
          style={{
            ...Center,
            width: '82%',
            height: '82%',
            background: white,
            border: '10px solid ' + ink,
            borderRadius: '26%',
            boxShadow: '14px 18px 0 ' + ink,
          }}
        >
          <Icon name={s.icon} color={ink} size={size * 0.51} weight={3} />
        </div>
      )}
      <svg style={box(size * 0.87, 0, 136, 142)} viewBox="0 0 145 150">
        <path
          d="M10 65L31 10M47 91L114 41M64 130L134 131"
          pathLength="1"
          strokeDasharray="1"
          strokeDashoffset={1 - ease(t - 0.3)}
          stroke={ink}
          strokeWidth={17}
          strokeLinecap="round"
        />
      </svg>
    </div>
  );
}

function list(s: Scene, t: number) {
  const slip = s.layout === 'receipt',
    bars = s.layout === 'bars',
    steps = s.layout === 'steps';
  const gap = s.labels.length === 3 ? 216 : 267;
  const height = gap * s.labels.length + 130;
  const y = 1198 - height / 2;
  const edge = Array.from({ length: 81 }, (_, i) => i * 1.25 + '% ' + (i % 2 ? 14 : 0) + 'px').join(',');
  return (
    <div
      style={box(88, y, 904, height, {
        transform: transform(
          s.entrance === 'unfold' ? 0 : (1 - ease(t)) * 1100,
          slip ? -2 + Math.sin(t * 2) * 0.75 : 0,
        ),
        clipPath: s.entrance === 'unfold' ? 'inset(0 0 ' + (1 - ease(t, 1)) * 100 + '% 0)' : undefined,
      })}
    >
      {slip && (
        <div
          style={box(0, 0, 904, height, {
            background: white,
            clipPath: 'polygon(' + edge + ',100% 100%,0 100%)',
          })}
        >
          <div
            style={box(250, height - 64, 404, 37, {
              background:
                'repeating-linear-gradient(90deg,#111 0 4px,transparent 4px 7px,#111 7px 14px,transparent 14px 20px)',
            })}
          />
        </div>
      )}
      {s.labels.map((label, i) => {
        const a = t - 0.25 - i * 0.39,
          p = ease(a);
        const color = [lime, pink, orange][i];
        return (
          <div
            key={i}
            style={box(26, 56 + i * gap, 852, gap - 26, {
              opacity: p,
              transform:
                s.entrance === 'slide'
                  ? 'translateX(' + (i % 2 ? 1 : -1) * (1 - p) * 290 + 'px)'
                  : transform(94 * (1 - p), steps ? (i % 2 ? 3 : -3) : 0),
              borderRadius: 38,
              color: steps && color === pink ? white : ink,
              background: steps ? color : slip ? (i === s.labels.length - 1 ? lime : white) : '#f6f6f6',
              borderTop: slip ? '4px dashed #aaa' : undefined,
            })}
          >
            {steps ? (
              <>
                {text(String(i + 1).padStart(2, '0'), a, 0, gap - 26, 84, 145, 106)}
                {text(label, a, 0, gap - 26, 72, 596, 510)}
              </>
            ) : (
              <>
                {s.thumbnails && (
                  <Img
                    src={staticFile('photo-' + (i + 1) + '.png')}
                    style={box(6, 12, 147, 147, {
                      objectFit: 'contain',
                      transform: transform(0, -5, pop(a)),
                    })}
                  />
                )}
                {text(label, a, 0, gap - 60, 54, s.thumbnails ? 310 : 420, s.thumbnails ? 316 : 248, 600)}
                {text(s.numbers[i], a, 0, gap - 60, 82, 320, 651)}
                {bars && (
                  <div style={box(42, gap - 95, 762, 36, { background: '#e5e5e5', borderRadius: 18 })}>
                    <div
                      style={box(0, 0, 762 * s.ratios[i] * ease(a, 0.72), 36, {
                        background: color,
                        borderRadius: 18,
                      })}
                    />
                  </div>
                )}
              </>
            )}
          </div>
        );
      })}
    </div>
  );
}

function outro(s: Scene, t: number) {
  const subscribe = s.subscribe || /подпиш|подписыва/i.test(s.title);
  return (
    <>
      {s.composition === 1 ? (
        <div
          style={box(-110, 1250, 1350, 900, {
            background: pink,
            transform: transform((1 - ease(t)) * 980, 6),
          })}
        />
      ) : s.composition === 2 ? (
        <div
          style={box(-85, -500, 1250, 1320, {
            borderRadius: '50%',
            background: lime,
            transform: transform(0, 0, pop(t)),
          })}
        />
      ) : (
        layers(t, 1260)
      )}
      {subject(s, t, 545, 565)}
      {text(s.title, t, 860, 330, 124)}
      <div
        style={box(148, 1316, 784, 182, {
          ...Center,
          background: t < 1.48 ? ink : white,
          color: t < 1.48 ? white : ink,
          borderRadius: 100,
          transform: transform(0, -4, pop(t - 0.28) * (1 - 0.08 * Math.exp(-((t - 1.48) ** 2) / 0.004))),
        })}
      >
        {subscribe ? (
          <span style={{ fontSize: 76, letterSpacing: '-.05em' }}>
            {t < 1.48 ? 'Подписаться' : 'Вы подписаны'}
          </span>
        ) : t < 1.48 ? (
          <Icon name="heart" size={100} color={pink} />
        ) : (
          <Icon name="check" size={100} color={ink} />
        )}
        <svg
          style={box(
            560 + 540 * (1 - ease(t - 0.79, 0.75)),
            97 + 450 * (1 - ease(t - 0.79, 0.75)) + 620 * ease(t - 1.94),
            135,
            150,
          )}
          viewBox="0 0 160 180"
        >
          <path
            d="M14 12L144 94L91 104L127 154L91 173L59 117L22 155Z"
            stroke={ink}
            strokeWidth={9}
            strokeLinejoin="round"
            fill={white}
          />
        </svg>
      </div>
    </>
  );
}

function header(s: Scene, t: number, flipped: boolean, bg: string) {
  const left = s.composition === 1 && !s.threshold;
  const top = flipped ? 968 : 184;
  const accent = bg === white ? s.accent || pink : bg === pink ? white : ink;
  const label = left ? 546 : 540;
  return (
    <>
      {left && <div style={box(100, top - 38, 330 * ease(t), 21, { background: accent })} />}
      {text(s.title, t, top, 346, left ? 154 : 149, 890, label, 900, s.entrance, left)}
      {!left &&
        (flipped ? (
          <div
            style={box(540 - 230 * ease(t - 0.13), top + 376, 460 * ease(t - 0.13), 17, {
              background: accent,
              borderRadius: 20,
            })}
          />
        ) : (
          marker(t + 0.03, top + 361, accent)
        ))}
      {text(s.detail, t - 0.13, top + 423, 186, 55, 880, label, 500, s.entrance, left)}
    </>
  );
}

// One square with one circular clip. Nothing is attached to the outline.
function circle(s: Scene, t: number) {
  const { x, y, radius: r, stroke } = s.circle || { x: 540, y: 1190, radius: 302, stroke: 28 };
  const size = 2 * r;
  const inner = (r - stroke) * 1.62;
  const enter = ease(t, 0.52);
  const drift = Math.sin(2 * t) * 3;
  const scale = s.entrance === 'unfold' ? 1 : 0.74 + 0.26 * enter;
  return (
    <div
      style={box(x - r, y - r, size, size, {
        ...Center,
        background: white,
        borderRadius: '50%',
        overflow: 'hidden',
        border: stroke + 'px solid ' + ink,
        opacity: enter,
        transform:
          'translateX(' + (s.entrance === 'slide' ? 310 * (1 - enter) : 0) + 'px) scale(' + scale + ')',
      })}
    >
      <div
        style={{
          ...Center,
          width: inner,
          height: inner,
          overflow: 'hidden',
          borderRadius: '50%',
          transform: transform(0, drift, 0.86 + 0.14 * pop(t - 0.15)),
        }}
      >
        {s.photo ? (
          <Img
            src={staticFile('photo-' + s.photo + '.png')}
            style={{ width: '100%', height: '100%', objectFit: 'contain' }}
          />
        ) : (
          <Icon name={s.icon === 'target' ? 'question' : s.icon} color={ink} size={inner * 0.74} weight={3} />
        )}
      </div>
    </div>
  );
}

function columns(s: Scene, t: number) {
  const w = 876 / s.labels.length;
  return (
    <div style={box(102, 849, 876, 682)}>
      {s.labels.map((label, i) => {
        const a = t - 0.16 - i * 0.19;
        const h = 454 * s.ratios[i] * ease(a, 0.79);
        return (
          <div key={i} style={box(i * w, 0, w, 682)}>
            <div
              style={box(20, 552 - h, w - 40, h, {
                background: [pink, lime, orange][i],
                borderRadius: '19px 19px 0 0',
              })}
            />
            {text(s.numbers[i], a, 456 - h, 91, 80, w - 18, w / 2)}
            {text(label, a, 582, 115, 49, w - 15, w / 2, 600)}
          </div>
        );
      })}
      <div style={box(0, 552, 876, 7, { background: ink })} />
    </div>
  );
}

function timeline(s: Scene, t: number) {
  const interval = s.labels.length === 3 ? 234 : 346;
  return (
    <div style={box(96, 884, 888, 720)}>
      <div
        style={box(89, 103, 10, interval * (s.labels.length - 1) * ease(t - 0.17, 1.26), { background: ink })}
      />
      {s.labels.map((label, i) => {
        const a = t - i * 0.39;
        return (
          <div key={i} style={box(0, interval * i, 888, 194)}>
            <div
              style={box(6, 9, 176, 176, {
                ...Center,
                borderRadius: '50%',
                background: [orange, lime, pink][i],
                color: i === 2 ? white : ink,
                fontSize: 95,
                fontWeight: 900,
                transform: transform(0, 0, pop(a)),
              })}
            >
              {i + 1}
            </div>
            {text(label, a, 0, 192, 88, 626, 545, 900, 'slide', true)}
          </div>
        );
      })}
    </div>
  );
}

function price(s: Scene, t: number, flip: boolean) {
  const variant = s.variant || 0;
  const y = flip ? 338 : 882;
  const a = ease(t - 0.12, 0.54);
  return (
    <>
      {variant === 0 && !flip && layers(t - 0.12, 1510)}
      <div
        style={box(0, y, 1080, 420, {
          transform:
            variant === 1
              ? 'translateX(' + (1 - a) * 1140 + 'px) rotate(-4deg)'
              : transform(0, variant === 2 ? 0 : -4, variant === 2 ? 1 : pop(t - 0.12)),
        })}
      >
        {variant === 1 && <div style={box(107, 30, 866, 344, { background: lime, borderRadius: 48 })} />}
        {variant === 2 && <div style={box(89, 265, 902 * a, 95, { background: orange })} />}
        {text(
          s.numbers[0],
          variant === 2 ? t - 0.1 : 1,
          0,
          400,
          variant === 2 ? 269 : 220,
          variant === 2 ? 864 : 678,
          540,
          900,
          variant === 2 ? 'unfold' : 'lift',
        )}
        {!variant && marker(t - 0.43, 0, pink, true)}
      </div>
      {text(s.labels[0] || '', t - 0.56, s.threshold ? y - 100 : y + 432, 110, 63)}
    </>
  );
}

function scene(s: Scene, t: number, i: number) {
  const intro = i === 0 ? t + 1 : t;
  const { layout, composition = 0 } = s;
  const flip = composition === 2 && ['hero', 'focus', 'question', 'stat'].includes(layout);
  const bg =
    layout === 'question'
      ? s.accent || lime
      : layout === 'receipt'
        ? composition === 1
          ? lime
          : orange
        : white;
  if (layout === 'cta') return outro(s, t);
  const main = layout === 'hero' || layout === 'focus';
  const area = flip ? 555 : 1200;
  const accent = s.accent || orange;
  return (
    <AbsoluteFill style={{ background: bg, color: bg === pink ? white : ink }}>
      {main && (
        <>
          {flip ? (
            <div
              style={box(-175, -490, 1430, 1380, {
                borderRadius: '50%',
                background: accent,
                transform: transform((ease(intro, 0.6) - 1) * 980),
              })}
            />
          ) : composition === 1 ? (
            <div
              style={box(-87, 896, 1290, 1200, {
                background: accent,
                transform: 'rotate(-7deg) translateX(' + (1 - ease(intro, 0.61)) * 1350 + 'px)',
              })}
            />
          ) : layout === 'hero' ? (
            layers(intro, 1040)
          ) : (
            <div
              style={box(0, 865, 1080, 1080, {
                background: accent,
                borderRadius: '50%',
                transform: transform(0, 0, pop(intro)),
              })}
            />
          )}
          {subject(s, t - 0.07, area, flip ? 543 : layout === 'hero' ? 660 : 595, i === 0)}
        </>
      )}
      {layout === 'stat' && price(s, intro, flip)}
      {header(s, intro, flip, bg)}
      {layout === 'question' && circle(s, intro)}
      {layout === 'bars' && s.columns
        ? columns(s, intro)
        : layout === 'steps' && s.timeline
          ? timeline(s, intro)
          : ['receipt', 'steps', 'bars'].includes(layout) && list(s, intro)}
    </AbsoluteFill>
  );
}

function transition(s: Scene, dt: number) {
  const amount = clamp(1 - Math.abs(dt) / 0.285);
  const accent = s.accent || lime;
  if (s.transition === 'iris')
    return (
      <AbsoluteFill style={{ background: accent, clipPath: 'circle(' + amount * 1170 + 'px at 50% 50%)' }} />
    );
  if (s.transition === 'shutter')
    return (
      <>
        {[orange, lime, pink].map((background, i) => (
          <div
            key={i}
            style={box(0, 639 * i, 1080, 645, {
              background,
              transform: 'translateX(' + (i % 2 === 0 ? 1 : -1) * dt * 5700 + 'px)',
            })}
          />
        ))}
      </>
    );
  if (s.transition === 'push')
    return (
      <div
        style={box(-160, -340, 1400, 2600, {
          background: ink,
          transform: 'translateX(' + -dt * 8100 + 'px) rotate(7deg)',
          borderRight: '64px solid ' + accent,
        })}
      />
    );
  return (
    <>
      {[lime, pink, orange].map((background, j) => (
        <div
          key={j}
          style={box(-380, -430, 1840, 2780, {
            background,
            borderRadius: 176,
            transform: transform(-(dt - 0.045 * (j - 1)) * 13000, -9),
          })}
        />
      ))}
    </>
  );
}

export const Editorial: React.FC<{ plan: EditorialPlan }> = ({ plan }) => {
  const f = useCurrentFrame();
  const i = plan.scenes.findIndex((s) => s.endFrame > f);
  const active = plan.scenes[i];
  const t = (f - active.startFrame) / plan.fps;
  const duration = (active.endFrame - active.startFrame) / plan.fps;
  const boundary = plan.scenes.find((s) =>
    (!plan.narrated || s.subscribe || s.transition) && s.startFrame > 0 && Math.abs(s.startFrame - f) < plan.fps * 0.32);
  // Reuse the coffee film's exact outro and iris. Fit the click inside short spoken calls.
  const design = plan.design;
  const styled = plan.narrated && design && design.template !== 'namo';
  const shot = styled ? <StyledScene s={active} t={t} index={i} duration={duration} design={design}/> :
    !plan.narrated ? scene(active, t, i)
    : active.subscribe ? outro(active, Math.max(t, 2.7 * t / duration))
    : narratedScene(active, t, i === 0);
  return (
    <AbsoluteFill
      style={{ background: white, fontFamily: 'Inter', color: ink, fontWeight: 900, overflow: 'hidden' }}
    >
      {plan.soundtrack === 'music' && <Audio src={staticFile('score.wav')} />}
      {shot}
      {design?.name && <PageLabel design={design}/>}
      {boundary && (styled ? <StyledTransition design={design} dt={(f-boundary.startFrame)/plan.fps}/> :
        transition(boundary, (f - boundary.startFrame) / plan.fps))}
    </AbsoluteFill>
  );
};
