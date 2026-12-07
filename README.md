# Проверка отчётов о НИР по ГОСТ 7.32–2017

## Запуск
```bash
python -m pip install -r requirements.txt
python main.py fixtures/example.pdf --scope fragment --first-page 4 -o report.html --strict
python main.py full-report.pdf --scope full -o full-report.html
```
Без параметров первый лист получает номер 4. В режиме `--scope full` нумерация начинается с 1, а первый лист считается титульным. Для другого фрагмента укажите его начальный номер.

### Проверка

||| |
|---|---|---|
| Фрагмент начинается с содержания на странице 4 | `--scope fragment --first-page 4` | 1 → 4 |
| Полный PDF, проверять с третьего листа | `--scope full --start-sheet 3` | 3 → 3 |
| Фрагмент начинается со страницы 4, пропустить два листа | `--scope fragment --first-page 4 --start-sheet 3` | 3 → 6 |