# Классификация товаров по названию

Сервис помогает сотруднику маркетплейса выбрать категорию при заполнении карточки товара. По названию он предлагает одну из четырех категорий, показывает оценку уверенности и указывает версию модели. Сотрудник может принять подсказку или исправить ее.

Модель работает локально на CPU. Она различает товары для красоты и ухода (`beauty`), продукты питания (`food`), бытовые товары (`household`) и зоотовары (`pet`).

[Паспорт проекта](project_passport.md) · [Описание данных](data/README.md) · [Отчеты об экспериментах](artifacts/experiment-01/)

## Результаты проекта

**Новая модель правильно определила категорию у 15 из 16 товаров, базовая - у 13 из 16.** Число ошибок сократилось с трех до одной, а доля правильных ответов выросла на 12,5 процентного пункта.

Обе модели обучались на одних и тех же 600 синтетических названиях. В обоих случаях использовалась логистическая регрессия. Базовая модель учитывала отдельные слова, а новая - еще и пары слов и фрагменты слов длиной от трех до пяти символов. В [проверочном наборе](eval/cases.jsonl) 16 названий, по четыре на каждую категорию, и 4 некорректных запроса. Для расчета метрик использовались только названия товаров.

| Модель | Правильных ответов | Доля правильных ответов (Accuracy) | Macro-F1 |
| --- | ---: | ---: | ---: |
| [Базовая](artifacts/experiment-01/previous.json) (`previous`) | 13 из 16 | 81,25% | 0,8115 |
| [Новая](artifacts/experiment-01/candidate.json) (`candidate`) | 15 из 16 | 93,75% | 0,9365 |

Для сервиса выбрана `candidate`. Она исправила две ошибки базовой модели и сохранила все 13 правильных ответов. Macro-F1 выросла на 0,1250. Эту метрику выбрали основной, чтобы все категории одинаково влияли на результат.

### На каких товарах изменилась классификация

| Название товара | Базовая модель | Новая модель | Правильная категория |
| --- | --- | --- | --- |
| Кондиционер увлажняющий для локонов 200ml | Бытовые товары | **Красота и уход** | Красота и уход |
| Кондиционер для ткани свежий хлопок 1 л | Бытовые товары | Бытовые товары | Бытовые товары |
| Губки кухонные 5 шт | Продукты питания | **Бытовые товары** | Бытовые товары |
| Шампунь для щенка без слез 200 мл | Красота и уход | Красота и уход | **Зоотовары** |

Базовая модель отнесла оба кондиционера к бытовым товарам. Новая модель смогла различить средство для волос и средство для стирки.

На примере с губками видно, чем полезны фрагменты слов. В обучающих данных встречалась «губка для посуды». В названии «Губки кухонные 5 шт» базовая модель не распознала ни одного слова из своего словаря. Новая модель смогла учесть общую часть «губк».

**Единственная оставшаяся ошибка - шампунь для щенка.** Обе модели отнесли его к средствам ухода за человеком. При этом оценка уверенности для ошибочного ответа составила 0,4653. Для двух верных ответов она была ниже - 0,4012 у кондиционера для локонов и 0,3506 у кухонных губок, поэтому по одной только уверенности сложно решить, какую карточку отправить на ручную проверку.

### Как прошла проверка сервиса

- **Выпуск модели.** Для выпуска требовались Macro-F1 не ниже 0,75 и правильная обработка всех четырех некорректных запросов. Обе модели выполнили эти условия. Когда в Airflow запустили модель, которая всегда выбирает одну категорию, ее Macro-F1 составил 0,1000. [Проверка остановила публикацию](artifacts/airflow/blocked-run.webp), действующая модель сохранилась.
- **Работа API.** Прошли все 11 автоматических тестов и [проверка в GitHub Actions](artifacts/ci/README.md). [В Docker](artifacts/docker/README.md) сервис прошел четыре проверки. Например, для «Сухой корм для кошек 2 кг» он вернул категорию `pet`, а запрос с пустым названием отклонил с кодом 422.
- **Смена версии.** В [локальном тесте](artifacts/monitoring/README.md) сервис обработал 18 запросов. Из них 12 завершились успешно, 6 содержали некорректные данные и были отклонены. Серверных ошибок не было. После переключения на предыдущую модель и обратно исходные прогнозы и оценки уверенности восстановились.

