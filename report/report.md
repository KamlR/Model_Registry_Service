## Цель работы
Спроектировать и реализовать model registry с нуля.

## Имеем на старте
Пойдём от точки возникновения идеи создания model registry.
Дано несколько ML-команд, которые обучают модели и складывают их в директорию на определенную машинку.  

Текущее состояние хаоса представляет собой примерно такую структуру:
```
models/
models/mlds_1/my_model_v1/
models/mlds_3/sft_modell_v_123/
models/mlds_180/model_v1_v0_with_rank_dataset_0/
models/mlds_180/model_v1_v0_with_rank_dataset_1/
models/mlds_180/model_v1_v0_without_rank_dataset_0/
models/mlds_180/model_v1_v0_without_rank_dataset_1/
```

## Проблемы текущего подхода

Чтобы понять какие есть проблемы - надо понять, какая структура и данные сейчас доступны.
У нас есть компания "A", которая занимается обучением моделей. Отдел ML создал на некоторой машине папку models, куда каждая команда будет складывать свои модели. Т.е мы видим, что каждая команда создаёт себе папку в models, куда кладёт свои модели с нужными названиями. Каждое название так или иначе отражает версию и примерное описание данных модели. 
В целом то вроде и неплохо:
- есть централизованное место для хранения моделей
- есть структура, которой придерживаются команды
- неймингы отражают смысл

Самое время поискать минусы. Ниже я опишу все минусы, которые пришли мне в голову.

**О проблемах**
- Всё хранится на одном сервере. Если по какой-то причине он станет не доступен, то мы просто потеряем доступ к данным (на некоторое время или навсегда).
- Все имеют доступ ко всему. Если папку models кто-то случайно удалит, то все данные пропадут, так же как и в случае удаления файла с моделью. Команда по ошибке может положить свою модель не в тут папку, а потом просто её потерять. В общем держится всё на идеальной точности, которой не существует.
- Очень мало информации о самой моделе. Мы храним исключительно саму модель. Нет информации о датасете, о метриках, стадии, на которой модель находится (prod, dev). 

## Функциональные требования к mvp model registry

### Требования для пользователей и команд
В блоке "Описание API" описаны все ручки, поэтому там более структурированные требования, тут просто в общем, что и как хотим.
#### Пользователи
Система должна поддерживать сущность User:
id, email (unique), password_hash, is_active, is_superuser, created_at.
#### Аутентификация
- Система должна поддерживать аутентификацию по email + password и выдачу JWT access token.
- Токен используется для всех защищённых ручек.
- Токен содержит как минимум: user_id и признак is_superuser.
#### Команды
- Система должна поддерживать сущность Team:
  id, name (unique), description, created_at.
#### Членство и роли в командах
- Система должна поддерживать связь TeamMember между User и Team:
  team_id, user_id, role (admin|member|viewer), added_at.
- Один пользователь может состоять в нескольких командах с разными ролями.
#### Управление командами и пользователями (MVP governance)
- Система должна позволять создание команды только пользователю с правами system admin (is_superuser=true).
- Система должна позволять создание пользователя только system admin (MVP упрощение).
- Система должна позволять system admin:
  - добавлять пользователя в команду,
  - менять роль пользователя в команде.
### Требования для моделей и версий
#### Model (линейка модели)
- Система должна позволять членам команды создавать сущность Model — логическую “папку” под одну задачу (например price_flat_prediction).
- Model принадлежит конкретной команде.
- Уникальность: team_id + model_name.
#### Регистрация ModelVersion
- Система должна поддерживать сущность ModelVersion — конкретный результат обучения (v0, v1, …), содержащий:
  - version (int, автоинкремент внутри одной Model),
  - artifact_uri (ссылка на артефакт в object storage),
  - метаданные: framework, dataset_name, dataset_version, metrics (json), params (json),
  - created_by, created_at,
  - признак is_archived (логическое архивирование).

### Требования к загрузке артефактов в S3 (presigned flow)
#### Получение presigned URL для загрузки
- Система должна предоставлять endpoint для получения presigned PUT URL для загрузки артефакта версии модели:
  - Registry сам формирует безопасный s3_key и artifact_uri
  - Возвращает:upload_url (куда загружать), artifact_uri (что будет записано в реестр), version (зарезервированный номер версии), upload_token (подтверждение прав и параметров загрузки).
