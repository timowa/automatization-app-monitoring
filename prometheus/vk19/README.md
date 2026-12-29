# vk19 · мониторинг продакшена

## Установка на VPS и автодеплой

На самом сервере используйте `compose.yaml`, `compose.vk19.yaml` и
`compose.vk19-vps.yaml`. Локальные экспортёры получают метки `host=vk19` и
`environment=production`. Grafana обращается к `loki:3100` по существующей
сети `vk19-monitoring_query`. SSH нужен только для доступа браузера к Grafana.
Для метрик Laravel заранее подготовьте файлы из раздела «Включение».
Файлы секретов и данные именованных томов остаются на сервере.

GitHub Actions после проверок продвигает текущий коммит `master` в
`deploy/vps`. Служба на VPS примерно раз в 90 секунд проверяет совпадение
веток и применяет только обновления fast-forward из чистого рабочего каталога.
Права записи в master и deploy/vps дают возможность выполнить код на VPS.
Ограничьте запись в эти ветки доверенными участниками. Ключ VPS в GitHub не нужен.

Установка из проверенной копии под root на VPS, включая обновления самой службы:

```bash
install -m 0755 deploy/update.sh /usr/local/sbin/vk19-monitoring-update
install -m 0644 deploy/vk19-monitoring.{service,timer} /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now vk19-monitoring.timer
journalctl -u vk19-monitoring.service -n 100
```

Для первого запуска на новой машине из каталога
`/opt/automatization-app/automatization-app-monitoring` выполните
`docker compose -f compose.yaml -f compose.vk19.yaml -f compose.vk19-vps.yaml up -d --wait`.
Успех Actions означает публикацию проверенной версии. Фактический результат
развёртывания показывает журнал службы. При ошибке проверки служба возвращает
предыдущую версию и блокирует повтор того же SHA в `runtime/rejected-revision`.
После устранения внешней причины очистите этот файл и запустите
`systemctl start vk19-monitoring.service`. Новый SHA проверяется автоматически.

Запустите `bash scripts/test.sh` для автономной проверки и
`python3 scripts/check-dashboard.py --live` на VPS для проверки запросов через
контейнер Grafana после двух опросов. Проверка выводит число рядов без текстов
журнала. Таблицы детализации без ID показывают последние события за период.

## Сбор с отдельного компьютера

