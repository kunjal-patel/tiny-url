import pytest
from app.core.config import Settings, get_settings, validate_security_config


def test_dev_environment_allows_default_secret():
    s = Settings(environment="dev", jwt_secret="dev-secret-change-me")
    validate_security_config(s)  # no raise in dev


def test_prod_rejects_default_jwt_secret():
    s = Settings(environment="production", jwt_secret="dev-secret-change-me")
    with pytest.raises(RuntimeError, match="jwt_secret"):
        validate_security_config(s)


def test_prod_rejects_fail_open_screening():
    s = Settings(environment="production", jwt_secret="a-real-strong-secret-value",
                 screening_fail_open=True)
    with pytest.raises(RuntimeError, match="screening_fail_open"):
        validate_security_config(s)


def test_prod_accepts_hardened_config():
    s = Settings(environment="production", jwt_secret="a-real-strong-secret-value",
                 screening_fail_open=False)
    validate_security_config(s)  # no raise
