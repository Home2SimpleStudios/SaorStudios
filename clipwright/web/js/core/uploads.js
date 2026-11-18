// Importing local files: one function shared by the library's Import button,
// its drop zone, OS file drops on the window, and the recorder.
//
// Progress lives in the store (`uploads`), so any view can show it.

import { upload } from './api.js';
import { store } from './store.js';

let nextId = 1;

const setUpload = (id, patch) => store.setState((s) => ({
  uploads: s.uploads.map((u) => (u.id === id ? { ...u, ...patch } : u)),
}));

/**
 * Upload files (File/Blob-with-name objects) to the current project.
 * Resolves to the import_media result ({assets}); rejects with CommandError.
 */
export async function importFiles(files) {
  const list = [...files];
  if (!list.length) return { assets: [] };
  const id = nextId++;
  const label = list.length === 1 ? list[0].name : `${list.length} files`;
  store.setState((s) => ({ uploads: [...s.uploads, { id, label, progress: 0 }] }));
  try {
    return await upload(list, { onProgress: (progress) => setUpload(id, { progress }) });
  } finally {
    store.setState((s) => ({ uploads: s.uploads.filter((u) => u.id !== id) }));
  }
}
