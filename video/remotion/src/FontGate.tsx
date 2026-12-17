import React, {useEffect, useState} from 'react';
import {continueRender, delayRender, staticFile} from 'remotion';

const handle = delayRender('Loading fonts');
let loaded = false;

const load = async () => {
  try {
    const serif = new FontFace('Noto Serif SC', `url(${staticFile('fonts/NotoSerifSC.ttf')})`, {
      weight: '100 900',
    });
    const sans = new FontFace('Noto Sans SC', `url(${staticFile('fonts/NotoSansSC.ttf')})`, {
      weight: '100 900',
    });
    const [s, n] = await Promise.all([serif.load(), sans.load()]);
    (document.fonts as FontFaceSet & {add(font: FontFace): void}).add(s);
    (document.fonts as FontFaceSet & {add(font: FontFace): void}).add(n);
    await document.fonts.ready;
  } catch (e) {
    console.error('font load', e);
  }
  loaded = true;
  continueRender(handle);
};
load();

export const FontGate: React.FC<{children: React.ReactNode}> = ({children}) => {
  const [ready, setReady] = useState(loaded);
  useEffect(() => {
    if (!loaded) {
      const id = setInterval(() => {
        if (loaded) {
          setReady(true);
          clearInterval(id);
        }
      }, 30);
      return () => clearInterval(id);
    }
  }, []);
  return ready ? <>{children}</> : null;
};