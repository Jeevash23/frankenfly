// The server of the end-to-end tests, in a temporary copy of the app, because its runs/, notebooks and circuits live
// in folders beside its code. The tests then leave nothing in yours. The copy is deleted when the server stops.
//
//     node e2e/server.mjs FOLDER PORT
import {spawn} from 'node:child_process';
import {constants, cpSync, existsSync, mkdirSync, readdirSync, rmSync, symlinkSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';

const ROOT = fileURLToPath(new URL('../..', import.meta.url));
const [COPY, port] = process.argv.slice(2);
const COPIED = [
  'backend/src',
  'configs',
  'data',
  'scripts',
  'frontend/dist',
  'frontend/index.html',
  'frontend/package-lock.json',
  'frontend/src',
  'frontend/vite.config.ts',
];

mkdirSync(COPY); // fails when it exists: nothing that was there before is used or deleted
let server;
const remove = () => rmSync(COPY, {recursive: true, force: true}); // links are deleted, never followed
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => server?.kill('SIGTERM'));
process.on('exit', remove);

for (const path of COPIED)
  if (existsSync(join(ROOT, path)))
    cpSync(join(ROOT, path), join(COPY, path), {
      recursive: true,
      preserveTimestamps: true, // start.sh compares the build with its sources
      mode: constants.COPYFILE_FICLONE,
      filter: (source) => !source.endsWith('__pycache__') && source !== join(ROOT, 'configs/local'),
    });
symlinkSync(join(ROOT, 'backend/.venv'), join(COPY, 'backend/.venv'));
// Optional downloads are read where they are. The register of running apps is the copy's own.
mkdirSync(join(COPY, '.cache'));
if (existsSync(join(ROOT, '.cache')))
  for (const name of readdirSync(join(ROOT, '.cache')))
    if (name !== 'apps') symlinkSync(join(ROOT, '.cache', name), join(COPY, '.cache', name));

server = spawn(join(COPY, 'scripts/start.sh'), ['--toy', '--port', port], {
  cwd: COPY,
  stdio: 'inherit',
});
server.on('exit', (code) => process.exit(code ?? 0));