### Выводы и ограничения

Сервис может предложить категорию при заполнении карточки. Окончательное решение остается за сотрудником. Это особенно важно для товаров, которые не относятся ни к одной из четырех категорий, поскольку модель все равно выберет одну из них.

Результат 93,75% получен на 16 примерах, чтобы оценить качество на реальном ассортименте, нужна отдельная выборка карточек с категориями, подтвержденными сотрудниками. В нее стоит включить пары похожих товаров с разным назначением, например шампуни для людей и для животных.

## Как запустить

Для основного сценария достаточно компьютера с CPU, Git и Python 3.11. Интернет нужен для клонирования и установки библиотек. Обучающие данные уже в репозитории. Внешние сервисы, ключи и GPU для классификации не нужны.

В PowerShell на Windows выполните команды по порядку. Если проект уже открыт в VS Code, пропустите первые две строки. Если окружение уже есть, пропустите и третью.

```powershell
git clone https://github.com/ChristinaLv-18/ml_project_new.git
Set-Location ml_project_new
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pipeline.run all --run previous-v2 --version previous --single
.\.venv\Scripts\python.exe -m pipeline.run all --run candidate-v2
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Сначала сохраняется базовая версия. Второй запуск сравнивает модели и делает `candidate` активной, если она прошла проверку. Сервер загружает активную модель при старте. Остановить его можно сочетанием Ctrl+C.

На Linux создайте окружение командой `python3.11 -m venv .venv` и используйте `.venv/bin/python` вместо `.\.venv\Scripts\python.exe`.

## Как проверить ответ

Откройте [Swagger UI](http://127.0.0.1:8000/docs). Для `POST /predict` нажмите **Try it out**, вставьте пример и нажмите **Execute**.

```json
{"title": "Увлажняющий крем для лица 50 мл"}
```

| Запрос | Что проверить |
| --- | --- |
| `GET /health` | Статус `ok` |
| `GET /version` | Идентификатор модели, вариант и, при наличии, данные MLflow |
| `POST /predict` | Категория `beauty`, уверенность, версия модели и `request_id` |
| `POST /predict` с `{"title": ""}` | Код 422 и описание ошибки |

Поле `title` должно содержать от 1 до 300 символов. Строки из одних пробелов, числа и дополнительные поля отклоняются до вызова модели. [Примеры запросов и ответов в Swagger](artifacts/fastapi/README.md).

## Как устроен выпуск

[Код обучения](pipeline/run.py) и [DAG Airflow](dags/product_category_dag.py) выполняют одни и те же шаги. FastAPI читает готовую модель из `work/releases`.

| Шаг | Что сохраняется |
| --- | --- |
| `prepare` | Проверенные данные, версии и контрольные суммы в `prepared.json` |
| `train` | Модель вместе с преобразованием текста в файле `.joblib` |
| `evaluate` | Метрики, матрица ошибок и прогнозы по каждому примеру в JSON |
| `validate` | Решение о выпуске в `*-gate.json` по [правилу проверки](pipeline/quality.py) |
| `publish` | Модель, её `manifest.json` и указатель на активную версию `active.json` |

Промежуточные файлы лежат в `work/runs/<имя запуска>`. Для отдельного шага замените `all` его именем и сохраните остальные параметры. Для нового эксперимента задайте другое имя после `--run`.

<details>
<summary><strong>Как проверить блокировку и вернуться к предыдущей модели</strong></summary>

В корне проекта после обучения обеих версий выполните следующие команды по отдельности.

```powershell
.\.venv\Scripts\python.exe -m pipeline.run all --run degraded-v2 --version degraded --single
Get-Content .\work\releases\active.json
.\.venv\Scripts\python.exe -m pipeline.demo
```

Для `degraded` ожидается ошибка `quality gate blocked degraded`. В `active.json` должна остаться версия `candidate`. Последняя команда проверяет переключение с новой модели на предыдущую и обратно в тестовом клиенте. Запущенный отдельно сервер продолжает работать со своей версией. Команда обновляет три отчёта в [artifacts/monitoring](artifacts/monitoring/README.md).

Чтобы переключить локальный сервис вручную, остановите его после проверки, возьмите идентификатор предыдущей версии из свежего отчёта и запустите сервер снова.

```powershell
$steps = Get-Content .\artifacts\monitoring\rollback.json -Raw -Encoding UTF8 | ConvertFrom-Json
$env:MODEL_VERSION = ($steps | Where-Object { $_.phase -eq 'rollback' }).version.model_version
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Проверьте `/health`, значение `previous` в `/version` и результат `beauty` для «Крем для лица». Для возврата остановите сервер, выполните `Remove-Item Env:MODEL_VERSION`, повторите команду запуска и проверьте ответы ещё раз.

