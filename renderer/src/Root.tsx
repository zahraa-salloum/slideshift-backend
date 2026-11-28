import React from 'react';
import { Composition } from 'remotion';
import { SceneData, SceneView, Theme } from './Kit';

const FPS = 30;
type Props = { theme: Theme; scene: SceneData; layer: string; atTime: number | null };
const empty: Props = {
  theme: { primary: '#12355B', accent: '#F2A541' },
  scene: { title: '', seconds: 1, audio: '', words: [], elements: [] },
  layer: 'all',
  atTime: null,
};

/** One explanation scene for a slide: silent, no title (the slide has its own), looping as a GIF. */
const Explain: React.FC<Props> = ({ theme, scene, layer, atTime }) => (
  <SceneView scene={scene} theme={theme} layer={layer} atTime={atTime} bare />
);

export const Root: React.FC = () => (
  <Composition id="Explain" component={Explain} fps={FPS} width={1920} height={1080} defaultProps={empty}
               durationInFrames={1}
               calculateMetadata={({ props }) => ({ durationInFrames: Math.max(1, Math.ceil(props.scene.seconds * FPS)) })} />
);
