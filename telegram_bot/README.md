# Numerology · отдельный Telegram-бот OmniFactory

Первый экран: украинский, русский, английский. Второй: «Создать портрет», «Как это работает», «Язык». Достаточно одной даты: бот показывает краткий портрет; подробности и двухстраничный PDF доступны по кнопкам. В деталях можно отдельно ответить на три вопроса о последней неделе. Это самоотчёт, не психометрическая шкала. Такой блок попадает в PDF только при заполнении всех ответов.

Формулы из [utils.py](https://github.com/BondarevEugene/numerology_project/blob/0f0860a741bd14aa08a10e358de7fa6e68a38a04/numerology_project/utils.py), [MatrixService](https://github.com/BondarevEugene/numerology_project/blob/0f0860a741bd14aa08a10e358de7fa6e68a38a04/numerology_project/core/matrix_service.py) и [анализатора](https://github.com/BondarevEugene/numerology_project/blob/0f0860a741bd14aa08a10e358de7fa6e68a38a04/numerology_project/pythagoras/analyser.py). Девять сюжетов адаптированы из [content.py](https://github.com/BondarevEugene/numerology_project/blob/0f0860a741bd14aa08a10e358de7fa6e68a38a04/numerology_project/content.py). Исправлена ошибка пустых ячеек: дефис только отрисовывается, а в расчёте это ноль.

Расчёт по дате не выдаётся за диагностику, доказанную статистикой. Для научного расширения нужно отдельно выбрать документированную шкалу из [IPIP](https://www.ipip.ori.org/), проверить её перевод и отдельно получать согласие на исследовательский сбор. Текущая версия не утверждает статистических норм и не собирает ответы для аналитики.

Дата и ответы живут в оперативной памяти не дольше текущего сеанса (примерно 15 минут); /forget удаляет их сразу. Базы, старых секретов, оплаты или вызовов ИИ нет. Telegram при этом может хранить переписку.

## Закрытый пилот

1. Создать отдельного бота в официальном @BotFather, не переиспользовать токены действующих ботов.
2. Создать отдельный сервис с корнем /telegram_bot и его Dockerfile. Один процесс polling, без webhook.
3. Приватно установить NUMEROLOGY_BOT_TOKEN (полный токен с двоеточием) и NUMEROLOGY_PILOT_IDS (разрешённые Telegram user ID через запятую). Без списка закрытый пилот не стартует. NUMEROLOGY_PUBLIC=true открывает все личные чаты; без отдельного решения не ставить.
4. Проверить /start в личном чате: язык → портрет → дата → PDF. Пример в справке использует вымышленную дату.

Локально: Python 3.12, установить requirements-dev.txt, запустить python -m pytest -q. Для PDF нужны DejaVu Sans и DejaVu Serif из fonts-dejavu-core; Docker-образ устанавливает их и tzdata автоматически.
