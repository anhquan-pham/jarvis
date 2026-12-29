import pytest

from backend import trust
from backend.main import SYSTEM_PROMPT


def test_prompt_points_chrome_pages_to_the_page_tools():
    assert "use read_page" in SYSTEM_PROMPT and "page_click" in SYSTEM_PROMPT


@pytest.mark.parametrize("label", ["Buy now", "Submit", "Delete", "Send message", "Pay", "Confirm", "Place order"])
def test_these_buttons_always_ask(label):
    assert trust.is_risky(f'button "{label}"')