</details>

<details>
<summary><strong>Как записать эксперимент в MLflow</strong></summary>

Выполните из корня проекта в PowerShell.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-mlflow.txt
$env:MLFLOW_TRACKING_URI = 'sqlite:///work/mlflow.db'
.\.venv\Scripts\python.exe -m pipeline.run all --run tracked-previous --version previous --single --tracking
.\.venv\Scripts\python.exe -m pipeline.run all --run tracked-candidate --version candidate --single --tracking
.\.venv\Scripts\mlflow.exe ui --backend-store-uri sqlite:///work/mlflow.db --port 5000
```

В [интерфейсе MLflow](http://127.0.0.1:5000) откройте эксперимент `product-category` и одноимённую модель в Registry. Сравните метрики и файлы двух запусков. Перезапустите FastAPI, чтобы увидеть новый `run_id` в `/version`. При повторе идентификаторы запусков и номера версий могут измениться. [Сохранённые результаты](artifacts/mlflow/).

</details>

<details>
<summary><strong>Как запустить Airflow в Linux или WSL2</strong></summary>

Откройте Bash в домашнем каталоге Linux с установленными Git и Python 3.11. Для Airflow и проекта используются отдельные окружения. Если Linux-копия проекта уже есть, перейдите в неё и пропустите клонирование.

```bash
git clone https://github.com/ChristinaLv-18/ml_project_new.git
cd ml_project_new
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-mlflow.txt
python3.11 -m venv .airflow-venv
.airflow-venv/bin/python -m pip install 'apache-airflow==2.10.5' --constraint 'https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.11.txt'
export PROJECT_ROOT="$PWD"
export PROJECT_PYTHON="$PWD/.venv/bin/python"
export AIRFLOW_HOME="$PWD/work/airflow"
export AIRFLOW__CORE__DAGS_FOLDER="$PWD/dags"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
mkdir -p "$AIRFLOW_HOME"
.airflow-venv/bin/airflow standalone
```

Откройте [Airflow](http://127.0.0.1:8080) с учётными данными из терминала. Включите `product_category_release` и выберите **Trigger DAG**. Запустите по очереди `{"version":"candidate","run":"airflow-ok"}` и `{"version":"degraded","run":"airflow-bad"}`. Первый запуск должен завершить все пять шагов, во втором публикация блокируется после `validate`. Повторите первый запуск и сравните прогнозы. [Сохранённые запуски](artifacts/airflow/).

</details>

<details>
<summary><strong>Как проверить Docker и GitHub Actions</strong></summary>

Запустите Docker с поддержкой контейнеров Linux. Из корня проекта выполните команды в PowerShell.

```powershell
docker build -t product-category:v2 .
docker run -d --name product-category-api -p 127.0.0.1:8001:8000 product-category:v2
docker logs product-category-api
```

После сообщения `Application startup complete` выполните `.\.venv\Scripts\python.exe scripts/check_docker.py`. Скрипт проверяет четыре ответа на порту 8001 и обновляет [smoke.json](artifacts/docker/smoke.json). Контейнер можно остановить командой `docker stop product-category-api`. [Подробности сборки](artifacts/docker/README.md).

[GitHub Actions](.github/workflows/ci.yml) запускает тесты и проверку качества при push и pull request. Для ручного запуска откройте **Actions → ML quality CI → Run workflow**. Метрики видны в сводке, а файлы доступны в артефакте `evaluation`. [Пример успешного запуска](artifacts/ci/README.md).


