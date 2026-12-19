// Render selected frames of a plan to PNG for visual QA: node still.mjs plan.json publicDir outDir frame,frame,... [browser]
import {bundle} from '@remotion/bundler';
import {renderStill, selectComposition} from '@remotion/renderer';
import {mkdtemp, readFile, rm} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {tmpdir} from 'node:os';

const root = path.dirname(fileURLToPath(import.meta.url));
const [planPath, publicDir, outDir, frameList, browser] = process.argv.slice(2);
const inputProps = {plan: JSON.parse(await readFile(planPath, 'utf8'))};
const modules = path.join(root, 'node_modules');
const bundleDir = await mkdtemp(path.join(tmpdir(), 'videostudio-still-'));
try {
  const serveUrl = await bundle({entryPoint: path.join(root, 'src/index.tsx'), publicDir, outDir: bundleDir,
    webpackOverride: config => ({...config, resolve: {...config.resolve,
      modules: [modules, ...(config.resolve?.modules ?? ['node_modules'])]}})});
  const browserExecutable = browser || undefined;
  const composition = await selectComposition({serveUrl, id: 'Main', inputProps, browserExecutable});
  for (const frame of frameList.split(',').map(Number)) {
    await renderStill({composition, serveUrl, inputProps, browserExecutable, frame,
      output: path.join(outDir, `frame-${String(frame).padStart(5, '0')}.png`), overwrite: true});
  }
} finally {
  await rm(bundleDir, {recursive: true, force: true});
}
