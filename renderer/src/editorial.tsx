import React from 'react';
import { AbsoluteFill, Audio, Img, staticFile, useCurrentFrame } from 'remotion';
import '@fontsource/inter/900.css';
import { Icon } from './icons';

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
  collage?: number[];
  variant?: number;
  thumbnails?: boolean;
};
export type EditorialPlan = {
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
) {
  if (!value) return null;
  const leading = weight === 900 ? 1 : 1.13;
  const { lines, size } = fit(value, width, height, max, weight, leading);
  return (
    <div
      style={box(x - width / 2, y, width, height, {
        ...Center,
        flexDirection: 'column',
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
            <div style={{ whiteSpace: 'pre', opacity: p, transform: transform((1 - p) * size * 1.18) }}>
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
        transform: transform(
          1290 * (1 - ease(t - 0.065 * i, 0.75)),
          -10 + i * 2 + 1.4 * Math.sin(2 * t + i),
        ),
      })}
    />
  ));

function subject(s: Scene, t: number, y: number, size: number, opening = false) {
  const k = opening ? 1 : pop(t);
  const tilt = -4 + Math.sin(2 * t) * 2;
  return (
    <div
      style={box(540 - size / 2, y - size / 2, size, size, {
        ...Center,
        transform: transform(10 * Math.sin(3 * t), tilt, k),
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
        transform: transform((1 - ease(t)) * 1100, slip ? -2 + Math.sin(t * 2) * 0.75 : 0),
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
              transform: transform(94 * (1 - p), steps ? (i % 2 ? 3 : -3) : 0),
              borderRadius: 38,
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

function scene(s: Scene, t: number, i: number) {
  const first = i === 0;
  const intro = first ? t + 1 : t;
  const { layout } = s;
  const question = layout === 'question';
  const stat = layout === 'stat';
  const focus = layout === 'focus';
  const subscribe = /подпиш|подписыва/i.test(s.title);
  const bg = question ? lime : layout === 'receipt' ? orange : white;
  if (layout === 'cta')
    return (
      <>
        {layers(t, 1260)}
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
  return (
    <AbsoluteFill style={{ background: bg }}>
      {layout === 'hero' && layers(intro, 1040)}
      {focus && (
        <div
          style={box(0, 865, 1080, 1080, {
            borderRadius: '50%',
            background: orange,
            transform: transform(0, 0, pop(intro)),
          })}
        />
      )}
      {text(s.title, intro, 222, 318, 151)}
      {marker(t + 0.03, 558, question ? ink : pink)}
      {text(s.detail, t - 0.13, 626, 185, 54, 888, 540, 500)}
      {question && (
        <div
          style={box(215, 901, 580, 580, {
            ...Center,
            borderRadius: '100%',
            background: white,
            border: '40px solid ' + ink,
            transform: transform(10 * Math.sin(2 * t), -14 + 6 * Math.sin(t * 2), pop(intro)),
          })}
        >
          <div
            style={box(211, 509, 80, 320, {
              background: ink,
              borderRadius: 50,
              transform: 'rotate(-43deg)',
              transformOrigin: '50% 0',
            })}
          />
          {s.photo ? (
            <Img
              src={staticFile('photo-' + s.photo + '.png')}
              style={{ width: 438, height: 438, borderRadius: '50%', objectFit: 'contain' }}
            />
          ) : (
            <span style={{ fontSize: 456 }}>?</span>
          )}
        </div>
      )}
      {stat && (
        <>
          {s.variant === 1 ? (
            <div
              style={box(0, 1450, 1080, 500, {
                background: pink,
                transform: transform(575 * (1 - ease(t)), -7, 1.25),
              })}
            />
          ) : (
            layers(t - 0.1, 1490)
          )}
          <div style={box(0, 904, 1080, 406, { transform: transform(0, -4, pop(intro - 0.17)) })}>
            {s.variant === 1 && (
              <div style={box(128, 46, 824, 316, { background: lime, borderRadius: 62 })} />
            )}
            {s.variant === 2 && (
              <div
                style={box(120, 211, 840, 122, {
                  background: orange,
                  transformOrigin: 'left',
                  transform: 'scaleX(' + ease(t - 0.49) + ')',
                })}
              />
            )}
            {text(s.numbers[0], 1, 0, 400, 227, 658)}
            {!s.variant && marker(t - 0.56, 0, pink, true)}
          </div>
          {text(s.labels[0] || '', t - 0.65, 1312, 122, 64)}
        </>
      )}
      {(focus || layout === 'hero') && subject(s, t - 0.1, 1210, focus ? 600 : 714, first)}
      {['receipt', 'steps', 'bars'].includes(layout) && list(s, t)}
    </AbsoluteFill>
  );
}

export const Editorial: React.FC<{ plan: EditorialPlan }> = ({ plan }) => {
  const f = useCurrentFrame();
  const i = plan.scenes.findIndex((s) => s.endFrame > f);
  const active = plan.scenes[i];
  const boundary = plan.scenes.find(
    (s) => s.startFrame > 0 && Math.abs(s.startFrame - f) < plan.fps * 0.32,
  );
  return (
    <AbsoluteFill
      style={{ background: white, fontFamily: 'Inter', color: ink, fontWeight: 900, overflow: 'hidden' }}
    >
      {plan.soundtrack === 'music' && <Audio src={staticFile('score.wav')} />}
      {scene(active, (f - active.startFrame) / plan.fps, i)}
      {boundary &&
        [lime, pink, orange].map((background, j) => (
          <div
            key={j}
            style={box(-380, -430, 1840, 2780, {
              background,
              borderRadius: 176,
              transform: transform(-((f - boundary.startFrame) / plan.fps - 0.045 * (j - 1)) * 13000, -9),
            })}
          />
        ))}
    </AbsoluteFill>
  );
};
