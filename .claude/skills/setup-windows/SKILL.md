---
name: setup-windows
description: Use in a parent session when the project runs on the child's Windows computer and the edupage MCP server is not connected, fails to start, or reports missing credentials — installs uv and dependencies, prepares child_info/edupage.env for the parent to fill in, and checks the agenda works.
---

# Установка на Windows

Только в **сессии родителя**. Общение на русском. Всё, что нужно сделать руками
(права администратора, подтвердить установщик, ввести пароль), — говори родителю явно,
по одному шагу.

## Шаги

### 1. `uv`

- `uv --version`. Есть — дальше.
- Нет — `winget install --id=astral-sh.uv -e`. Если `winget` нет или не сработал —
  `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`.
- После установки `uv` может быть не виден в текущем окне: попроси родителя закрыть и
  заново открыть терминал и Claude Code, проверь `uv --version` ещё раз.

### 2. Зависимости

Из корня проекта: `uv sync --project edupage_mcp`. `uv` сам скачает нужный Python.
Проверка: `uv run --project edupage_mcp pytest edupage_mcp/tests -q` — все тесты зелёные.

### 3. Доступ к EduPage

- `child_info/edupage.env` есть и проверка (шаг 4) проходит — шаг пропусти.
- Файла нет — скопируй `config/edupage.env.example` в `child_info/edupage.env`.
- Попроси родителя открыть файл в Блокноте (`notepad child_info\edupage.env`), заполнить
  или исправить четыре строки и сохранить (кодировка UTF-8). **Сам файл не открывай,
  значения не спрашивай и не повторяй.**
  - `EDUPAGE_SUBDOMAIN` — часть адреса школы до `.edupage.org`.
  - `EDUPAGE_STUDENT_ID` — ID ребёнка в EduPage (число, может быть отрицательным).
    Обычно файл переносится с машины разработки уже заполненным; если ID неизвестен —
    пусть родитель возьмёт его там же, где брал при первой настройке.

### 4. Проверка

- Родитель перезапускает Claude Code в проекте (чтобы подхватился `.mcp.json`).
- `claude mcp list` — `edupage` в состоянии Connected.
- Вызови `mcp__edupage__get_agenda`. Ошибка доступа — вернись к шагу 3: родитель
  исправляет файл (неверный логин, пароль, поддомен или ID); перезапуск не нужен.
  `CAPTCHA` — родитель один раз входит в EduPage в браузере, потом повтор.
- Покажи родителю сводку (как в начале сессии родителя) — это и есть проверка.

### 5. Ребёнок

Расскажи родителю, как ребёнку начинать: открыть терминал, `cd` в папку проекта,
`claude`, ответить «dítě». Дальше всё по `CLAUDE.md`.