[Дашборд Grafana](http://127.0.0.1:3000/d/vk19/avtopublikacii-vk19) показывает
доступность GET /metriks, ресурсы Linux в области видимости PHP, очередь,
состояния публикаций и агрегаты вебхуков. Источник Grafana использует
`http://prometheus:9090` в сети Compose. Интервал опроса 30 секунд.
Остановка Docker, выключение компьютера и потеря связи оставляют разрывы в истории.

## Включение

1. Получите у владельца подтверждённое имя рабочего HTTPS-хоста и выделенный
   `METRICS_TOKEN`. Владелец включает маршрут и запись счётчиков при развёртывании
   Laravel, обновляет кеши конфигурации и маршрутов и перезапускает процессы FPM
   и очереди. Без токена маршрут отвечает 404.
2. Из корня репозитория выполните `mkdir -p runtime` и скопируйте
   `prometheus/vk19/scrape.example.yml` в `runtime/vk19-scrape.yml`.
   Замените `vk19.example.invalid:443` на подтверждённый хост с портом.
   Оставьте одну цель на общую базу и файл счётчиков.
3. Сохраните значение токена без префикса Bearer в
   `secrets/vk19_metrics_token` через редактор или менеджер секретов.
   Каталог `secrets/` и `runtime/` исключены из Git. Ограничьте доступ
   к каталогу `secrets/` на компьютере и проверьте, что файл читается
   непривилегированным пользователем Prometheus внутри контейнера. Compose
   монтирует файл только в Prometheus, с исходными правами файла.
4. Проверьте DNS, VPN и сертификат HTTPS со стороны Docker. При включённом
   маршруте ожидается 401 на GET /metriks без заголовка Authorization.
   При ошибке TLS исправьте доверенную цепочку или доступ к домену.
   Проверка сертификата включена, перенаправления выключены.
5. Проверьте настройки и пересоздайте Prometheus с тем же томом.

   ```sh
   docker compose -f compose.yaml -f compose.vk19.yaml config --quiet
   docker compose -f compose.yaml -f compose.vk19.yaml run --rm --no-deps \
     --entrypoint /bin/promtool prometheus check config /etc/prometheus/prometheus.yml
   docker compose -f compose.yaml -f compose.vk19.yaml up -d --no-deps prometheus
   ```

6. Из контейнера проверьте цель `vk19` в API Prometheus
   (`GET http://127.0.0.1:9090/api/v1/targets`). Убедитесь, что после передачи
   Bearer Prometheus успешно разбирает ответ и `up{job="vk19"}` равен 1
   два опроса подряд. Проверьте четыре серии
   `vk19_collector_up{job="vk19",collector=~"server|queue|tasks|webhooks"}`
   со значением 1. При наличии защищённого средства для получения ответа
   передайте тело по stdin в `docker compose exec -T prometheus promtool check metrics`.
   Следите за `scrape_duration_seconds{job="vk19"}`. Если запрос к агрегатам дорогой,
   увеличьте интервал опроса и пересмотрите правило на два последовательных замера.
7. Откройте дашборд и проверьте фильтр экземпляра Laravel. Пустая очередь
   показывает нулевой возраст. Пропущенный сбор показывает отсутствие данных.
   Счётчики вебхуков ведутся с момента создания файла Laravel. Для выбранного
   периода Prometheus оценивает прирост, включая поправку на сбросы.

## Правила и проверки

Пороговые значения и длительность задаются в [rules.yml](rules.yml).
Правила загружаются при подключении дополнительного Compose-файла.
Недоступность учитывает исчезновение единственной цели. При мониторинге
нескольких независимых баз понадобится явное сопоставление ожидаемых целей.
Правила исполняет локальный Prometheus. Доставка уведомлений не настроена.

```sh
docker compose config --quiet
docker compose run --rm --no-deps --entrypoint /bin/promtool \
  prometheus check config /etc/prometheus/prometheus.yml
docker compose run --rm --no-deps --entrypoint /bin/promtool \
  -v "$PWD/prometheus/vk19:/vk19:ro" prometheus check rules /vk19/rules.yml
docker run --rm --network none --read-only --tmpfs /tmp \
  -v "$PWD/prometheus/vk19:/vk19:ro" --entrypoint /bin/promtool \
  "$(docker compose config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["services"]["prometheus"]["image"])')" \
  test rules /vk19/rules.test.yml
```

## Метрики сервера и журнал через SSH

Сервис `vk19-tunnel` использует выделенный ключ Ed25519 для `sftpuser@24it.biz`.
В локальном `.env` задайте `VK19_SSH_USER=sftpuser` (порт по умолчанию 22).
Ключ хранится в `secrets/vk19_ssh_key` с правами 0600. Не передавайте его в Git или GitHub Actions.
На сервере разрешены только запросы чтения к фиксированным источникам. Для каждого
HTTP-соединения tcpsvd запускает команду `node`, `cadvisor` или `loki` через общее
SSH-соединение. Ключ не допускает обычные перенаправления -L, оболочку или SFTP.

Для установки или отзыва ключа в репозитории приложения выберите
GitHub Actions → VK19 monitoring → Run workflow → master → `grant` или `revoke`.
Поле `collector_public_key` принимает второе поле публичного ключа
(`awk '{print $2}' secrets/vk19_ssh_key.pub`). Перед заменой остановите туннель,
чтобы закрыть действующее соединение. После отзыва старого ключа и установки нового
пересоздайте только сервис `vk19-tunnel` с теми же тремя файлами Compose.

В `secrets/vk19_known_hosts` поместите одну доверенную запись с открытым
ключом хоста в форме `24it.biz ssh-ed25519 …`. Для нестандартного порта
используется тот же псевдоним ключа хоста. Проверьте отпечаток команды
`ssh-keygen -lf secrets/vk19_known_hosts` по независимому доверенному
источнику. Ожидается
`SHA256:Qe9k9SnB0fU/AX/lBGOzjxVyU5ZU4UQUYXUHApYW1U4`. Сервис проверяет этот
отпечаток перед подключением. Каталог `secrets/` исключён из Git.

В корне проекта выполните:

```sh
vk19_compose() {
  docker compose -f compose.yaml -f compose.vk19.yaml -f compose.vk19-remote.yaml "$@"
}
vk19_compose config --quiet
vk19_compose run --rm --no-deps --entrypoint /bin/promtool   prometheus check config /etc/prometheus/prometheus.yml
vk19_compose up -d --no-deps --build vk19-tunnel prometheus grafana
```

Дождитесь двух опросов с интервалом 30 секунд. Проверьте `health` и
`lastScrape` для `vk19`, `vk19-node`, `vk19-cadvisor` и `vk19-tunnel`.

```sh
vk19_compose exec -T prometheus wget -qO- http://127.0.0.1:9090/api/v1/targets
vk19_compose exec -T grafana curl -fsS --max-time 8 http://vk19-tunnel:13100/ready
vk19_compose restart vk19-tunnel
```

После перезапуска проверьте готовность Loki и следующие опросы экспортёров.
Для проверки доставки откройте [Explore](http://127.0.0.1:3000/explore),
выберите источник «Журнал vk19» и интервал в пределах последних семи суток.

```logql
{job="vk19-monitoring",environment="production",host="vk19"} | json | event_name="monitoring.probe" | __error__=""
```

В [дашборде vk19](http://127.0.0.1:3000/d/vk19/avtopublikacii-vk19)
нажмите ID запроса в списке, затем переходите по ID объекта, публикации и задачи.
Для повторного запуска используйте ID публикации или задачи. Поиск по коду
принимает точное значение. В таблицах журнала до 200 записей за запрос.
Изменение статуса текущей задачи проверяйте по метрике Laravel. Loki хранит
журнал семь суток на сервере. Когда локальный Prometheus выключен, в истории
метрик остаются пропуски.

Grafana доступна с loopback компьютера после входа. Учетные записи Grafana
с доступом к организации могут запрашивать её источники данных. Доступ к
этой организации предоставляйте только пользователям с доступом к журналу
продакшена.

## Откат расширения

Остановите только туннель и пересоздайте Prometheus и Grafana с исходным
Compose-файлом для vk19. HTTPS-цель, правила и тома продолжат использоваться.

```sh
vk19_compose stop vk19-tunnel
docker compose -f compose.yaml -f compose.vk19.yaml up -d --no-deps grafana prometheus
```

Для отката интерфейса восстановите предыдущую версию
`grafana/dashboards/vk19.json`, уберите
`grafana/provisioning/datasources/vk19-loki.yaml` и перезапустите Grafana,
чтобы provisioning удалил источник Loki.

## Таблица задач на VPS

Перед первой выкладкой с панелью 74 на работающем сервере из корня проекта
выполните один раз `python3 scripts/setup-tasks.py`. Требуются локальный доступ
к Docker, пароль admin из secrets и сеть приложения 172.18.0.0/16.
Скрипт создаёт пользователя grafana_tasks с SELECT шести столбцов
vk19.publication_tasks и столбца vk19.failed_jobs.failed_at и сохраняет случайный пароль в источнике Grafana.
Сохраняйте том Grafana при обновлениях. При сбое после CREATE USER проверьте
учётную запись и источник перед повторной настройкой. Compose VPS подключает
Grafana к сети приложения. Вне VPS эта панель требует отдельной настройки
источника MySQL с UID vk19-tasks.

Время приложения записано по Москве при сессии MySQL UTC. Для совпадения
с phpMyAdmin таблица читает даты как текст в такой же сессии. Отдельной даты
завершения нет, для конечных статусов используется updated_at.
Панель показывает до 1000 задач по убыванию ID, созданных или последний раз
обновлённых за период. В запросах к MySQL границы периода сдвигаются на 3 часа,
так как Laravel записывает московское время при UTC в сессии MySQL.
Панель 107 считает сохранённые сбои Laravel по дате, 108 — задачи в состоянии
ошибки по последнему обновлению. Для ранее созданной учётной записи нужен
`GRANT SELECT (failed_at) ON vk19.failed_jobs TO 'grafana_tasks'@'172.18.0.0/16';`.
Панель 109 выводит максимум одновременных просроченных резервов по опросам.
Состав памяти, число процессов и пороги по типам доступны с версии приложения 4d07a98.
Хронология показывает до 1000 событий за период, по умолчанию 24 часа.
