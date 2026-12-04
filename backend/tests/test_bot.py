import pytest

from app.bot import keyboards
from app.config import get_settings


@pytest.mark.parametrize("url,public", [
    ("https://localhost", False),
    ("http://pozovut.ru", False),
    ("https://app.localhost", False),
    ("https://127.0.0.1", False),
    ("https://pozovut.ru", True),
])
def test_web_button_only_for_public_site(monkeypatch, url, public):
    monkeypatch.setattr(get_settings(), "public_base_url", url)
    assert keyboards.site_is_public() is public
    assert (keyboards.open_web() is not None) is public
