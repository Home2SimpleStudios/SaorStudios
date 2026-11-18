// Browser capture: screen (getDisplayMedia), camera and microphone (getUserMedia),
// each recorded by its own MediaRecorder to a WebM file.

const MIME = {
  video: ['video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm'],
  videoOnly: ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'],
  audio: ['audio/webm;codecs=opus', 'audio/webm'],
};

/** What this browser can do. */
export function recordingSupport() {
  const md = globalThis.navigator?.mediaDevices;
  return {
    recorder: typeof globalThis.MediaRecorder === 'function',
    screen: typeof md?.getDisplayMedia === 'function',
    devices: typeof md?.getUserMedia === 'function',
  };
}

/** First supported mime type for a stream, or '' (let the browser choose). */
function mimeFor(stream) {
  const hasVideo = stream.getVideoTracks().length > 0;
  const hasAudio = stream.getAudioTracks().length > 0;
  const list = hasVideo ? (hasAudio ? MIME.video : MIME.videoOnly) : MIME.audio;
  return list.find((t) => MediaRecorder.isTypeSupported(t)) ?? '';
}

/** A readable message for a getUserMedia/getDisplayMedia failure. */
function deviceError(err, what) {
  const messages = {
    NotAllowedError: `Permission to use the ${what} was denied or the request was cancelled.`,
    NotFoundError: `No ${what} was found.`,
    NotReadableError: `The ${what} is in use by another application.`,
    OverconstrainedError: `The ${what} does not support the requested settings.`,
  };
  return new Error(messages[err?.name] ?? `Could not access the ${what}: ${err?.message ?? err}`);
}

export function stopStreams(streams) {
  for (const stream of Object.values(streams)) stream?.getTracks().forEach((t) => t.stop());
}

/**
 * Ask for the chosen sources. Resolves to { screen?, camera?, mic? } MediaStreams.
 * On any failure every stream already granted is stopped and a readable Error is thrown.
 */
export async function acquireStreams({ screen, camera, mic }) {
  const md = navigator.mediaDevices;
  const streams = {};
  try {
    if (screen) {
      // `audio: true` captures tab/system audio where the browser offers it (Chromium: a checkbox in the picker).
      streams.screen = await md.getDisplayMedia({ video: { frameRate: 30 }, audio: true })
        .catch((err) => { throw deviceError(err, 'screen'); });
    }
    if (camera) {
      streams.camera = await md.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false })
        .catch((err) => { throw deviceError(err, 'camera'); });
    }
    if (mic) {
      streams.mic = await md.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true }, video: false })
        .catch((err) => { throw deviceError(err, 'microphone'); });
    }
    return streams;
  } catch (err) {
    stopStreams(streams);
    throw err;
  }
}

/**
 * Start one MediaRecorder per stream. Returns { stop() → Promise<{screen?, camera?, mic?}: File> }.
 * stop() also ends every capture track.
 */
export function startRecording(streams) {
  const stamp = new Date().toISOString().slice(0, 19).replace(/[-:]/g, '').replace('T', '-');
  const sessions = Object.entries(streams).map(([source, stream]) => {
    const mimeType = mimeFor(stream);
    const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    const chunks = [];
    recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    const done = new Promise((resolve, reject) => {
      recorder.onstop = () => {
        const type = (recorder.mimeType || mimeType || 'video/webm').split(';')[0];
        resolve([source, new File(chunks, `${source}-${stamp}.webm`, { type })]);
      };
      recorder.onerror = (e) => reject(e.error ?? new Error(`Recording the ${source} failed.`));
    });
    recorder.start(1000); // timeslice: chunks arrive every second (kept in memory until stop)
    return { recorder, done };
  });

  return {
    async stop() {
      for (const { recorder } of sessions) if (recorder.state !== 'inactive') recorder.stop();
      try {
        return Object.fromEntries(await Promise.all(sessions.map((s) => s.done)));
      } finally {
        stopStreams(streams);
      }
    },
  };
}
