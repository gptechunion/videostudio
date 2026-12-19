import { bundle } from '@remotion/bundler';
import { renderMedia, selectComposition } from '@remotion/renderer';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { tmpdir } from 'node:os';

const root = path.dirname(fileURLToPath(import.meta.url));
const [planPath, publicDir, outputLocation, workers, browser] = process.argv.slice(2);
const inputProps = { plan: JSON.parse(await readFile(planPath, 'utf8')) };
const modules = path.join(root, 'node_modules');
const outDir = await mkdtemp(path.join(tmpdir(), 'videostudio-bundle-'));
try {
  const serveUrl = await bundle({
    entryPoint: path.join(root, 'src/index.tsx'),
    publicDir,
    outDir,
    webpackOverride: (config) => ({
      ...config,
      resolve: { ...config.resolve, modules: [modules, ...(config.resolve?.modules ?? ['node_modules'])] },
    }),
  });
  const browserExecutable = browser || undefined;
  const composition = await selectComposition({ serveUrl, id: 'Main', inputProps, browserExecutable });
  let last = -1;
  await renderMedia({
    onProgress: ({ progress }) => {
      const percent = Math.floor(progress * 100);
      if (percent > last) {
        last = percent;
        console.log('progress=' + percent);
      }
    },
    composition,
    serveUrl,
    inputProps,
    browserExecutable,
    outputLocation,
    codec: 'h264',
    crf: 16,
    jpegQuality: 95,
    x264Preset: 'veryfast',
    muted: inputProps.plan.soundtrack === 'silent',
    audioCodec: 'aac',
    concurrency: Number(workers),
    overwrite: false,
  });
} finally {
  await rm(outDir, { recursive: true, force: true });
}
