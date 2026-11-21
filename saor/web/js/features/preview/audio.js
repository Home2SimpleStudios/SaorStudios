// Preview audio graph: element -> MediaElementAudioSourceNode -> GainNode -> master -> speakers.
//
// A GainNode per element because element.volume cannot exceed 1 and clip
// volume goes to 2× (5.11). The AudioContext may only start after a user
// gesture, so until then elements play straight to the output with
// element.volume as a capped stand-in. One context for the whole page.

let context = null;
let master = null;
let masterLevel = 1; // volume × (muted ? 0 : 1)
const nodes = new Map(); // element -> GainNode

/** Create/resume the AudioContext. Call from a user gesture (click, key). */
export function unlockAudio() {
  if (!context) {
    const Ctx = globalThis.AudioContext || globalThis.webkitAudioContext;
    if (!Ctx) return;
    context = new Ctx();
    master = context.createGain();
    master.gain.value = masterLevel;
    master.connect(context.destination);
    for (const el of [...nodes.keys()]) attach(el);
  }
  if (context.state === 'suspended') context.resume().catch(() => {});
}

export const audioReady = () => !!context && context.state === 'running';

function attach(el) {
  if (!context) { nodes.set(el, null); return; }
  if (nodes.get(el)) return;
  const gain = context.createGain();
  context.createMediaElementSource(el).connect(gain);
  gain.connect(master);
  el.volume = 1;
  nodes.set(el, gain);
}

/** Route an element through the graph (now, or once the context exists). */
export const registerElement = (el) => attach(el);

export function releaseElement(el) {
  nodes.get(el)?.disconnect();
  nodes.delete(el);
}

/** Linear gain for one element (0..2). */
export function setElementGain(el, gain) {
  const node = nodes.get(el);
  if (node) {
    if (Math.abs(node.gain.value - gain) > 1e-4) node.gain.value = gain;
  } else {
    el.volume = Math.min(1, Math.max(0, gain * masterLevel));
  }
}

/** Preview monitor level (transport volume / mute). Does not change the project. */
export function setMasterLevel(volume, muted) {
  masterLevel = muted ? 0 : volume;
  if (master) master.gain.value = masterLevel;
}
