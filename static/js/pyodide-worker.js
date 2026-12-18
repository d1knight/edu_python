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

function unifyQuotes(text) {
  return String(text || '').replace(/"([^"\n]*)"/g, "'$1'");
}

function stripTrailingSentencePunct(line) {
  return String(line || '')
    .replace(/([^\d\s.])\.+$/, '$1')
    .replace(/[!?]+$/, '');
}

function normalizeOutputIgnoreSpaces(text, caseSensitive = true) {
  let result = normalizeYo(String(text || ''))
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
  if (!caseSensitive) {
    result = result.toLowerCase();
  }
  return result;
}

const SOFT_CHAR_MAP = {
  á: 'a', Á: 'A',
  í: 'i', Í: 'I', ı: 'i', İ: 'I',
  ó: 'o', Ó: 'O',
  ú: 'u', Ú: 'U',
  ǵ: 'g', Ǵ: 'G',
  ń: 'n', Ń: 'N',
};

function foldSoftChars(text) {
  return String(text || '').replace(/[áÁíÍıİóÓúÚǵǴńŃ]/g, (ch) => SOFT_CHAR_MAP[ch] || ch);
}

function softNormalizeOutput(text, caseSensitive = true) {
  const base = normalizeOutputIgnoreSpaces(text, caseSensitive);
  return foldSoftChars(unifyQuotes(base))
    .split('\n')
    .map((line) => stripTrailingSentencePunct(line))
    .filter((line) => line.length > 0)
    .join('\n');
}

function getExpectedOutputList(cfg) {
  const list = [];
  if (Array.isArray(cfg.expected_outputs)) {
    list.push(...cfg.expected_outputs);
  }
  if (Array.isArray(cfg.expected_output)) {
    list.push(...cfg.expected_output);
  } else if (cfg.expected_output !== null && cfg.expected_output !== undefined) {
    list.push(cfg.expected_output);
  }
  return list.map((item) => String(item));
}

function outputsMatch(actualRaw, expectedList, strip = true, caseSensitive = true) {
  const normRaw = String(actualRaw || '').replace(/\r\n/g, '\n');
  const actualStrict = strip ? normRaw.trim() : normRaw;
  const actualNorm = normalizeOutputIgnoreSpaces(actualStrict, caseSensitive);
  const actualSoft = softNormalizeOutput(actualStrict, caseSensitive);

  for (const rawExp of expectedList) {
    const expNormRaw = String(rawExp).replace(/\r\n/g, '\n');
    const expStrict = strip ? expNormRaw.trim() : expNormRaw;
    if (!strip) {
      const a = caseSensitive ? normalizeYo(actualStrict) : normalizeYo(actualStrict).toLowerCase();
      const e = caseSensitive ? normalizeYo(expStrict) : normalizeYo(expStrict).toLowerCase();
      if (a === e) return true;
      continue;
    }
    if (actualNorm === normalizeOutputIgnoreSpaces(expStrict, caseSensitive)) {
      return true;
    }
    if (actualSoft === softNormalizeOutput(expStrict, caseSensitive)) {
      return true;
    }
  }
  return false;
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

async function runSingleCase(pyodide, code, cfg, runOnly) {
  let stdoutBuffer = [];
  let stderrBuffer = [];
  pyodide.setStdout({
    batched: (msg) => stdoutBuffer.push(msg),
  });
  pyodide.setStderr({
    batched: (msg) => stderrBuffer.push(msg),
  });

  const namespace = pyodide.globals.get('dict')();
  try {
    const mockInputs = cfg && Array.isArray(cfg.mock_inputs) ? cfg.mock_inputs : [];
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
      return {
        passed: false,
        stdout: stdoutBuffer.join('\n').replace(/\r\n/g, '\n'),
        stderr: stderrBuffer.join('\n').replace(/\r\n/g, '\n'),
        error: cleanPythonError(execErr),
      };
    }

    const stdout = stdoutBuffer.join('\n').replace(/\r\n/g, '\n');
    const stderr = stderrBuffer.join('\n').replace(/\r\n/g, '\n');

    if (runOnly || !cfg) {
      return { passed: true, stdout, stderr, error: '' };
    }

    let passed = true;
    let errorMsg = '';
    const expectedList = getExpectedOutputList(cfg);
    if (expectedList.length > 0) {
      const strip = cfg.strip_output !== false;
      const caseSensitive = cfg.case_sensitive !== false;
      if (!outputsMatch(stdout, expectedList, strip, caseSensitive)) {
        passed = false;
        const primaryExpected = String(expectedList[0]).replace(/\r\n/g, '\n').trim();
        errorMsg = `Expected output:\n${primaryExpected}\n\nActual output:\n${stdout.trim() || '(empty)'}`;
      }
    }

    if (passed && cfg.test_code) {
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
        await pyodide.runPythonAsync(normalizeYo(cfg.test_code), { globals: testNs });
      } catch (assertErr) {
        passed = false;
        errorMsg = cleanPythonError(assertErr, true);
      } finally {
        testNs.destroy();
      }
    }

    return { passed, stdout, stderr, error: errorMsg };
  } finally {
    namespace.destroy();
  }
}

async function runCaseWithInputFallback(pyodide, code, cfg, runOnly) {
  const firstRes = await runSingleCase(pyodide, code, cfg, runOnly);
  if (runOnly || firstRes.passed || !cfg || !Array.isArray(cfg.mock_inputs) || cfg.mock_inputs.length === 0) {
    return firstRes;
  }
  const foldedInputs = cfg.mock_inputs.map((val) => foldSoftChars(normalizeYo(String(val))));
  const changed = foldedInputs.some((val, idx) => val !== String(cfg.mock_inputs[idx]));
  if (!changed) {
    return firstRes;
  }
  const retryRes = await runSingleCase(
    pyodide,
    code,
    { ...cfg, mock_inputs: foldedInputs },
    false
  );
  return retryRes.passed ? retryRes : firstRes;
}

self.onmessage = async (event) => {
  const { id, code, testConfig, runOnly } = event.data;
  try {
    const pyodide = await ensurePyodide();
    const cfg = testConfig || {};
    const primaryRes = await runCaseWithInputFallback(pyodide, code, cfg, runOnly);

    if (!runOnly && primaryRes.passed && Array.isArray(cfg.test_cases)) {
      for (const tc of cfg.test_cases) {
        const mergedCase = {
          mock_inputs: tc.mock_inputs || [],
          expected_output: tc.expected_output,
          expected_outputs: tc.expected_outputs,
          test_code: tc.test_code || '',
          strip_output: tc.strip_output !== undefined ? tc.strip_output : cfg.strip_output,
          case_sensitive: tc.case_sensitive !== undefined ? tc.case_sensitive : cfg.case_sensitive,
        };
        const tcRes = await runCaseWithInputFallback(pyodide, code, mergedCase, false);
        if (!tcRes.passed) {
          const inputLabel = mergedCase.mock_inputs.length
            ? `[${mergedCase.mock_inputs.join(', ')}] `
            : '';
          self.postMessage({
            id,
            ok: true,
            passed: false,
            stdout: primaryRes.stdout,
            stderr: primaryRes.stderr,
            error: inputLabel ? `${inputLabel}->\n${tcRes.error}` : tcRes.error,
          });
          return;
        }
      }
    }

    self.postMessage({
      id,
      ok: true,
      passed: primaryRes.passed,
      stdout: primaryRes.stdout,
      stderr: primaryRes.stderr,
      error: primaryRes.error,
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
