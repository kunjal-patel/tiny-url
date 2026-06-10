import re
from app.utils.codes import generate_code, is_reserved, RESERVED_WORDS


def test_generated_code_is_base62_and_correct_length():
    code = generate_code()
    assert re.fullmatch(r"[0-9A-Za-z]{7}", code)


def test_generated_codes_are_distinct():
    codes = {generate_code() for _ in range(1000)}
    assert len(codes) > 990  # overwhelmingly unique


def test_generated_code_is_never_reserved():
    for _ in range(2000):
        assert not is_reserved(generate_code())


def test_reserved_words_detected_case_insensitively():
    assert is_reserved("api")
    assert is_reserved("API")
    assert is_reserved("Admin")
    assert "login" in RESERVED_WORDS