#### Прямая загрузка артефакта в S3
- Система предполагает, что клиент загружает артефакт напрямую в S3/MinIO по upload_url.
- Registry API не является прокси для файлов.
#### Finalize/Commit версии
Система должна предоставлять endpoint “finalize”, который:
- принимает upload_token и метаданные версии,
- валидирует токен (team/model/version/key),
- проверяет наличие объекта в S3 (HEAD),
- оздаёт запись ModelVersion в БД,
- фиксирует событие в audit log.
### Требования к lifecycle (prod/dev/staging)
#### Stage pointers
- Система должна поддерживать стадии модели: dev, staging, prod (минимум).
- Для каждой Model и каждого stage хранится указатель на одну ModelVersion (или пусто).
#### Promote
- Система должна предоставлять операцию promote:
  - назначение model_version на stage (prod/dev/staging).
Для MVP: promote разрешён роли admin внутри команды (и system admin).
#### Получение версии по stage
Система должна предоставлять получение текущей версии на stage:
вернуть номер версии и artifact_uri (для инференса/выкатки).
### Требования к доступу и изоляции
#### Изоляция по командам
- Пользователь может управлять моделями только в рамках команд, где он состоит.
- Просмотр/листинг моделей и версий доступен членам команды (включая viewer).
- Запись (создание модели, upload-url, finalize) доступна admin/member.
- Promote доступен admin.
#### Проверка прав на каждом запросе
- Каждая защищённая операция должна проверять:
  - JWT токен валиден,
  - пользователь имеет доступ к team/model,
  - роль позволяет выполнять действие.
### Требования к каталогу и просмотру
#### Листинг моделей
- Система должна предоставлять список моделей команды.
#### Листинг версий модели
- Система должна предоставлять список версий модели с метаданными.
### Аудит действий
#### Audit log
- Система должна сохранять в audit log ключевые действия:
  - CREATE_MODEL
  - REQUEST_UPLOAD_URL 
  - FINALIZE_VERSION (REGISTER_VERSION)
  - PROMOTE_STAGE
- изменения ролей/добавление в команду 
- Каждая запись должна содержать:
  - actor_id
  - action
  - объект (model_id, version_id)
  - payload (json)
  - timestamp

## Нефункциональные требования к mvp model registry
1. Быстрое время отклика для основных операций. 
2. Эффективность хранения артефактов. Должна быть реализована «ленивая» загрузка — метаданные хранятся в БД, а большие бинарные файлы — в объектном хранилище (S3, MinIO, Azure Blob).
3. Целостность данных (Data Integrity). Система должна гарантировать, что ссылка на артефакт модели и метаданные в БД всегда согласованы. Если файл не загрузился в S3, запись в БД не должна создаваться (транзакционность на уровне приложения).
4. Аутентификация (Authentication): Базовый уровень — все запросы к API должны требовать валидный API-ключ или JWT-токен. Без открытого доступа из внутренней сети.
5. Изолированность команд и права доступа. У пользователей должны задаваться права доступа на работу в команде. Только чтение, только просмотр и тд.

## Архитектура системы
Для реализации использовался Python + FastAPI.

Системы состоит из 3 компонентов:
- Registry API. Внутри он содержит три слоя: routes, services и repository.
- Postgres. База данных для хранения юзеров, команд, данных по моделям, их версии (ER-диаграмма представлена в пункте ниже)
- S3. Объектное хранилище для моделей. 
    1. Пользователь хочет загрузить новую версию модели.
    2. Отправляет запрос на /models/{model_id}/versions/upload-url для получения preload ссылки.
    3. По полученной с сервера ссылке грузит модель в S3.
    4. Далее на /models/{model_id}/versions/finalize грузит уже версию модели, данные которые сохраняются в ModelVersion.

![alt text](model_registry_arch.jpg)

## API и схема БД

ER-диаграмма в формате кода представлена ниже.
Для наглядного отображения скопируйте код ниже и вставьте в 
```
https://dbdiagram.io/home
```

