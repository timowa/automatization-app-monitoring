# Мониторинг хоста и Docker v0.1.0

[English documentation](README.md)

Стек мониторинга одного Linux-хоста и его Docker-контейнеров. Подходит для приложений на любом языке и работает независимо от их Docker-сетей и инструментирования.

## Архитектура

| Сервис | Официальный образ | Назначение | RAM | Ядра CPU |
| --- | --- | --- | ---: | ---: |
| Grafana | `grafana/grafana:13.4.0-ubuntu` | Дашборды и PromQL в Explore | 256 MiB | 0,50 |
| Prometheus | `quay.io/prometheus/prometheus:v3.17.0` | Сбор собственных метрик и метрик двух экспортёров каждые 30 секунд | 384 MiB | 0,75 |
| Node Exporter | `quay.io/prometheus/node-exporter:v1.13.1` | Метрики Linux-хоста | 64 MiB | 0,25 |
| cAdvisor | `ghcr.io/google/cadvisor:v0.61.1`, закреплён по digest | CPU, рабочий набор памяти, сетевой трафик и время последнего наблюдения контейнеров | 128 MiB | 0,50 |

Grafana, Prometheus и cAdvisor подключены к внутренней Docker-сети. Grafana обращается к Prometheus по имени сервиса. Node Exporter использует сетевое пространство имён хоста для сбора счётчиков его интерфейсов и слушает только IP шлюза сети мониторинга. Prometheus получает адрес шлюза через запись Compose в `/etc/hosts`. Отдельный мост с одним участником, Grafana, нужен для публикации порта на `127.0.0.1:3000`. Docker Engine применяет проброс порта при наличии подключения к сети без `internal`. [Обсуждение Docker Engine](https://github.com/moby/moby/discussions/53256)

Grafana автоматически подключает источник Prometheus и дашборды **Overview**, **Infrastructure Dashboard** и **Docker Containers Dashboard**. Дашборды разработаны для этого репозитория, все панели используют реальные запросы к Prometheus.

## Системные требования

- Ubuntu 24.04 LTS, ядро Linux 6.8, 2 vCPU и 4 GB RAM. Нужен запас дискового пространства для образов, логов, базы Grafana, WAL и уплотнения блоков Prometheus.
- Rootful Docker Engine с cgroup v2, драйвером cgroup `systemd`, хранилищем образов containerd и снапшоттером `overlayfs`. Корневой каталог Docker — `/var/lib/docker`. Используйте поддерживаемый Docker Engine с исправлением публикации на localhost из версии 28 и целевой Docker Compose v5.8.x.
- Локальный доступ к Docker, OpenSSL, curl, SSH с разрешённым локальным перенаправлением и свободный порт 3000. Политика файрвола хоста должна пропускать трафик Prometheus к шлюзу мониторинга на TCP 9100 и блокировать доступ к этому адресу с недоверенных сетей, у которых есть маршрут к мосту. Правила публикации портов Docker не управляют слушателем в сетевом пространстве хоста.

Перед запуском проверьте окружение:

```bash
uname -r
docker compose version
docker info --format '{{.Driver}} {{.CgroupDriver}} {{.CgroupVersion}} {{.DockerRootDir}}'
sudo test -S /var/run/docker.sock
sudo test -S /run/containerd/containerd.sock
ip -4 route
```

Ожидаемые значения Docker — `overlayfs systemd 2 /var/lib/docker`. Если Docker использует другой сокет containerd, проверьте его и укажите путь в `CONTAINERD_SOCKET` в файле `.env`. [Хранилище containerd](https://docs.docker.com/engine/storage/containerd/) · [Публикация портов Docker](https://docs.docker.com/engine/network/port-publishing/)

## Первый запуск

Выполните из корня репозитория на целевом Linux-хосте. Создайте начальный пароль один раз и сохраните его в менеджере паролей. Смонтированный файл должен читаться Grafana под UID 472.

```bash
cp -n .env.example .env
install -d -m 0700 secrets
(umask 077; set -o noclobber; openssl rand -hex 32 > secrets/grafana_admin_password)
sudo chown 472 secrets/grafana_admin_password
sudo chmod 0400 secrets/grafana_admin_password
docker compose config --quiet
docker compose pull
docker compose up -d --wait --wait-timeout 120
docker compose ps
curl -fsS http://127.0.0.1:3000/api/health
```

Прочитайте сгенерированный пароль локально командой `sudo cat secrets/grafana_admin_password` и войдите под пользователем `admin`. Файл задаёт начальный пароль при создании базы Grafana. Для существующей базы меняйте пароль в самой Grafana. Файл требуется при старте контейнера. Защитите его и резервные копии базы.

На рабочей станции откройте туннель, подставив SSH-пользователя и адрес или псевдоним сервера:

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:3000:127.0.0.1:3000 SSH_USER@SSH_HOST
```

Откройте [Grafana](http://127.0.0.1:3000). После двух и более опросов проверьте Overview, список сетевых интерфейсов хоста и метрики CPU, памяти и трафика хотя бы одного активного контейнера в bridge-сети. Проверьте конфигурацию на стенде с таким же окружением Ubuntu перед использованием в production.

## Переменные окружения

| Переменная | Назначение |
| --- | --- |
| `GRAFANA_MEM_LIMIT`, `PROMETHEUS_MEM_LIMIT`, `NODE_EXPORTER_MEM_LIMIT`, `CADVISOR_MEM_LIMIT` | Жёсткие лимиты памяти Docker. Суффикс `m` задаёт MiB. |
| `GRAFANA_CPUS`, `PROMETHEUS_CPUS`, `NODE_EXPORTER_CPUS`, `CADVISOR_CPUS` | Квоты CPU в ядрах для каждого контейнера. |
| `MONITORING_SUBNET`, `MONITORING_GATEWAY` | Частная подсеть Docker и доступный адрес из неё. При пересечении с локальным маршрутом или сетью Docker измените оба значения. Для пересоздания сети выполните `docker compose down`, затем `docker compose up -d`. |
| `CONTAINERD_SOCKET` | Абсолютный путь на хосте к сокету containerd, который использует Docker. |

Начальные лимиты рассчитаны на небольшой хост с умеренной сменяемостью контейнеров. Перед изменением лимитов проверьте `docker stats --no-stream`, число активных рядов и ошибки сбора в Prometheus.

## Данные, обновление и удаление

Именованный том `grafana_data` содержит базу и локальные данные Grafana. Том `prometheus_data` содержит TSDB Prometheus. Действует первый достигнутый порог хранения блоков — **15 дней** или **2 GB** в двоичных единицах Prometheus. Фактическое использование диска может превысить порог за счёт WAL, активного блока и уплотнения. Docker хранит до трёх файлов логов по 10 MB на контейнер до сжатия. [Хранилище Prometheus](https://prometheus.io/docs/prometheus/latest/storage/)

Для согласованной файловой копии остановите сервисы и сделайте резервную копию обоих томов. Защитите копию и сохраните соответствующую Git-ревизию конфигурации. Перед обновлением изучите release notes и бюллетени, обновите теги и связанные digest в `compose.yaml`, проверьте конфигурацию и запустите её на стенде. Для обновления используйте `docker compose pull` и `docker compose up -d --wait`. Если миграция базы мешает откату, восстановите совместимую резервную копию.

Команда `docker compose down` удаляет контейнеры и сеть, сохраняя данные. Для намеренного удаления обеих баз и истории метрик используйте `docker compose down --volumes`. При выводе из эксплуатации удалите локальные секреты и `.env` отдельно.

## Безопасность и покрытие метрик

- В Grafana отключены анонимный доступ, самостоятельная регистрация, отправка статистики, автоматическая установка плагинов, управление плагинами через интерфейс и встроенные плагины Jaeger и Tempo. Источник данных Prometheus поставляется в выбранном образе и настраивается локально. Пароль передаётся через файловый Compose secret. В standalone Compose защита секрета зависит от владельца и разрешений файла на хосте. [Источник данных Prometheus в Grafana](https://grafana.com/docs/grafana/latest/datasources/prometheus/)
- Все сервисы сбрасывают capabilities по умолчанию, используют корневую файловую систему только для чтения и запрещают повышение привилегий. cAdvisor работает как root в cgroup namespace хоста с `DAC_READ_SEARCH` и `SYS_PTRACE` для чтения путей хоста и счётчиков сети через procfs. Корень хоста, sysfs, сокеты Docker и containerd смонтированы только для чтения. Они раскрывают файлы хоста и привилегированные API. Read-only монтирование сокетов допускает API-вызовы, включая изменение состояния. Компрометация cAdvisor может означать компрометацию хоста. [Поверхность атаки Docker Daemon](https://docs.docker.com/engine/security/#docker-daemon-attack-surface)
- Node Exporter запускается от непривилегированного пользователя образа. Корень хоста подключён только для чтения с `rslave` для видимости новых точек монтирования. Пространства PID и сети хоста обеспечивают сбор счётчиков процессов и трафика хоста. Подключайте к мосту мониторинга только доверенные сервисы.
- В cAdvisor задан пустой список разрешённых переменных окружения и отключена публикация произвольных меток. Docker Inspect всё равно может вернуть cAdvisor конфигурацию контейнера, в том числе переменные окружения. Prometheus сохраняет заданные семейства метрик и ожидаемые метки cAdvisor, включая имя контейнера и ID cgroup. Имена контейнеров, устройств и пути точек монтирования могут содержать внутренние сведения.
- Состояние контейнера определяется по свежести наблюдения. При остановке контейнер исчезает, а отсутствие метрики также может означать сбой сбора. Успешный HTTP-опрос сам по себе не подтверждает работу Docker handler. Сетевые счётчики относятся к пространству имён. При совместном использовании пространства счётчики могут быть общими или отсутствовать для отдельных контейнеров.
- Сбор использования файловой системы контейнеров выключен, чтобы снизить I/O и обойти известную проблему пути снапшоттера. Использование диска и I/O хоста собирает Node Exporter. Панель количества процессов показывает процессы хоста. [cAdvisor issue #3976](https://github.com/google/cadvisor/issues/3976)

## Проверка версий и уязвимостей

Официальные релизы и бюллетени проверены **16 декабря 2026 года**. Grafana 13.4.0 включает исправление CVE-2026-88965. Бюллетень CVE-2026-89048 относится к плагину Jaeger. Не подключайте его к этому стеку. Prometheus 3.17.0 содержит исправления CVE-2026-111943, CVE-2026-78661 и CVE-2026-97045. На страницах проектов Node Exporter и cAdvisor опубликованных бюллетеней не было. Покрытие системных пакетов и транзитивных зависимостей требует сканирования образов. CI формирует отчёт Trivy о находках высокой и критической серьёзности. [Бюллетени Grafana](https://grafana.com/security/security-advisories/) · [Релиз Prometheus](https://github.com/prometheus/prometheus/releases/tag/v3.17.0) · [Релиз Node Exporter](https://github.com/prometheus/node_exporter/releases/tag/v1.13.1) · [Бюллетени Node Exporter](https://github.com/prometheus/node_exporter/security/advisories) · [Релиз cAdvisor](https://github.com/google/cadvisor/releases/tag/v0.61.1) · [Бюллетени cAdvisor](https://github.com/google/cadvisor/security/advisories)

В тот же день Trivy 0.77.0 проверил закреплённые образы Linux amd64. В таблице приведено число уникальных CVE по уровню серьёзности.

| Образ | Высокая | Критическая | Находки |
| --- | ---: | ---: | --- |
| Grafana Ubuntu | 3 | 0 | Ubuntu glibc (CVE-2026-136270) и поставляемый плагин Tempo. Tempo отключён в конфигурации. В стандартном Alpine-образе тот же сканер нашёл пять CVE высокой серьёзности. |
| Prometheus | 0 | 0 | На этих уровнях сканер не нашёл CVE. |
| Node Exporter | 0 | 0 | На этих уровнях сканер не нашёл CVE. |
| cAdvisor | 13 | 0 | Пакеты Alpine, стандартная библиотека Go и зависимости, включая gRPC и `golang.org/x/net`. |

Перед запуском в production оцените оставшиеся находки, особенно для cAdvisor из-за доступа к файлам хоста и API среды выполнения. Повторите сканирование по закреплённым digest на архитектуре развёртывания. Выбранный образ Grafana содержит плагин Prometheus и позволяет развернуть источник данных без загрузки плагина при старте.

## Диагностика и CI

```bash
docker compose ps
docker compose logs --tail=100 grafana prometheus node-exporter cadvisor
docker compose exec -T prometheus promtool query instant http://127.0.0.1:9090 'up'
docker compose exec -T prometheus promtool query instant http://127.0.0.1:9090 'container_last_seen'
docker compose exec -T prometheus promtool query instant http://127.0.0.1:9090 'node_network_receive_bytes_total'
```

- Если Node Exporter не может привязаться к адресу или Prometheus не получает данные, проверьте адрес шлюза сети мониторинга, маршруты, занятость порта и правила INPUT хоста. Сравните интерфейсы с `ip -s link`.
- Если cAdvisor доступен, а рядов Docker нет, проверьте логи, подключение обоих сокетов и соответствие экземпляра containerd и драйвера cgroup. Если отсутствуют только сетевые метрики, проверьте контейнер в bridge-сети, ограничения procfs и журналы AppArmor/audit.
- Если Grafana не проходит healthcheck, проверьте владельца и разрешения файла секрета. При пустых панелях используйте Explore или запросы выше. Для ошибок превышения лимита смотрите `scrape_samples_post_metric_relabeling` и логи Prometheus.
- При перезапусках проверьте OOM и потребление памяти. При высокой нагрузке может потребоваться больше памяти или сокращение числа рядов. Healthcheck показывает состояние сервиса. Сам по себе статус unhealthy не вызывает перезапуска.

GitHub Actions проверяет YAML, JSON дашбордов, конфигурацию через Compose v5.8 и `promtool` из того же образа Prometheus, сканирует историю Git через Gitleaks и формирует отчёт по уязвимостям образов. Проверку конфигурации Prometheus можно повторить вручную:

```bash
docker compose --env-file .env.example config --quiet
docker compose --env-file .env.example run --rm --no-deps --entrypoint /bin/promtool \
  prometheus check config /etc/prometheus/prometheus.yml
```

## Автопубликации vk19

Русский обзор [«Автопубликации · vk19»](http://127.0.0.1:3000/d/vk19/avtopublikacii-vk19)
доступен в существующей Grafana. Подключение рабочего Laravel описано в
[инструкции vk19](prometheus/vk19/README.md).
