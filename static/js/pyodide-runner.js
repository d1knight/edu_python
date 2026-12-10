/* Client wrapper around Pyodide Web Worker with execution timeout protection */

window.PyodideRunner = (function () {
  const WORKER_URL = '/static/js/pyodide-worker.js?v=3';
  const TIMEOUT_MS = 10000;

  let worker = null;
  let requestCounter = 0;
  const pending = new Map();

  function getWorker() {
    if (!worker) {
      worker = new Worker(WORKER_URL);
      worker.onmessage = (event) => {
        const { id } = event.data;
        const entry = pending.get(id);
        if (!entry) return;
        clearTimeout(entry.timer);
        pending.delete(id);
        entry.resolve(event.data);
      };
      worker.onerror = (err) => {
        for (const [id, entry] of pending.entries()) {
          clearTimeout(entry.timer);
          entry.resolve({
            ok: false,
            passed: false,
            stdout: '',
            stderr: '',
            error: err.message || 'Worker error',
          });
          pending.delete(id);
        }
        resetWorker();
      };
    }
    return worker;
  }

  function resetWorker() {
    if (worker) {
      worker.terminate();
      worker = null;
    }
  }

  function execute(code, testConfig, runOnly) {
    return new Promise((resolve) => {
      const id = ++requestCounter;
      const w = getWorker();
      const timer = setTimeout(() => {
        pending.delete(id);
        resetWorker();
        resolve({
          ok: false,
          passed: false,
          stdout: '',
          stderr: '',
          error: 'Execution timed out (possible infinite loop).',
        });
      }, TIMEOUT_MS);

      pending.set(id, { resolve, timer });
      w.postMessage({ id, code, testConfig, runOnly });
    });
  }

  return {
    runOnly: (code, testConfig) => execute(code, testConfig || null, true),
    runAndVerify: (code, testConfig) => execute(code, testConfig, false),
  };
})();
