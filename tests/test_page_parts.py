"""Page pictures and reader state, without a database (09 §9.4.2)."""

import io

import pytest
from lonora_agent.pages.images import page_image
from lonora_agent.pages.reader_state import fit_page_state
from lonora_contracts.pages import PAGE_STATE_MAX_KEYS
from lonora_core.user_error import LonoraError
from PIL import Image


def test_a_picture_is_turned_into_a_bounded_webp() -> None:
    out = io.BytesIO()
    Image.new("P", (1000, 4000)).save(out, "GIF")
    image = page_image(out.getvalue())
    assert (image.width, image.height) == (400, 1600)
    assert image.data[8:12] == b"WEBP"


def test_a_file_that_is_not_a_picture_is_refused() -> None:
    with pytest.raises(LonoraError) as refused:
        page_image(b"%PDF-1.7 not a picture")
    assert refused.value.status == 415


def test_a_full_reader_state_drops_its_oldest_keys() -> None:
    values = {f"k{n}": n for n in range(PAGE_STATE_MAX_KEYS + 2)}
    kept = fit_page_state(values)
    assert len(kept) == PAGE_STATE_MAX_KEYS and "k0" not in kept and "k1" not in kept
    with pytest.raises(LonoraError):
        fit_page_state({"__proto__": 1})
