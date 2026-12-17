# Формат JSON-файла для темы курса Python Basic (`data/topics/topic_XX.json`)

Каждый файл описывает **ровно одну тему** курса на 3 языках (`ru`, `uz`, `kaa`).
Загрузка выполняется идемпотентно через `update_or_create` по полю `number` — это обновляет только указанную тему и **не затрагивает другие темы и прогресс студентов**.

## Команды загрузки

```bash
# Загрузить или обновить одну тему:
python manage.py load_topic data/topics/topic_01.json

# Загрузить все темы из data/topics/:
python manage.py load_all_topics
```

---

## Структура JSON

```json
{
  "number": 1,
  "is_published": true,
  "title": {
    "ru": "Переменные и вывод данных",
    "uz": "O'zgaruvchilar va ma'lumotlarni chiqarish",
    "kaa": "Ózgeriwshiler hám maǵlıwmatlardı shıǵarıw"
  },
  "description": {
    "ru": "Краткое описание темы (RU)",
    "uz": "Mavzuning qisqacha tavsifi (UZ)",
    "kaa": "Temanıń qısqasha táriypi (KAA)"
  },
  "homework_intro": {
    "ru": "Инструкция перед домашним заданием (RU)",
    "uz": "Uy vazifasidan oldingi ko'rsatma (UZ)",
    "kaa": "Úy tapsırmasınan aldınǵı kórsetpe (KAA)"
  },
  "stages": [
    {
      "number": 1,
      "title": { "ru": "...", "uz": "...", "kaa": "..." },
      "theory": {
        "ru": "Markdown-теория строго по одной подтеме...",
        "uz": "Markdown nazariya...",
        "kaa": "Markdown teoriya..."
      },
      "code_examples": [
        {
          "title_ru": "Пример 1",
          "title_uz": "1-misol",
          "title_kaa": "1-mısal",
          "code_ru": "# Комментарий на русском\nimya = 'Али'\nprint(imya)",
          "code_uz": "# O'zbekcha izoh\nism = 'Ali'\nprint(ism)",
          "code_kaa": "# Qaraqalpaqsha kommentariya\nati = 'Ali'\nprint(ati)",
          "output_ru": "Али",
          "output_uz": "Ali",
          "output_kaa": "Ali"
        }
      ],
      "tasks": [
        "... РОВНО 10 ЗАДАНИЙ (number: 1..10) ..."
      ]
    }
  ],
  "homework": [
    "... МИНИМУМ 5 ЗАДАНИЙ (number: 1..N) ..."
  ]
}
```

---

## Типы заданий (`task_type`)

### 1. `multiple_choice` — Тест с выбором варианта
```json
{
  "number": 1,
  "task_type": "multiple_choice",
  "prompt": { "ru": "...", "uz": "...", "kaa": "..." },
  "hint": { "ru": "...", "uz": "...", "kaa": "..." },
  "explanation": { "ru": "...", "uz": "...", "kaa": "..." },
  "code_snippet": "x = 5\nprint(x)",
  "options": {
    "choices": [
      { "id": "a", "text_ru": "...", "text_uz": "...", "text_kaa": "..." },
      { "id": "b", "text_ru": "...", "text_uz": "...", "text_kaa": "..." }
    ]
  },
  "correct_answer": { "option_id": "a" }
}
```

### 2. `output_predict` — Ввод результата работы кода
```json
{
  "number": 2,
  "task_type": "output_predict",
  "prompt": { "ru": "...", "uz": "...", "kaa": "..." },
  "code_snippet": "a = 3\nb = 4\nprint(a + b)",
  "options": {},
  "correct_answer": {
    "accepted": ["7"],
    "case_sensitive": true
  }
}
```

### 3. `fill_blank` — Заполнение пропуска (или нескольких пропусков)
Один пропуск (`____` в `code_snippet`):
```json
{
  "number": 3,
  "task_type": "fill_blank",
  "prompt": { "ru": "...", "uz": "...", "kaa": "..." },
  "code_snippet": "____('Python')",
  "options": {},
  "correct_answer": {
    "accepted": ["print"],
    "case_sensitive": true
  }
}
```
Несколько пропусков: задайте `"blanks": [["var1"], ["var2"]]` внутри `correct_answer`.

