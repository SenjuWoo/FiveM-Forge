// One classic script per side, which is what FXServer and the game load. `node build.mjs --watch` rebuilds on every change.
import * as esbuild from 'esbuild';

const sides = [
  { entryPoints: ['src/client/main.ts'], outfile: 'dist/client.js', platform: 'browser', target: 'es2022', format: 'iife' },
  { entryPoints: ['src/server/main.ts'], outfile: 'dist/server.js', platform: 'node', target: 'node22', format: 'cjs' },
];

for (const side of sides) {
  const options = { ...side, bundle: true, charset: 'utf8', logLevel: 'info' };
  if (process.argv.includes('--watch')) await (await esbuild.context(options)).watch();
  else await esbuild.build(options);
}
