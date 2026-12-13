from __future__ import annotations

import cv2
import numpy as np
import pytest

from frameatlas.quality import assess_quality


def test_minimalist_sharp_edges_and_blur() -> None:
    image = np.full((480, 640, 3), 150, dtype=np.uint8)
    cv2.line(image, (250, 210), (360, 280), (15, 15, 15), 2)
    blurred = cv2.GaussianBlur(image, (25, 25), 5)
    sharp_result = assess_quality(image)
    blurred_result = assess_quality(blurred)
    assert not sharp_result.blurry
    assert blurred_result.blurry
    assert sharp_result.sharpness > blurred_result.sharpness
    assert sharp_result.quality > blurred_result.quality
    assert "blurry" in blurred_result.reasons


@pytest.mark.parametrize(
    ("level", "expected"), [(0, "black"), (255, "white"), (25, "underexposed"), (235, "overexposed")],
)
def test_exposure(level: int, expected: str) -> None:
    result = assess_quality(np.full((32, 32, 3), level, dtype=np.uint8))
    assert result.brightness == level
    assert expected in result.reasons
    assert 0.0 <= result.quality <= 1.0


def test_sparse_dark_line_on_white() -> None:
    image = np.full((480, 640, 3), 255, dtype=np.uint8)
    cv2.line(image, (250, 210), (360, 280), (0, 0, 0), 1)
    result = assess_quality(image)
    assert not result.white
    assert not result.blurry

