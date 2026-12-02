import React from 'react';
import katex from 'katex';
import 'katex/dist/katex.min.css';
import { AbsoluteFill, Audio, Easing, interpolate, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';

// The scene language (see KIT.md): written by the model, checked by Python, drawn here. Nothing here runs
// model code: every element is one of the kinds below, and every string is shown as text or typeset maths.
export type El = {
  id: string;
  kind: string;
  t: number; // when it appears (seconds), resolved by Python from the narration
  tEnd?: number | null; // when it goes
  [key: string]: unknown;
};
export type SceneData = { title: string; seconds: number; audio: string; words: [string, number, number][]; elements: El[] };
export type Theme = { primary: string; accent: string };

const INK = '#2b2f36';
const STAGE = { x0: 60, y0: 190, x1: 1860, y1: 950 };

const mix = (a: string, b: string, k: number) => {
  const pa = [1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16));
  const pb = [1, 3, 5].map((i) => parseInt(b.slice(i, i + 2), 16));
  return '#' + pa.map((v, i) => Math.round(v + (pb[i] - v) * k).toString(16).padStart(2, '0')).join('');
};
export const palette = (theme: Theme) => ({
  primary: theme.primary,
  accent: theme.accent,
  ink: INK,
  soft: mix(theme.accent, '#ffffff', 0.55),
  faint: mix(theme.primary, '#ffffff', 0.9),
});
type Pal = ReturnType<typeof palette>;
const colour = (pal: Pal, style: unknown) => (pal as Record<string, string>)[String(style)] ?? pal.primary;

const TeX: React.FC<{ tex: string; size: number; color: string; style?: React.CSSProperties; className?: string }> = ({
  tex, size, color, style, className = 'lbl',
}) => (
  <span className={className} style={{ fontSize: size, color, whiteSpace: 'nowrap', ...style }}
        dangerouslySetInnerHTML={{ __html: katex.renderToString(tex, { throwOnError: false, trust: false }) }} />
);

const num = (v: unknown, d = 0) => (typeof v === 'number' && Number.isFinite(v) ? v : d);
const pts = (v: unknown): [number, number][] => (Array.isArray(v) ? (v as [number, number][]).filter((p) => Array.isArray(p) && p.length === 2) : []);

/** Where an element is, for arrows, highlights and movers. */
const centre = (el: El): [number, number] => {
  if (el.kind === 'box') return [num(el.x) + num(el.w) / 2, num(el.y) + num(el.h) / 2];
  if (el.kind === 'wire' || el.kind === 'line') return pts(el.points)[0] ?? [0, 0];
  return [num(el.x), num(el.y)];
};

/** An arrow end on the border of a node or a box, not at its centre. */
const edge = (el: El | undefined, p: [number, number], towards: [number, number]): [number, number] => {
  if (!el) return p;
  const [dx, dy] = [towards[0] - p[0], towards[1] - p[1]];
  const len = Math.hypot(dx, dy) || 1;
  if (el.kind === 'node') {
    const r = num(el.r, 40) + 8;
    return [p[0] + (dx / len) * r, p[1] + (dy / len) * r];
  }
  if (el.kind === 'box') {
    const hw = num(el.w) / 2 + 8;
    const hh = num(el.h) / 2 + 8;
    const k = Math.min(Math.abs(dx) > 0 ? hw / Math.abs(dx) : Infinity, Math.abs(dy) > 0 ? hh / Math.abs(dy) : Infinity);
    return [p[0] + dx * k, p[1] + dy * k];
  }
  return [p[0] + (dx / len) * 30, p[1] + (dy / len) * 30];
};

const resistorPath = ([x0, y0]: [number, number], [x1, y1]: [number, number]) => {
  const n = 6;
  let d = `M ${x0} ${y0}`;
  for (let i = 1; i < 2 * n; i++) {
    const f = i / (2 * n);
    const off = i % 2 ? -16 : 16;
    const x = x0 + (x1 - x0) * f + (x0 === x1 ? off : 0);
    const y = y0 + (y1 - y0) * f + (y0 === y1 ? off : 0);
    d += ` L ${x} ${y}`;
  }
  return d + ` L ${x1} ${y1}`;
};

const wave = (kind: string, x: number) => {
  const s = Math.sin(x);
  if (kind === 'square') return Math.sign(s) || 1;
  if (kind === 'triangle') return (2 / Math.PI) * Math.asin(s);
  if (kind === 'step') return x > Math.PI / 2 ? 1 : 0;
  if (kind === 'ramp') return Math.min(1, Math.max(0, (x - Math.PI / 2) / (3 * Math.PI)));
  return s;
};

