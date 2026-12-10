import { MOUSE, TOUCH } from "three";

const orbitBindings = {
  mouseButtons: { LEFT: MOUSE.ROTATE, MIDDLE: MOUSE.DOLLY, RIGHT: MOUSE.PAN },
  touches: { ONE: TOUCH.ROTATE, TWO: TOUCH.DOLLY_PAN },
};

const panBindings = {
  mouseButtons: { ...orbitBindings.mouseButtons, LEFT: MOUSE.PAN },
  touches: { ...orbitBindings.touches, ONE: TOUCH.PAN },
};

export function orbitDragBindings(panMode: boolean) {
  return panMode ? panBindings : orbitBindings;
}
