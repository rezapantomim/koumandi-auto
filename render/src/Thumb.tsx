import React, { useLayoutEffect, useRef, useState } from 'react';
import { AbsoluteFill, Img, OffthreadVideo, continueRender, delayRender, staticFile } from 'remotion';
import { loadFont } from '@remotion/google-fonts/Lalezar';
import type { Props } from './types';

const { fontFamily: LALEZAR, waitUntilDone } = loadFont('normal', { weights: ['400'], subsets: ['arabic', 'latin'] });

type Hero = { src: string; x: number; y: number; zoom: number; flip?: boolean };
type Thumb = { heroes: Hero[]; arrow?: { x: number; y: number; from?: 'left' | 'right' } | null; text?: 'top' | 'bottom' };

const grade = 'saturate(1.35) contrast(1.14) brightness(1.13)';

const Photo: React.FC<{ h: Hero }> = ({ h }) => (
  <Img src={staticFile(h.src)} style={{ width: '100%', height: '100%', objectFit: 'cover', objectPosition: `${h.x}% ${h.y}%`,
    transformOrigin: `${h.x}% ${h.y}%`, transform: `scale(${h.zoom})${h.flip ? ' scaleX(-1)' : ''}`, filter: grade }} />
);

/** One headline line, as large as the width allows. A stroke layer lies under the fill: Persian letters stay joined and clean. */
const Headline: React.FC<{ text: string; hl: string; at: 'top' | 'bottom' }> = ({ text, hl, at }) => {
  const ref = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState(100);
  const [handle] = useState(() => delayRender('fit headline'));
  useLayoutEffect(() => {
    waitUntilDone().then(() => document.fonts.ready).then(() => {
      const w = ref.current?.scrollWidth || 1;
      setSize(Math.min(225, (100 * 1190) / w));
      requestAnimationFrame(() => continueRender(handle));
    });
  }, [handle]);
  const words = text.split(' ');
  const line = (stroke: boolean) => words.map((w, i) => (
    <span key={i} style={{ color: stroke ? '#000' : hl && hl.split(' ').includes(w) ? '#fff' : '#FFD60A' }}>{w}{i < words.length - 1 ? ' ' : ''}</span>
  ));
  const base: React.CSSProperties = { fontFamily: LALEZAR, fontSize: size, lineHeight: 1.25, whiteSpace: 'nowrap', direction: 'rtl' };
  return (
    <div style={{ position: 'absolute', left: 0, right: 0, [at]: at === 'top' ? -6 : 52, display: 'flex', justifyContent: 'center' }}>
      <div style={{ position: 'relative' }}>
        <div style={{ ...base, position: 'absolute', inset: 0, WebkitTextStroke: `${size * 0.2}px #000`, filter: 'drop-shadow(0 10px 14px #000c)' }}>{line(true)}</div>
        <div ref={ref} style={{ ...base, position: 'relative' }}>{line(false)}</div>
      </div>
    </div>
  );
};

/** Red arrow whose tip is at x/y (percent of the frame). */
const Arrow: React.FC<{ x: number; y: number; from?: 'left' | 'right' }> = ({ x, y, from = 'right' }) => (
  <svg viewBox="0 0 300 200" style={{ position: 'absolute', width: 300, height: 200, left: `${x}%`, top: `${y}%`, transformOrigin: '0 0',
    transform: `${from === 'left' ? 'scaleX(-1) ' : ''}translate(-12px,-150px)`, filter: 'drop-shadow(0 8px 10px #000a)' }}>
    <path d="M285 20 C 210 20, 130 60, 84 112 L 112 138 L 12 150 L 34 52 L 58 82 C 110 26, 200 -6, 285 20 Z" fill="#FF1E1E" stroke="#fff" strokeWidth={9} strokeLinejoin="round" />
  </svg>
);

/** 1280x720 thumbnail: ONE huge subject (or two halves that contradict each other) and one short headline, nothing else.
 *  Chosen from the breakout videos of the niche, 2026-12-25 (see docs/THUMBNAILS.md). */
export const Thumb: React.FC<Props> = (p) => {
  const t: Thumb | undefined = (p as any).thumb;
  const heroes = t?.heroes?.length ? t.heroes : p.thumbImg ? [{ src: p.thumbImg, x: 50, y: 50, zoom: 1.05 }] : [];
  const at = t?.text || 'top';
  return (
    <AbsoluteFill style={{ background: '#05070d', overflow: 'hidden' }}>
      {!heroes.length && p.thumbClip ? (
        <OffthreadVideo src={staticFile(p.thumbClip)} muted style={{ width: '100%', height: '100%', objectFit: 'cover', filter: grade }} />
      ) : null}
      {heroes.length === 1 ? <AbsoluteFill style={{ overflow: 'hidden' }}><Photo h={heroes[0]} /></AbsoluteFill> : null}
      {heroes.length === 2 ? heroes.map((h, i) => (
        <div key={i} style={{ position: 'absolute', top: 0, bottom: 0, width: '50%', [i === 0 ? 'right' : 'left']: 0, overflow: 'hidden' }}><Photo h={h} /></div>
      )) : null}
      {heroes.length === 2 ? <div style={{ position: 'absolute', left: 634, top: 0, bottom: 0, width: 12, background: '#fff', boxShadow: '0 0 30px #000' }} /> : null}
      <AbsoluteFill style={{ background: 'radial-gradient(ellipse at 50% 58%, #0000 55%, #0008 100%)' }} />
      <AbsoluteFill style={{ background: `linear-gradient(${at === 'top' ? 180 : 0}deg, #000d 0%, #0007 24%, #0000 42%)` }} />
      {t?.arrow ? <Arrow {...t.arrow} /> : null}
      <Headline text={p.thumbText} hl={p.thumbHighlight || ''} at={at} />
    </AbsoluteFill>
  );
};
