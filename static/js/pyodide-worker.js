/* Web Worker executing Python student code safely in-browser via Pyodide */

let pyodideReadyPromise = null;

function cleanPythonError(rawErr, isTestError = false) {
  const text = String(rawErr || '').replace(/\r\n/g, '\n').trim();
  if (!text) return '';
  const lines = text.split('\n');

  for (let i = lines.length - 1; i >= 0; i--) {
    const m = lines[i].match(/^AssertionError:\s*(.+)$/);
    if (m) return m[1].trim();
  }

  if (isTestError) {
    const lastLine = [...lines].reverse().find((line) => line.trim());
    if (!lastLine || lastLine.trim() === 'AssertionError') return '';
    return lastLine.trim();
  }

  const execIdx = lines.findIndex((line) => line.includes('File "<exec>"'));
  if (execIdx !== -1) {
    return lines
      .slice(execIdx)
      .map((line) => line.replace(/^\s*File "<exec>",\s*line\s*(\d+).*$/, 'Line $1:'))
      .join('\n')
      .trim();
  }

  return text;
}

function normalizeYo(text) {
  return String(text || '').replace(/ё/g, 'е').replace(/Ё/g, 'Е');
}

function normalizeOutputIgnoreSpaces(text) {
  return normalizeYo(String(text || ''))
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .replace(/[\u2012\u2013\u2014\u2015\u2212]/g, '-')
    .replace(/[«»“”„]/g, '"')
    .replace(/[‘’ʻʼ′`]/g, "'")
    .replace(/[\u00a0\u202f\u2009]/g, ' ')
    .trim()
    .split('\n')
    .map((line) =>
      line
        .replace(/(\d)[ \t]+(?=\d)/g, '$1\u0000')
        .replace(/[ \t]+/g, '')
        .replace(/\u0000/g, ' ')
    )
    .join('\n');
}

async function ensurePyodide() {
  if (!pyodideReadyPromise) {
    pyodideReadyPromise = (async () => {
      importScripts('https://cdn.jsdelivr.net/pyodide/v0.26.4/full/pyodide.js');
      const pyodide = await loadPyodide({
        indexURL: 'https://cdn.jsdelivr.net/pyodide/v0.26.4/full/',
      });
      return pyodide;
    })();
  }
  return pyodideReadyPromise;
}

self.onmessage = async (event) => {
  const { id, code, testConfig, runOnly } = event.data;
  try {
    const pyodide = await ensurePyodide();

    let stdoutBuffer = [];
    let stderrBuffer = [];
    pyodide.setStdout({
      batched: (msg) => stdoutBuffer.push(msg),
    });
    pyodide.setStderr({
      batched: (msg) => stderrBuffer.push(msg),
    });

    const namespace = pyodide.globals.get('dict')();
    const mockInputs = (testConfig && Array.isArray(testConfig.mock_inputs))
      ? testConfig.mock_inputs
      : [];
    namespace.set('__mock_inputs_json__', JSON.stringify(mockInputs));
    namespace.set('__pyodide_run_only__', Boolean(runOnly));

    await pyodide.runPythonAsync(
      [
        'import json as _json',
        '__mock_inputs__ = _json.loads(__mock_inputs_json__)',
        '__input_calls__ = 0',
        'def input(prompt=""):',
        '    global __input_calls__',
        '    idx = __input_calls__',
        '    __input_calls__ += 1',
        '    val = str(__mock_inputs__[idx]) if idx < len(__mock_inputs__) else ""',
        '    if __pyodide_run_only__:',
        '        print(f"{prompt}{val}")',
        '    return val',
      ].join('\n'),
      { globals: namespace }
    );

    try {
      await pyodide.runPythonAsync(code, { globals: namespace });
    } catch (execErr) {
      namespace.destroy();
      self.postMessage({
        id,
        ok: true,
        passed: false,
        stdout: stdoutBuffer.join('\n'),
        stderr: stderrBuffer.join('\n'),
        error: cleanPythonError(execErr),
      });
      return;
    }

    const stdout = stdoutBuffer.join('\n').replace(/\r\n/g, '\n');
    const stderr = stderrBuffer.join('\n').replace(/\r\n/g, '\n');

    if (runOnly || !testConfig) {
      namespace.destroy();
      self.postMessage({ id, ok: true, passed: true, stdout, stderr, error: '' });
      return;
    }

    let passed = true;
    let errorMsg = '';

    if (testConfig.expected_output !== null && testConfig.expected_output !== undefined) {
      const strip = testConfig.strip_output !== false;
      const actualOut = strip ? stdout.trim() : stdout;
      const expectedOut = strip
        ? String(testConfig.expected_output).replace(/\r\n/g, '\n').trim()
        : String(testConfig.expected_output).replace(/\r\n/g, '\n');

      const isMatch = strip
        ? normalizeOutputIgnoreSpaces(actualOut) === normalizeOutputIgnoreSpaces(expectedOut)
        : normalizeYo(actualOut) === normalizeYo(expectedOut);

      if (!isMatch) {
        passed = false;
        errorMsg = `Expected output:\n${expectedOut}\n\nActual output:\n${actualOut || '(empty)'}`;
      }
    }

    if (passed && testConfig.test_code) {
      const testNs = pyodide.globals.get('dict')();
      try {
        testNs.set('__user_ns__', namespace);
        testNs.set('__stdout_raw__', stdout);
        await pyodide.runPythonAsync(
          [
            'def __norm_yo__(val):',
            '    t = type(val)',
            '    if t is str:',
            '        return val.replace("ё", "е").replace("Ё", "Е")',
            '    if t is tuple:',
            '        return tuple(__norm_yo__(x) for x in val)',
            '    if t is list:',
            '        return [__norm_yo__(x) for x in val]',
            '    if t is set:',
            '        return {__norm_yo__(x) for x in val}',
            '    if t is frozenset:',
            '        return frozenset(__norm_yo__(x) for x in val)',
            '    if t is dict:',
            '        return {__norm_yo__(k): __norm_yo__(v) for k, v in val.items()}',
            '    return val',
            '__test_items__ = list(__user_ns__.items())',
            'del __user_ns__',
            'for __k__, __v__ in __test_items__:',
            '    if __k__.startswith("__") and __k__.endswith("__"):',
            '        globals()[__k__] = __v__',
            '    else:',
            '        globals()[__k__] = __norm_yo__(__v__)',
            'globals()["__stdout__"] = __norm_yo__(__stdout_raw__)',
            'del __test_items__, __stdout_raw__, __norm_yo__, __k__, __v__',
          ].join('\n'),
          { globals: testNs }
        );
        await pyodide.runPythonAsync(normalizeYo(testConfig.test_code), { globals: testNs });
      } catch (assertErr) {
        passed = false;
        errorMsg = cleanPythonError(assertErr, true);
      } finally {
        testNs.destroy();
      }
    }

    namespace.destroy();
    self.postMessage({
      id,
      ok: true,
      passed,
      stdout,
      stderr,
      error: errorMsg,
    });
  } catch (fatalErr) {
    self.postMessage({
      id,
      ok: false,
      passed: false,
      stdout: '',
      stderr: '',
      error: String(fatalErr),
    });
  }
};
