"""Safe task answer evaluation without server-side exec() or eval()."""

from __future__ import annotations

import ast
import re

from core.i18n import DEFAULT_LANGUAGE, get_translations
from courses.models import BaseTask

_CLASS_TYPE_RE = re.compile(r"<class'([a-zA-Z_][a-zA-Z0-9_]*)'>")
_WRAPPED_INPUT_RE = re.compile(
    r'^(int|float)(?:\\s\*)?\\\((?:\\s\*)?input(?:(?:\\s\*)?\\\()?(?:\\s\*)?$'
)


def _normalize_yo(text: str) -> str:
    return text.replace('ё', 'е').replace('Ё', 'Е')


def _matches_required_pattern(
    pattern: str,
    code: str,
    compact_code: str,
    norm_code: str,
    norm_compact: str,
) -> bool:
    """Match a required regex pattern against submitted code.

    Treats wrapped conversion patterns (``int\\s*\\(\\s*input`` and
    ``float\\s*\\(\\s*input``) equivalently to calling the converter and
    ``input(`` separately so multi-step conversions also pass.
    """
    norm_pattern = _normalize_yo(pattern)
    if (
        re.search(pattern, code, re.MULTILINE)
        or re.search(pattern, compact_code, re.MULTILINE)
        or re.search(norm_pattern, norm_code, re.MULTILINE)
        or re.search(norm_pattern, norm_compact, re.MULTILINE)
    ):
        return True

    wrapped = _WRAPPED_INPUT_RE.match(pattern.strip())
    if not wrapped:
        return False

    conv_fn = wrapped.group(1)
    return bool(
        re.search(rf'\b{conv_fn}\s*\(', code, re.MULTILINE)
        and re.search(r'\binput\s*\(', code, re.MULTILINE)
    )


def _collapse_line_spaces(line: str) -> str:
    cleaned = re.sub(r'[\u2012\u2013\u2014\u2015\u2212]', '-', line)
    cleaned = re.sub(r'[«»“”„]', '"', cleaned)
    cleaned = re.sub(r"[‘’ʻʼ′`]", "'", cleaned)
    cleaned = _normalize_yo(cleaned)
    cleaned = re.sub(r'[\u00a0\u202f\u2009]', ' ', cleaned)
    cleaned = re.sub(r'(\d)[ \t]+(?=\d)', '\\1\x00', cleaned)
    cleaned = re.sub(r'[ \t]+', '', cleaned)
    return cleaned.replace('\x00', ' ')


def _normalize_ignore_spaces(value: str, strip_lines: bool = True, case_sensitive: bool = True) -> str:
    text = (value or '').replace('\r\n', '\n').replace('\r', '\n').strip()
    if strip_lines:
        text = '\n'.join(_collapse_line_spaces(line) for line in text.split('\n'))
    else:
        text = _collapse_line_spaces(text)
    if not case_sensitive:
        text = text.lower()
    return text