```
Table users {
  id uuid [pk]
  email varchar [unique, not null]
  password_hash varchar [not null]
  created_at timestamp
}

Table teams {
  id uuid [pk]
  name varchar [unique, not null]
  description text
  created_at timestamp
}

Table team_members {
  id uuid [pk]
  user_id uuid [not null]
  team_id uuid [not null]
  role varchar  // admin | member | viewer
  added_at timestamp
}

Table models {
  id uuid [pk]
  name varchar [not null]
  team_id uuid [not null]
  description text
  created_at timestamp

  Indexes {
    (team_id, name) [unique]
  }
}

Table model_versions {
  id uuid [pk]
  model_id uuid [not null]
  version int [not null]
  artifact_uri varchar [not null]
  artifact_checksum varchar

  framework varchar
  dataset_name varchar
  dataset_version varchar

  metrics json
  params json

  created_by uuid
  created_at timestamp
  is_archived boolean

  Indexes {
    (model_id, version) [unique]
  }
}

Table model_stages {
  id uuid [pk]
  model_id uuid [not null]
  stage varchar // dev | staging | prod
  version_id uuid
  updated_by uuid
  updated_at timestamp

  Indexes {
    (model_id, stage) [unique]
  }
}

Table audit_logs {
  id uuid [pk]
  actor_id uuid
  action varchar
  model_id uuid
  version_id uuid
  payload json
  created_at timestamp
}

Ref: team_members.user_id > users.id
Ref: team_members.team_id > teams.id

Ref: models.team_id > teams.id

Ref: model_versions.model_id > models.id
Ref: model_versions.created_by > users.id

Ref: model_stages.model_id > models.id
Ref: model_stages.version_id > model_versions.id
Ref: model_stages.updated_by > users.id

Ref: audit_logs.actor_id > users.id
Ref: audit_logs.model_id > models.id
Ref: audit_logs.version_id > model_versions.id
```

Если вдруг не получилось отобразить ER-диаграмму, то вот картинка:
![alt text](<Снимок экрана 2026-02-25 в 22.52.27.png>)


### Краткое описание таблиц
1. User. Это пользователи системы. Есть is_superuser поле, это заранее заданный пользователь в бд, который может выдавать доступы другим.

2. Team. Команды, которые есть в системе. Команда обладает изолированным окружением моделей. В команду можно добавлять участников с разными ролями ("admin", "member", "viewer"). Один пользователь может быть участников нескольких команд.

3. TeamMember. Характеристика участника команды. Почему только User недостаточно? Так как мы хотим предоставить возможность юзерам быть частью разных команд с разными правами доступа.

4. Model. Таблица которое описывает абстрактное понятие модели, над которой ведётся работа. Внутри Model создаются версии модели. Допустим model - это model_flat_prediction. Т.е команда работает над моделью предсказания цены на квартиру. Внутри model_flat_prediction можно создавать различные версии модели.

5. ModelVersion. Таблица версий Model с кучей данных по ней.

6. ModelStage. Хранит информации об этапе модели. dev | staging | prod.

7. AuditLog. Хранит данные о действиях пользователей с моделями.


### Описание API

Ручки хранятся в папке routes.

**routes/auth:** 
- POST /login - авторизация пользователя по заранее полученным логину и паролю.

**routes/user_teams:**
-  POST /create_user - выдача доступа новому пользователю. доступ может выдавать только пользователь с правами is_superuser = True.
- POST /teams - создание команды. создавать команду может только пользователь с правами is_superuser = True.
- POST /teams/{team_id}/members. добавление участника в команду. добавлять участника может только пользователь с правами is_superuser = True.
- PATCH /teams/{team_id}/members/{user_id}/role. изменение роли пользователя в команде. возможные роли - ("admin", "member", "viewer"). роль может менять только пользователь с правами is_superuser = True.

**routes/user_teams:**
- POST /models - создание понятия модели в команде, куда далее будут сохраняться версии. нужен либо is_superuser = True, либо доступ на запись у юзера.
- GET /teams/{team_id}/models - получения списка всех моделей команды. нужны права на чтение.
- POST /models/{model_id}/versions - создание новой версии модели. этот роут предполагает, что artifact_uri был самостоятельно получен. ниже будет описан ещё один роут, где artifact_uri выдаёт система. Создавать версию может либо суперюзер, либо юзер с правами записи в конкретной команде.
- GET /models/{model_id}/versions - получение всех версий модели. нужны права на чтение.
- POST /models/{model_id}/stages/{stage} - обновление этапа, на которой находится модель (dev, stage, prod). Нужно права суперюзера, либо админа.
- POST /models/{model_id}/versions/upload-url - получение ссылки для загрузки модели в S3. Изолируем работу с объектным хранилищем на сервере. Нужна роль суперюзера или права на запись.
- POST /models/{model_id}/versions/finalize. Запись данных о загруженной версии модели. Перед записью данных в бд, проверяется, что данные загружены в S3. В этой ручке используется upload_token, который выдаётся в прошлом роуте.

