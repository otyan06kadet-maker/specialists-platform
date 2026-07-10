from app.services.captcha import check_answer, generate_challenge


def test_generate_challenge_returns_valid_question_and_answer():
    for _ in range(50):
        question, answer = generate_challenge()
        assert isinstance(question, str) and question
        assert isinstance(answer, int)
        # эвристика: числа в вопросе от 2 до 9, значит ответ в разумных пределах
        assert -7 <= answer <= 18


def test_generate_challenge_never_produces_negative_subtraction():
    """При вычитании a >= b гарантируется (см. реализацию), результат неотрицательный."""
    for _ in range(200):
        question, answer = generate_challenge()
        if "-" in question:
            assert answer >= 0


def test_check_answer_correct():
    assert check_answer("5", 5) is True
    assert check_answer(" 5 ", 5) is True


def test_check_answer_incorrect():
    assert check_answer("4", 5) is False


def test_check_answer_non_numeric_input_does_not_raise():
    assert check_answer("не число", 5) is False
    assert check_answer("", 5) is False