def evaluate_task_submission(task: BaseTask, payload: dict, lang: str = DEFAULT_LANGUAGE) -> dict:
    """Validate submitted answer for multiple_choice, output_predict, fill_blank, or code.

    Never executes user code on the server. Code syntax is checked with `ast.parse`,
    and runtime verification relies on Pyodide execution in the browser.
    """
    t = get_translations(lang)
    task_type = task.task_type
    correct_cfg = task.get_correct_config(lang)

    if task_type == BaseTask.TASK_MULTIPLE_CHOICE:
        answer = str(payload.get('answer', '')).strip()
        if not answer:
            return {'is_correct': False, 'message': t['empty_answer_error']}
        expected = str(correct_cfg.get('option_id', '')).strip()
        is_correct = answer == expected
        return {
            'is_correct': is_correct,
            'message': t['correct_feedback'] if is_correct else t['wrong_feedback'],
        }

    if task_type == BaseTask.TASK_OUTPUT_PREDICT:
        raw_answer = str(payload.get('answer', ''))
        if not raw_answer.strip():
            return {'is_correct': False, 'message': t['empty_answer_error']}
        case_sensitive = bool(correct_cfg.get('case_sensitive', True))
        submitted = _normalize_ignore_spaces(raw_answer, strip_lines=True, case_sensitive=case_sensitive)
        accepted_list = correct_cfg.get('accepted', [])
        if isinstance(accepted_list, str):
            accepted_list = [accepted_list]
        accepted_norm = [
            _normalize_ignore_spaces(str(item), strip_lines=True, case_sensitive=case_sensitive)
            for item in accepted_list
        ]
        short_accepted = {
            _CLASS_TYPE_RE.sub(r'\1', item)
            for item in accepted_norm
            if _CLASS_TYPE_RE.search(item)
        }
        submitted_short = _CLASS_TYPE_RE.sub(r'\1', submitted)
        is_correct = submitted in accepted_norm or (
            bool(short_accepted) and submitted_short in short_accepted
        )
        message = t['correct_feedback'] if is_correct else t['wrong_feedback']
        if not is_correct and '\n' not in submitted:
            all_expected = [*accepted_norm, *short_accepted]
            if any(
                '\n' in item
                and _normalize_ignore_spaces(
                    item.replace('\n', ' '),
                    strip_lines=False,
                    case_sensitive=case_sensitive,
                ) == submitted_short
                for item in all_expected
            ):
                message = t['multiline_newline_hint_error']
        return {
            'is_correct': is_correct,
            'message': message,
        }

    if task_type == BaseTask.TASK_FILL_BLANK:
        blanks_cfg = correct_cfg.get('blanks')
        if blanks_cfg:
            submitted_blanks = payload.get('blanks')
            if submitted_blanks is None and len(blanks_cfg) == 1 and 'answer' in payload:
                submitted_blanks = [payload.get('answer', '')]
            if not isinstance(submitted_blanks, list) or len(submitted_blanks) != len(blanks_cfg):
                return {'is_correct': False, 'message': t['empty_answer_error']}
            if any(not str(val).strip() for val in submitted_blanks):
                return {'is_correct': False, 'message': t['empty_answer_error']}
            case_sensitive = bool(correct_cfg.get('case_sensitive', True))
            all_match = True
            for user_val, accepted_choices in zip(submitted_blanks, blanks_cfg):
                if isinstance(accepted_choices, str):
                    accepted_choices = [accepted_choices]
                u_norm = _normalize_ignore_spaces(str(user_val), strip_lines=False, case_sensitive=case_sensitive)
                a_norm = [
                    _normalize_ignore_spaces(str(c), strip_lines=False, case_sensitive=case_sensitive)
                    for c in accepted_choices
                ]
                if u_norm not in a_norm:
                    all_match = False
                    break
            return {
                'is_correct': all_match,
                'message': t['correct_feedback'] if all_match else t['wrong_feedback'],
            }

        raw_answer = str(payload.get('answer', ''))
        if not raw_answer.strip() and isinstance(payload.get('blanks'), list) and len(payload['blanks']) == 1:
            raw_answer = str(payload['blanks'][0])
        if not raw_answer.strip():
            return {'is_correct': False, 'message': t['empty_answer_error']}
        case_sensitive = bool(correct_cfg.get('case_sensitive', True))
        submitted = _normalize_ignore_spaces(raw_answer, strip_lines=False, case_sensitive=case_sensitive)
        accepted_list = correct_cfg.get('accepted', [])
        if isinstance(accepted_list, str):
            accepted_list = [accepted_list]
        accepted_norm = [
            _normalize_ignore_spaces(str(item), strip_lines=False, case_sensitive=case_sensitive)
            for item in accepted_list
        ]
        is_correct = submitted in accepted_norm
        return {
            'is_correct': is_correct,
            'message': t['correct_feedback'] if is_correct else t['wrong_feedback'],
        }

    if task_type == BaseTask.TASK_CODE:
        code = str(payload.get('code', ''))
        if not code.strip():
            return {'is_correct': False, 'message': t['empty_answer_error']}

        try:
            ast.parse(code)
        except SyntaxError as exc:
            line_info = f' (line {exc.lineno})' if exc.lineno else ''
            return {
                'is_correct': False,
                'message': f"{t['syntax_error_prefix']}{line_info}: {exc.msg}",
            }

        pyodide_passed = payload.get('pyodide_passed') is True
        pyodide_error = str(payload.get('pyodide_error', '')).strip()
        if not pyodide_passed and pyodide_error:
            return {'is_correct': False, 'message': pyodide_error}

        compact_code = re.sub(r'[ \t]+', '', code)
        norm_code = _normalize_yo(code)
        norm_compact = _normalize_yo(compact_code)
        for pattern in correct_cfg.get('required_patterns', []):
            if not _matches_required_pattern(
                pattern, code, compact_code, norm_code, norm_compact
            ):
                return {'is_correct': False, 'message': t['required_pattern_error']}

        for pattern in correct_cfg.get('forbidden_patterns', []):
            norm_pattern = _normalize_yo(pattern)
            if (
                re.search(pattern, code, re.MULTILINE)
                or re.search(norm_pattern, norm_code, re.MULTILINE)
            ):
                return {'is_correct': False, 'message': t['forbidden_pattern_error']}

        if not pyodide_passed:
            return {'is_correct': False, 'message': t['pyodide_test_failed']}

        return {'is_correct': True, 'message': t['correct_feedback']}

    return {'is_correct': False, 'message': t['wrong_feedback']}
