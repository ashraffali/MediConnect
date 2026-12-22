import { spawn } from 'node:child_process';
import { createServer as createViteServer } from 'vite';

const python = process.env.PYTHON || 'python';
const apiProcess = spawn(python, [
  '-m', 'uvicorn', 'backend.app:app', '--host', '127.0.0.1', '--port', '8000',
], { stdio: 'inherit' });
const viteServer = await createViteServer({ server: { host: '127.0.0.1' } });
let closing = false;

async function closeServers() {
  if (closing) return;
  closing = true;
  await viteServer.close();
  if (apiProcess.exitCode === null) apiProcess.kill();
}

try {
  await viteServer.listen();
  viteServer.printUrls();
} catch (error) {
  await closeServers();
  throw error;
}

apiProcess.on('error', (error) => {
  console.error(`Could not start Python API with "${python}": ${error.message}`);
  closeServers().finally(() => process.exit(1));
});
apiProcess.on('exit', (code) => {
  if (!closing && code !== 0) {
    console.error(`FastAPI exited with code ${code}.`);
    closeServers().finally(() => process.exit(code || 1));
  }
});

process.on('SIGINT', () => closeServers().finally(() => process.exit(0)));
process.on('SIGTERM', () => closeServers().finally(() => process.exit(0)));