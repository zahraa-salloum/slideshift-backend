// Renders scenes planned and checked by pipeline/explain.py. The bundle is made once per call.
// node render.mjs job.json   job = {"browser": "...", "stills": [{"props", "out"}], "gif": {"props", "out"}}
import { bundle } from '@remotion/bundler';
import { renderMedia, renderStill, selectComposition } from '@remotion/renderer';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const job = JSON.parse(readFileSync(process.argv[2], 'utf-8'));
const browserExecutable = job.browser || null;
const serveUrl = await bundle({ entryPoint: path.join(here, 'src/index.ts'), publicDir: path.join(here, 'public') });

for (const still of job.stills ?? []) {
  const composition = await selectComposition({ serveUrl, id: 'Explain', inputProps: still.props, browserExecutable });
  await renderStill({ serveUrl, composition, output: still.out, inputProps: still.props, browserExecutable });
}
if (job.gif) {
  const composition = await selectComposition({ serveUrl, id: 'Explain', inputProps: job.gif.props, browserExecutable });
  // Half size and 15 frames a second: a GIF that loops on the slide and in PowerPoint, of a few MB.
  await renderMedia({ serveUrl, composition, codec: 'gif', outputLocation: job.gif.out, inputProps: job.gif.props,
                      browserExecutable, scale: 0.5, everyNthFrame: 2, numberOfGifLoops: null, concurrency: 4 });
}
console.log('done');
