import React from 'react';
import {Composition} from 'remotion';
import {Main} from './Main';
import {Brand} from './shots/Brand';
import {FontGate} from './FontGate';
import {Film} from './v6/Film';
import {FilmV8} from './v8/Film';
import {FilmV7} from './v7/Film';

// 0.9x 音乐全长 176.13s → 5284 帧 @30fps
import {FPS} from './beats';
export {FPS};
export const DURATION = 5284;

export const Root: React.FC = () => {
  return (
    <>
      <Composition id="FilmV8" component={FilmV8} durationInFrames={DURATION} fps={FPS} width={1920} height={1080} />
      <Composition id="FilmV7" component={FilmV7} durationInFrames={DURATION} fps={FPS} width={1920} height={1080} />
      <Composition id="FilmV6" component={Film} durationInFrames={DURATION} fps={FPS} width={1920} height={1080} />
      <Composition
        id="Main"
        component={Main}
        durationInFrames={DURATION}
        fps={FPS}
        width={1920}
        height={1080}
      />
      <Composition
        id="BrandTest"
        component={() => (
          <FontGate>
            <Brand />
          </FontGate>
        )}
        durationInFrames={200}
        fps={FPS}
        width={1920}
        height={1080}
      />
    </>
  );
};