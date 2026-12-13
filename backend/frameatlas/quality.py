from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class QualityResult:
    sharpness: float
    brightness: float
    black: bool
    white: bool
    underexposed: bool
    overexposed: bool
    blurry: bool
    quality: float
    reasons: list[str]


def assess_quality(bgr: NDArray[np.uint8]) -> QualityResult:
    if bgr.dtype != np.uint8 or bgr.ndim != 3 or bgr.shape[2] != 3 or not bgr.size:
        raise ValueError("Expected a non-empty uint8 BGR image")
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    brightness = float(gray.mean())
    laplacian = cv2.Laplacian(gray, cv2.CV_32F)
    sharpness = float(laplacian.var())
    horizontal = cv2.Sobel(gray, cv2.CV_32F, 1, 0)
    vertical = cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    gradients = cv2.magnitude(horizontal, vertical)
    # Measure high-frequency detail near edges without averaging in flat areas.
    edge_neighborhood = cv2.dilate(gradients, np.ones((3, 3), dtype=np.uint8)) >= 40
    edge_strength = float(np.percentile(np.abs(laplacian[edge_neighborhood]), 90)) if edge_neighborhood.any() else 0.0

    has_sharp_edges = edge_strength >= 12
    black = not has_sharp_edges and float(np.mean(gray <= 12)) >= 0.995
    white = not has_sharp_edges and float(np.mean(gray >= 243)) >= 0.995
    underexposed = not black and brightness < 38
    overexposed = not white and brightness > 220
    blurry = not (black or white or has_sharp_edges)

    flags = {
        "black": black, "white": white, "underexposed": underexposed,
        "overexposed": overexposed, "blurry": blurry,
    }
    score = 0.0 if black or white else max(0.0, 1.0 - 0.35 * (underexposed or overexposed) - 0.45 * blurry)
    return QualityResult(
        sharpness, brightness, black, white, underexposed, overexposed, blurry,
        score, [name for name, active in flags.items() if active],
    )