/** One element: its shape (SVG) and its words (HTML), appearing at `t` and drawn over `draw` seconds. */
const Element: React.FC<{ el: El; byId: Map<string, El>; pal: Pal; time: number }> = ({ el, byId, pal, time }) => {
  const show = interpolate(time, [el.t, el.t + 0.45], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
    * (el.tEnd != null ? interpolate(time, [el.tEnd, el.tEnd + 0.35], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }) : 1);
  const draw = interpolate(time, [el.t, el.t + 1.1], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.inOut(Easing.cubic) });
  if (show <= 0) return null;
  const c = colour(pal, el.style);
  const svg = (children: React.ReactNode) => (
    <svg width={1920} height={1080} style={{ position: 'absolute', inset: 0, opacity: show, overflow: 'visible' }}>{children}</svg>
  );
  const dash = { pathLength: 1, strokeDasharray: 1, strokeDashoffset: 1 - draw };
  switch (el.kind) {
    case 'node': {
      const r = num(el.r, 40);
      const filled = el.filled === true;
      return (
        <>
          {svg(<circle cx={num(el.x)} cy={num(el.y)} r={r * (0.85 + 0.15 * show)} fill={filled ? c : 'white'} stroke={c} strokeWidth={5} />)}
          <div style={{ position: 'absolute', left: num(el.x) - r, top: num(el.y) - r, width: 2 * r, height: 2 * r, display: 'grid',
                        placeItems: 'center', opacity: show, fontSize: Math.max(18, Math.min(34, r * 0.7)), fontWeight: 700,
                        color: filled ? 'white' : c, textAlign: 'center' }}>{String(el.label ?? '')}</div>
        </>
      );
    }
    case 'box': {
      const [x, y, w, h] = [num(el.x), num(el.y), num(el.w, 300), num(el.h, 120)];
      const strong = el.strong === true; // the idea in the middle of a map: filled, white text
      return (
        <div style={{ position: 'absolute', left: x, top: y + 20 * (1 - show), width: w, height: h, opacity: show, borderRadius: 22,
                      background: strong ? c : pal.faint, borderTop: `10px solid ${c}`, padding: '14px 20px', boxSizing: 'border-box',
                      overflow: 'hidden', display: strong ? 'grid' : undefined, placeItems: strong ? 'center' : undefined,
                      textAlign: strong ? 'center' : undefined }}>
          {/* lbl: box text is in the overlap check's text layer, so a line crossing it is caught. */}
          <div className="lbl" style={{ fontSize: num(el.titleSize, 32), fontWeight: 700, color: strong ? 'white' : c, lineHeight: 1.25 }}>{String(el.title ?? '')}</div>
          {el.body ? <div className="lbl" style={{ fontSize: num(el.bodySize, 25), color: INK, marginTop: 8, lineHeight: 1.3 }}>{String(el.body)}</div> : null}
        </div>
      );
    }
    case 'pillar': {
      // A step of a staircase: a column that grows up from the floor to the bottom of its box.
      const [x, y, w, floor] = [num(el.x), num(el.y), num(el.w, 200), num(el.floor, 1020)];
      const top = floor - (floor - y) * draw;
      return svg(<rect x={x + 10} y={top} width={Math.max(0, w - 20)} height={Math.max(0, floor - top)} rx={10} fill={c} opacity={0.35} />);
    }
    case 'text':
      return (
        <div className="lbl" style={{ position: 'absolute', left: num(el.x), top: num(el.y), opacity: show, fontSize: num(el.size, 32),
                                      color: c, fontWeight: 600, whiteSpace: 'nowrap',
                                      transform: el.align === 'center' ? 'translateX(-50%)' : undefined }}>{String(el.text ?? '')}</div>
      );
    case 'tex':
    case 'calc':
      return <TeX tex={String(el.kind === 'calc' ? el.texDone ?? '' : el.tex ?? '')} size={num(el.size, 40)} color={c}
                  style={{ position: 'absolute', left: num(el.x), top: num(el.y), opacity: show }} />;
    case 'arrow': {
      const a = typeof el.from === 'string' ? byId.get(el.from) : undefined;
      const b = typeof el.to === 'string' ? byId.get(el.to) : undefined;
      const pa = a ? centre(a) : (pts([el.from])[0] ?? [0, 0]);
      const pb = b ? centre(b) : (pts([el.to])[0] ?? [0, 0]);
      const s = edge(a, pa, pb);
      const e = edge(b, pb, pa);
      const ang = Math.atan2(e[1] - s[1], e[0] - s[0]);
      const head = `${e[0]},${e[1]} ${e[0] - 22 * Math.cos(ang - 0.45)},${e[1] - 22 * Math.sin(ang - 0.45)} ${e[0] - 22 * Math.cos(ang + 0.45)},${e[1] - 22 * Math.sin(ang + 0.45)}`;
      return (
        <>
          {svg(<>
            <line x1={s[0]} y1={s[1]} x2={e[0]} y2={e[1]} stroke={c} strokeWidth={5} strokeDasharray={el.dashed ? '12 10' : undefined}
                  {...(el.dashed ? {} : dash)} />
            {draw > 0.95 && <polygon points={head} fill={c} />}
          </>)}
          {el.label ? <div className="lbl" style={{ position: 'absolute', left: (s[0] + e[0]) / 2, top: (s[1] + e[1]) / 2 - 44, opacity: show,
                                                    transform: 'translateX(-50%)', fontSize: 26, fontWeight: 700, color: c, whiteSpace: 'nowrap' }}>{String(el.label)}</div> : null}
        </>
      );
    }
    case 'line':
    case 'wire': {
      const p = pts(el.points);
      return svg(<path d={p.map((q, i) => `${i ? 'L' : 'M'} ${q[0]} ${q[1]}`).join(' ')} fill="none"
                       stroke={el.kind === 'wire' ? INK : c} strokeWidth={num(el.width, 4)} strokeLinejoin="round" {...dash} />);
    }
    case 'highlight': {
      const target = byId.get(String(el.target));
      if (!target) return null;
      const pulse = 1 + 0.06 * Math.sin(time * 6);
      if (target.kind === 'box') {
        const pad = 12 * pulse;
        return svg(<rect x={num(target.x) - pad} y={num(target.y) - pad} width={num(target.w) + 2 * pad} height={num(target.h) + 2 * pad}
                         rx={28} fill="none" stroke={c} strokeWidth={6} />);
      }
      const [x, y] = centre(target);
      return svg(<circle cx={x} cy={y} r={(num(target.r, 40) + 16) * pulse} fill="none" stroke={c} strokeWidth={6} />);
    }
    case 'mover': {
      const path: [number, number][] = Array.isArray(el.along)
        ? (el.along as string[]).map((id) => byId.get(id)).filter(Boolean).map((e) => centre(e as El))
        : pts(el.path);
      if (path.length < 2) return null;
      const per = num(el.per, 0.9);
      const raw = Math.max(0, time - el.t) / per;
      const k = el.loop ? raw % (path.length - 1) : raw;
      const i = Math.min(path.length - 2, Math.floor(k));
      const f = Math.min(1, k - i);
      const x = path[i][0] + (path[i + 1][0] - path[i][0]) * f;
      const y = path[i][1] + (path[i + 1][1] - path[i][1]) * f;
      const visited = path.slice(0, Math.min(path.length, Math.floor(k) + 1));
      return svg(<>
        {el.trail === false ? null : <path d={visited.concat([[x, y]]).map((q, j) => `${j ? 'L' : 'M'} ${q[0]} ${q[1]}`).join(' ')} fill="none"
              stroke={c} strokeWidth={6} strokeDasharray="4 12" strokeLinecap="round" />}
        <circle cx={x} cy={y} r={16} fill={c} />
      </>);
    }
    case 'bars': {
      const items = Array.isArray(el.items) ? (el.items as { label: string; value: number }[]) : [];
      const [x, y, w, h] = [num(el.x), num(el.y), num(el.w, 900), num(el.h, 400)];
      const top = Math.max(...items.map((i) => num(i.value)), 1e-9);
      const row = h / Math.max(1, items.length);
      return (
        <>
          {svg(items.map((it, i) => (
            <rect key={i} x={x + 260} y={y + i * row + row * 0.2} height={row * 0.55}
                  width={Math.max(4, (w - 380) * (num(it.value) / top) * draw)} rx={8} fill={i % 2 ? pal.primary : pal.accent} />
          )))}
          {items.map((it, i) => (
            <div key={i} className="lbl" style={{ position: 'absolute', left: x, top: y + i * row + row * 0.2, width: 240, textAlign: 'right',
                                                  fontSize: 26, fontWeight: 700, color: INK, opacity: show }}>{String(it.label)}</div>
          ))}
        </>
      );
    }
    case 'resistor':
    case 'capacitor': {
      const [a, b] = [pts([el.from])[0] ?? [0, 0], pts([el.to])[0] ?? [0, 0]];
      const horizontal = a[1] === b[1];
      const mid: [number, number] = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      const body = el.kind === 'resistor'
        ? <path d={resistorPath(a, b)} fill="none" stroke={INK} strokeWidth={4} {...dash} />
        : <>
            <path d={horizontal ? `M ${a[0]} ${a[1]} L ${mid[0] - 8} ${mid[1]} M ${mid[0] + 8} ${mid[1]} L ${b[0]} ${b[1]}`
                                : `M ${a[0]} ${a[1]} L ${mid[0]} ${mid[1] - 8} M ${mid[0]} ${mid[1] + 8} L ${b[0]} ${b[1]}`}
                  stroke={INK} strokeWidth={4} fill="none" />
            {horizontal
              ? <><line x1={mid[0] - 8} y1={mid[1] - 26} x2={mid[0] - 8} y2={mid[1] + 26} stroke={INK} strokeWidth={6} />
                  <line x1={mid[0] + 8} y1={mid[1] - 26} x2={mid[0] + 8} y2={mid[1] + 26} stroke={INK} strokeWidth={6} /></>
              : <><line x1={mid[0] - 26} y1={mid[1] - 8} x2={mid[0] + 26} y2={mid[1] - 8} stroke={INK} strokeWidth={6} />
                  <line x1={mid[0] - 26} y1={mid[1] + 8} x2={mid[0] + 26} y2={mid[1] + 8} stroke={INK} strokeWidth={6} /></>}
          </>;
      return (
        <>
          {svg(body)}
          {el.label ? <TeX tex={String(el.label)} size={32} color={pal.primary}
                           style={{ position: 'absolute', left: horizontal ? mid[0] : mid[0] + 40,
                                    top: horizontal ? (el.labelBelow ? mid[1] + 26 : mid[1] - 76) : mid[1] - 22,
                                    transform: horizontal ? 'translateX(-50%)' : undefined, opacity: show }} /> : null}
        </>
      );
    }
    case 'opamp': {
      const [x, y] = [num(el.x), num(el.y)];
      return (
        <>
          {svg(<polygon points={`${x - 115},${y - 115} ${x - 115},${y + 115} ${x + 115},${y}`} fill={pal.faint} stroke={pal.primary} strokeWidth={5} />)}
          <div style={{ position: 'absolute', left: x - 100, top: y - 80, fontSize: 40, fontWeight: 700, color: pal.primary, opacity: show }}>−</div>
          <div style={{ position: 'absolute', left: x - 100, top: y + 28, fontSize: 40, fontWeight: 700, color: pal.primary, opacity: show }}>+</div>
        </>
      );
    }
    case 'bjt': {
      const [x, y] = [num(el.x), num(el.y)];
      return svg(
        <g stroke={INK} strokeWidth={5} strokeLinecap="round" strokeLinejoin="round">
          <circle cx={x} cy={y} r={54} fill={pal.faint} stroke={pal.primary} strokeWidth={4} />
          <line x1={x - 20} y1={y - 30} x2={x - 20} y2={y + 30} strokeWidth={6} />
          <line x1={x - 54} y1={y} x2={x - 20} y2={y} />
          <line x1={x - 20} y1={y - 14} x2={x + 26} y2={y - 44} />
          <line x1={x - 20} y1={y + 14} x2={x + 26} y2={y + 44} />
          <polygon points={`${x + 24},${y + 43} ${x + 4},${y + 39} ${x + 14},${y + 24}`} fill={pal.primary} stroke="none" />
        </g>,
      );
    }
    case 'ground': {
      const [x, y] = [num(el.x), num(el.y)];
      return svg(<g stroke={INK} strokeWidth={4}>
        <line x1={x - 26} y1={y} x2={x + 26} y2={y} /><line x1={x - 16} y1={y + 9} x2={x + 16} y2={y + 9} />
        <line x1={x - 7} y1={y + 18} x2={x + 7} y2={y + 18} /></g>);
    }
    case 'source': {
      const [x, y] = [num(el.x), num(el.y)];
      return (
        <>
          {svg(<>
            <circle cx={x} cy={y} r={28} fill="white" stroke={INK} strokeWidth={4} />
            <path d={`M ${x - 16} ${y} Q ${x - 8} ${y - 16} ${x} ${y} T ${x + 16} ${y}`} fill="none" stroke={pal.accent} strokeWidth={4} />
          </>)}
          {el.label ? <TeX tex={String(el.label)} size={36} color={pal.accent}
                           style={{ position: 'absolute', left: x - 90, top: y - 22, opacity: show }} /> : null}
        </>
      );
    }
    case 'scope': {
      const [x, y, w, h] = [num(el.x), num(el.y), num(el.w, 900), num(el.h, 320)];
      const traces = Array.isArray(el.traces) ? (el.traces as { label: string; wave: string; gainValue?: number; invert?: boolean; color?: string }[]) : [];
      const biggest = Math.max(...traces.map((tr) => Math.abs(num(tr.gainValue, 1))), 1e-9);
      const band = 64;
      const mid = y + band + (h - band) / 2;
      const half = (h - band) / 2 - 18;
      const progress = interpolate(time, [el.t, el.t + 3.5], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
      return (
        <>
          {svg(<>
            <rect x={x} y={y} width={w} height={h} rx={18} fill="#fbfbfd" stroke={pal.faint} strokeWidth={3} />
            {Array.from({ length: 9 }).map((_, i) => <line key={i} x1={x + 30 + ((w - 60) * i) / 8} y1={y + band} x2={x + 30 + ((w - 60) * i) / 8}
                                                         y2={y + h - 14} stroke="#eceef3" strokeWidth={2} />)}
            <line x1={x + 30} y1={mid} x2={x + w - 30} y2={mid} stroke="#c9ccd6" strokeWidth={2} />
            {traces.map((tr, k) => {
              const amp = Math.abs(num(tr.gainValue, 1)) / biggest;
              const d = Array.from({ length: 301 }).map((_, i) => {
                const px = x + 30 + ((w - 60) * i) / 300;
                const py = mid - (tr.invert ? -1 : 1) * amp * wave(tr.wave, (4 * Math.PI * i) / 300) * half;
                return `${i ? 'L' : 'M'} ${px.toFixed(1)} ${py.toFixed(1)}`;
              }).join(' ');
              return <path key={k} d={d} fill="none" stroke={tr.color ? colour(pal, tr.color) : k === 0 ? pal.accent : pal.primary} strokeWidth={6} strokeLinejoin="round"
                           pathLength={1} strokeDasharray={1} strokeDashoffset={1 - progress} />;
            })}
          </>)}
          {traces.map((tr, k) => (
            <TeX key={k} tex={String(tr.label ?? '')} size={36} color={tr.color ? colour(pal, tr.color) : k === 0 ? pal.accent : pal.primary}
                 style={{ position: 'absolute', left: x + 24 + k * 140, top: y + 10, opacity: show }} />
          ))}
        </>
      );
    }
    default:
      return null;
  }
};

