# Разработка zapret-lite с zapret2

## Первый запуск в форке

1. Создайте ветку unstable и поместите в её корень содержимое каталога
   исходников вместе с .github, .gitattributes и .gitignore. Сохраните
   исполняемый бит install.sh, uninstall.sh и bin/zapret-lite.
2. Включите Actions в форке. Для автоматических PR включите в Settings →
   Actions → General разрешение GitHub Actions создавать pull requests.
3. Запустите ci на unstable. Затем запустите release через Run workflow
   на ветке. Архив появится в артефактах запуска.
4. На чистой Linux-ВМ со снимком распакуйте архив и выполните из его корня
   `sudo sh tests/vm-check.sh .`. Скрипт ставит и удаляет службу, проверяет
   диагностику и сравнивает состояние firewall. Проверьте доступность
   нужных ресурсов отдельно на своём подключении.
5. После проверки перенесите изменения в main. Публикация запускается тегом
   вида vX.Y.Z на коммите из main. Для предварительного релиза используйте
   суффикс -rc1. До слияния проверьте, что main содержит обновлённые workflow.

## Локальная сборка

Linux x86_64, Python 3.11+, curl, tar, GNU coreutils, dash. Для проверки
установки нужны nftables или iptables с ipset. Из корня исходников выполните

```sh
mkdir -p dist
sh tools/build-package.sh "$PWD/dist/zapret-lite"
tar -C dist -czf dist/zapret-lite.tar.gz zapret-lite
sha256sum dist/zapret-lite.tar.gz
```

Вторым аргументом сборщику можно передать абсолютный путь к скачанному
архиву zapret2. Выходной каталог должен быть новым. При изменении версии
сверьте SHA-256 официального архива, полный коммит, lua_compat_ver,
config.default, init-скрипт и список функций Lua. Обновите vendor/zapret/zapret.lock.

## Проверки

```sh
bats tests/
ruff check tools/
shellcheck -x -s sh -e SC2329 --severity=warning install.sh uninstall.sh bin/zapret-lite lib/common.sh tests/*.sh tools/*.sh
root=$(mktemp -d)
ZL_PREFIX="$root" sh dist/zapret-lite/install.sh
sh tests/check-strategies.sh "$root"
ZL_PREFIX="$root" ZL_LIB="$root/opt/zapret-lite/lib" "$root/usr/local/bin/zapret-lite" doctor
ZL_PREFIX="$root" sh dist/zapret-lite/uninstall.sh --purge
```

Проверка с --dry-run разбирает параметры. Job firewall дополнительно запускает
инициализацию Lua через --intercept=0 в сетевом пространстве имён и проверяет
применение и снятие правил через tests/firewall-netns.sh на одноразовой ВМ.

## Flowseal

sync-flowseal проверяет релиз и списки по понедельникам и четвергам в 04:17 UTC.
Расписание использует workflow основной ветки. Целевая ветка PR по умолчанию
unstable. При ручном запуске выберите release, lists или both. Если версия
совпадает с flowseal.lock, пересборка релиза пропускается. При сбое импорта
режимы both и schedule всё равно проверяют списки. При новом успешном импорте
списки уже входят в PR релиза. Слияние выполняет владелец.

Для проверки с распакованным архивом исходников релиза задайте REL и TAG,
затем выполните из корня проекта

```sh
stage=$(mktemp -d)
version=$(sed -n 's/^zapret_version=//p' vendor/zapret/zapret.lock)
python3 tools/vendor-sync.py "$REL" "$stage/vendor" --version "$TAG" --zapret-version "$version"
python3 tools/import-strategies.py "$REL" "$stage/strategies"
diff -ru strategies "$stage/strategies"
```

Сверьте vendor, изменения шаблонов, профилей и Lua. Время синхронизации
в lock меняется при повторном импорте. tools/nfqws-options.txt задаёт
разрешённое подмножество параметров. Новые конструкции требуют явного
разбора и регрессионного теста. Проверяйте ci на конкретном коммите перед
слиянием. При необходимости запустите его вручную на ветке PR.