### 4. `code` — Написание Python-кода (запуск и автопроверка в браузере через Pyodide)
```json
{
  "number": 4,
  "task_type": "code",
  "prompt": { "ru": "...", "uz": "...", "kaa": "..." },
  "code_snippet": { "ru": "...", "uz": "...", "kaa": "..." },
  "options": {
    "starter_code": {
      "ru": "# Напишите код ниже\n",
      "uz": "# Kodni quyida yozing\n",
      "kaa": "# Kodtı tómende jazıń\n"
    }
  },
  "correct_answer": {
    "by_lang": {
      "ru": {
        "expected_output": "Привет, Python!",
        "mock_inputs": ["Мадина"],
        "test_code": "assert 'imya' in globals(), 'Создайте переменную imya'",
        "required_patterns": ["print\\("]
      },
      "uz": {
        "expected_output": "Salom, Python!",
        "mock_inputs": ["Madina"],
        "test_code": "assert 'ism' in globals(), 'ism o\\'zgaruvchisini yarating'",
        "required_patterns": ["print\\("]
      },
      "kaa": {
        "expected_output": "Sálem, Python!",
        "mock_inputs": ["Madina"],
        "test_code": "assert 'ati' in globals(), 'ati ózgeriwshisin jaratıń'",
        "required_patterns": ["print\\("]
      }
    }
  }
}
```
- `code_snippet` может быть строкой (если одинаковый для всех языков) или объектом `{"ru": ..., "uz": ..., "kaa": ...}`.
- `options.starter_code` может быть строкой или объектом `{"ru": ..., "uz": ..., "kaa": ...}`.
- `correct_answer.by_lang` (опционально) задаёт языковые переопределения для `expected_output`, `accepted`, `blanks`, `mock_inputs`, `test_code`, `required_patterns`, `forbidden_patterns`.
- `expected_output` (опционально) — точный текст (или массив вариантов), который должен вывести `stdout`.
- `expected_outputs` (опционально) — массив допустимых альтернативных вариантов `stdout` (например, разные формулировки того же результата).
- `case_sensitive` (опционально, по умолчанию `true`) — если `false`, регистр при сравнении вывода или текста не учитывается.
- `test_cases` (опционально) — массив дополнительных тестовых сценариев `[{"mock_inputs": [...], "expected_outputs": [...], "test_code": "..."}]`, которые проверяются в Pyodide при нажатии «Проверить ответ».
- `mock_inputs` (опционально) — список строк для автоматической подстановки при вызовах `input()` в Pyodide (в `test_code` доступно количество вызовов `__input_calls__`).
- `test_code` (опционально) — Python-код с `assert`-проверками, выполняемый в Pyodide после кода студента (переменные студента доступны в том же `globals()`, а переменная `__stdout__` содержит весь вывод `print()`).
- `required_patterns` / `required_patterns_any` / `forbidden_patterns` (опционально) — регулярные выражения, проверяемые на сервере без `exec()` (`required_patterns` также поддерживает массив альтернативных шаблонов внутри одного пункта).

---

## Обязательные правила валидации и методический стандарт

### Валидация структуры
1. Поле `number` темы — уникальное целое число `>= 1`.
2. Все обязательные тексты (`title`, `prompt`, `theory`) должны быть заполнены на всех 3 языках: `ru`, `uz`, `kaa`.
3. Каждый этап (`Stage`) должен содержать **ровно 10 заданий** с `number` от `1` до `10`.
4. Раздел `homework` должен содержать **минимум 5 заданий** с `number` от `1` до `N` (чтобы закрепить пройденный материал темы).

### Правила оформления теории и кода каждого этапа (обязательно для всех тем)
1. Теория каждого этапа (`theory.ru`, `theory.uz`, `theory.kaa`) должна быть написана простым и понятным языком и обязательно включать 3 части:
   - **Что это такое?** — простое определение и наглядная жизненная аналогия.
   - **Зачем это нужно в программировании?** — понятное объяснение предназначения функции, переменной, оператора или правила на реальном примере (для каких задач программисты используют это на практике). Если в исходном PDF предназначение описано неполно или отсутствует — его обязательно нужно сформулировать и добавить.
   - **Как это используется** — синтаксис, важные нюансы и примеры кода с комментариями.
2. **Локализация переменных и значений:** во всех блоках теории, `code_examples`, условиях заданий, вариантах ответа, `code_snippet`, `starter_code` и эталонных ответах **имена переменных (валидный латинский `snake_case`) и строковые значения должны быть на том же языке (`ru` / `uz` / `kaa`)**, что и выбранный язык интерфейса. Ключевые слова и встроенные функции Python (`print`, `input`, `int`, `if`, `True`, `sep`, `end` и т.д.) не переводятся.
