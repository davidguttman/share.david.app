import { cp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';

await rm('dist', { recursive: true, force: true });
await mkdir('dist/assets', { recursive: true });
await cp('src/index.html', 'dist/index.html');
await cp('src/assets', 'dist/assets', { recursive: true });
await writeFile('dist/robots.txt', 'User-agent: *\nAllow: /\nDisallow: /p/\n');
await writeFile('dist/index.json', JSON.stringify({ pages: [] }, null, 2) + '\n');

const analytics = await readFile('src/analytics.js', 'utf8');
await mkdir('dist-wasabi/assets', { recursive: true });
for (const [input, output] of [
  ['src/assets/app.v1.js', 'dist/assets/app.v1.js'],
  ['src/wasabi/archwave-editorial-v1.js', 'dist-wasabi/assets/archwave-editorial-v1.js'],
]) {
  const app = await readFile(input, 'utf8');
  await writeFile(output, `(() => {\n${analytics}\n${app}})();\n`);
}
console.log('Built dist/ and dist-wasabi/');
