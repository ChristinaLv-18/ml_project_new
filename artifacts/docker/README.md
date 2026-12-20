# Запуск сервиса в Docker

20 декабря 2026 года на Windows собран образ `product-category:v2` для Linux (amd64). В Docker Desktop использовался Docker Engine 29.10.2. У образа короткий ID `5f4331e2c8e6`, у запущенного контейнера - `ca42d720fc60`. Порт 8000 внутри контейнера доступен на компьютере по адресу `127.0.0.1:8001`.

[Версия Docker](01-docker-version.webp) · [Сборка образа](02-build.webp) · [Запуск контейнера и полный ID образа](03-container.webp)

При сборке [Dockerfile](../../Dockerfile) запускает обучение и оценку модели. Если вариант `candidate` не проходит проверку качества, сборка прерывается. При запуске контейнера FastAPI загружает модель, опубликованную внутри образа.

В этом сценарии модель обучается отдельно от запуска с MLflow на Windows. У нее может быть другой идентификатор. В ответе `/version` поля `run_id` и `registry_version` могут быть пустыми, поскольку сборка выполняется без `--tracking`.

## Как воспроизвести

В корне проекта выполнить команды в PowerShell. Если контейнер с таким именем уже работает, перейти к проверке API.

```powershell
docker build -t product-category:v2 .
docker run -d --name product-category-api -p 127.0.0.1:8001:8000 product-category:v2
docker logs product-category-api
docker image inspect product-category:v2 --format '{{.Id}}'
```

После сообщения `Application startup complete` запустить [проверку API](../../scripts/check_docker.py) из окружения проекта с установленными зависимостями из `requirements.txt`.

```powershell
python scripts/check_docker.py
```

| Запрос | Ожидаемый результат |
| --- | --- |
| `GET /health` | HTTP 200 и статус `ok` |
| `GET /version` | HTTP 200, вариант `candidate` и идентификатор модели |
| `POST /predict` для товара «Сухой корм для кошек 2 кг» | HTTP 200, категория `pet`, уверенность от 0 до 1 и та же версия, что в `/version` |
| `POST /predict` с пустым названием | HTTP 422 без категории |

Скрипт сверяет идентификаторы обоих POST-запросов в теле ответа и заголовке `x-request-id`. После успешной проверки он записывает идентификаторы образа и контейнера, время проверки и ответы API в `artifacts/docker/smoke.json`. Повторный успешный запуск обновляет этот файл.

Остановить контейнер можно командой `docker stop product-category-api`, снова запустить - `docker start product-category-api`.
