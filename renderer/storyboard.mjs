// Storyboard preview: renders still PNG frames of a plan without encoding the video.
// node storyboard.mjs plan.json publicDir outDir frames.json [browser]
import {bundle} from '@remotion/bundler';
import {renderStill, selectComposition} from '@remotion/renderer';
import {mkdir, mkdtemp, readFile, rm} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {tmpdir} from 'node:os';

const root = path.dirname(fileURLToPath(import.meta.url));
const [planPath, publicDir, outDir, framesPath, browser] = process.argv.slice(2);
const inputProps = {plan: JSON.parse(await readFile(planPath, 'utf8'))};
const frames = JSON.parse(await readFile(framesPath, 'utf8'));
const modules = path.join(root, 'node_modules');
const bundleDir = await mkdtemp(path.join(tmpdir(), 'videostudio-board-'));
await mkdir(outDir, {recursive: true});
try {
  const serveUrl = await bundle({
    entryPoint: path.join(root, 'src/index.tsx'), publicDir, outDir: bundleDir,
    webpackOverride: config => ({...config, resolve: {...config.resolve,
      modules: [modules, ...(config.resolve?.modules ?? ['node_modules'])]}}),
  });
  const browserExecutable = browser || undefined;
  const composition = await selectComposition({serveUrl, id: 'Main', inputProps, browserExecutable});
  for (const frame of frames) {
    await renderStill({composition, serveUrl, inputProps, browserExecutable, frame, imageFormat: 'jpeg',
      jpegQuality: 85, scale: 0.5, output: path.join(outDir, `f${frame}.jpg`), overwrite: true});
  }
} finally {
  await rm(bundleDir, {recursive: true, force: true});
}