const LAYER_CSS: Record<string, string> = {
  labels: '.root * { visibility: hidden !important; } .root .lbl, .root .lbl * { visibility: visible !important; }',
  drawing: '.root .lbl, .root .lbl * { visibility: hidden !important; } .root .chrome { visibility: hidden !important; }',
  all: '',
};

/** One scene: the title, its elements over time, the subtitle, its voice. */
export const SceneView: React.FC<{ scene: SceneData; theme: Theme; layer?: string; atTime?: number | null; bare?: boolean }> = ({
  scene, theme, layer = 'all', atTime = null, bare = false,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const time = atTime ?? frame / fps;
  const pal = palette(theme);
  const byId = new Map(scene.elements.map((e) => [e.id, e]));
  const index = scene.words.findIndex(([, s, e]) => time >= s && time < e + 0.2);
  const group = index < 0 ? null : Math.floor(index / 7);
  const line = group === null ? '' : scene.words.slice(group * 7, group * 7 + 7).map((w) => w[0]).join(' ');
  return (
    <AbsoluteFill className="root" style={{ background: 'white', fontFamily: 'Segoe UI, sans-serif' }}>
      <style>{LAYER_CSS[layer] ?? ''}</style>
      {/* A slide's explanation is bare: no voice, no badge, no title (the slide shows its own). */}
      {!bare && layer === 'all' && atTime === null && scene.audio ? <Audio src={staticFile(scene.audio)} /> : null}
      {!bare && <div className="chrome" style={{ position: 'absolute', left: 42, top: 33, padding: '8px 26px', borderRadius: 22, background: pal.primary,
                                       color: 'white', fontWeight: 700, fontSize: 22 }}>CHAPTER 01</div>}
      {!bare && <div className="chrome lbl" style={{ position: 'absolute', top: 100, left: 0, right: 0, textAlign: 'center', fontSize: 52, fontWeight: 700,
                                            color: pal.primary }}>{scene.title}</div>}
      {scene.elements.map((el) => <Element key={el.id} el={el} byId={byId} pal={pal} time={time} />)}
      {line && layer === 'all' && !bare ? (
        <div style={{ position: 'absolute', bottom: 40, left: 0, right: 0, display: 'flex', justifyContent: 'center' }}>
          <div style={{ background: pal.primary, color: 'white', fontSize: 32, padding: '10px 26px', borderRadius: 18 }}>{line}</div>
        </div>
      ) : null}
    </AbsoluteFill>
  );
};

export { STAGE };
