"""
Простая CAPTCHA (раздел 9 ТЗ): арифметический вопрос перед началом регистрации.
Не требует внешних сервисов (reCAPTCHA и т.п.), но эффективно отсекает
примитивных ботов при массовых регистрациях. При необходимости можно заменить
на hCaptcha/reCAPTCHA через отдельный веб-виджет (если появится веб-кабинет).
"""
from __future__ import annotations

import random


def generate_challenge() -> tuple[str, int]:
    """Возвращает (текст вопроса, правильный ответ)."""
    a, b = random.randint(2, 9), random.randint(2, 9)
    op = random.choice(["+", "-"])
    if op == "-" and a < b:
        a, b = b, a  # избегаем отрицательных ответов

    answer = a + b if op == "+" else a - b
    question = f"Сколько будет {a} {op} {b}?"
    return question, answer


def check_answer(submitted: str, expected: int) -> bool:
    try:
        return int(submitted.strip()) == expected
    except ValueError:
        return False
