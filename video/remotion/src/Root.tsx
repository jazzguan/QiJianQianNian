import React from 'react';
import {Composition} from 'remotion';
import {Main} from './Main';
import {Brand} from './shots/Brand';
import {FontGate} from './FontGate';
import {db} from './beats';

// 0.9x 音乐全长 176.13s → 5284 帧 @30fps
export const FPS = 30;
export const DURATION = 5284;

export const Root: React.FC = () => {
  return (
    <>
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