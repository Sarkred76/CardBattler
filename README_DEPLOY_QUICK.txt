БЫСТРЫЙ ПОРЯДОК РАЗВЁРТЫВАНИЯ

1. Создай отдельный проект Amvera под Mini App и загрузи туда содержимое архива.
2. Новый проект использует Dockerfile из корня и порт 80 (amvera.yml).
3. Добавь в переменные нового проекта BOT_TOKEN и DATABASE_URL (или DB_HOST/DB_NAME/DB_USER/DB_PASSWORD) от существующего бота/БД.
4. Разверни Mini App и проверь https://ТВОЙ-ДОМЕН/health.
5. В существующем проекте бота добавь MINI_APP_URL=https://ТВОЙ-ДОМЕН.
6. Внеси изменения из bot_integration_snippet.py.txt в main.py и добавь WebAppInfo в импорт telegram.
7. Перезапусти бота, отправь ему /start и нажми «Открыть игру».

Бот и Mini App должны использовать один и тот же BOT_TOKEN и одну и ту же PostgreSQL.
Токен хранить только в переменных окружения Amvera.
