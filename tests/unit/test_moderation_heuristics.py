"""
Юнит-тесты для чистых эвристик из app/services/moderation.py.
Не требуют БД — тестируют только regex/word-matching функции.

ВНИМАНИЕ: в песочнице без интернета SQLAlchemy недоступна, а модуль
moderation.py импортирует её на верхнем уровне — поэтому здесь тесты
написаны и синтаксически проверены, но не были фактически прогнаны в этой
сессии. Прогоните `pytest tests/unit/test_moderation_heuristics.py` после
`pip install -r requirements.txt`, чтобы получить реальное подтверждение.
"""
from app.services.moderation import (
    MASS_REQUESTS_THRESHOLD,
    _contains_banned_words,
    _contains_suspicious_links,
)


def test_banned_words_detected_case_insensitive():
    assert _contains_banned_words("Заходи в наше КАЗИНО прямо сейчас") is True
    assert _contains_banned_words("Обычный текст про ремонт крана") is False


def test_banned_words_substring_match():
    assert _contains_banned_words("у нас лучшие ставки на спорт") is True


def test_suspicious_links_http():
    assert _contains_suspicious_links("Смотри тут: https://example.com/promo") is True
    assert _contains_suspicious_links("Просто обычное описание задачи") is False


def test_suspicious_links_telegram_mention():
    assert _contains_suspicious_links("Пишите мне @some_channel_name") is True


def test_suspicious_links_short_mention_not_flagged():
    # @abc — короче 4 символов после @, не должно матчиться (см. паттерн {4,})
    assert _contains_suspicious_links("оценка @ab на месте") is False


def test_mass_requests_threshold_is_positive():
    assert MASS_REQUESTS_THRESHOLD > 0
