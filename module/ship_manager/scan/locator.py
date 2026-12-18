from typing import Optional, Tuple

import cv2
import numpy as np

from module.base.button import ButtonGrid
from module.ship_manager.assets import TEMPLATE_LEVEL


def _confirm_level_slots(
    scores: np.ndarray, rows: np.ndarray, columns: np.ndarray, similarity: float, radius: int = 1
) -> np.ndarray:
    """Check each candidate against the peak in its local vertical window."""
    offsets = np.arange(-radius, radius + 1)
    positions = rows + offsets.reshape((-1,) + (1,) * rows.ndim)
    valid = (positions >= 0) & (positions < len(scores))
    local = scores[np.clip(positions, 0, len(scores) - 1), columns]
    return (valid & (local > similarity)).any(axis=0)


def _joint_level_offset(
    scores: np.ndarray, rows: np.ndarray, columns: np.ndarray
) -> Tuple[float, float]:
    """Find the common offset with the highest raw mean for a fixed set of slots."""
    offsets = np.arange(-3, 4)
    positions = rows + offsets[:, None]
    # Compare the same slots at every offset.
    valid = (positions >= 0).all(axis=1) & (positions < len(scores)).all(axis=1)
    means = scores[positions[valid], columns].mean(axis=1)
    best = int(means.argmax())
    offset = float(offsets[valid][best])
    if 0 < best < len(means) - 1:
        left, center, right = means[best - 1:best + 2]
        curvature = (center - left) + (center - right)
        if curvature > 0:
            offset += float(0.5 * (right - left) / curvature)
    return offset, float(means[best])


def _initial_level_slots(
    scores: np.ndarray, row_spacing: float, similarity: float
) -> Optional[Tuple[float, np.ndarray, np.ndarray]]:
    """Seed alignment from the median phase of confirmed local peaks."""
    row_mean_gap = 0.05
    nearby = cv2.dilate(scores, np.ones((5, 1), np.uint8))
    peaks = scores == nearby
    # Count a flat peak once in each column.
    peaks[1:] &= scores[1:] != scores[:-1]
    peak_rows, peak_columns = np.nonzero(peaks)
    peak_rows = peak_rows[_confirm_level_slots(scores, peak_rows, peak_columns, similarity, radius=0)]
    if not peak_rows.size:
        return None

    phases = np.sort(peak_rows % row_spacing)
    # Unwrap at the largest gap so a cluster can straddle the period boundary.
    gaps = np.diff(phases, append=phases[0] + row_spacing)
    split = int(gaps.argmax()) + 1
    phases = np.concatenate((phases[split:], phases[:split] + row_spacing))
    anchor = float(np.median(phases)) % row_spacing
    # Round each score-map coordinate independently to avoid accumulating pitch error.
    rows = np.rint(np.arange(anchor, len(scores), row_spacing)).astype(int)
    rows = rows[rows < len(scores)]
    columns = np.arange(scores.shape[1])
    row_indices, columns = np.nonzero(
        _confirm_level_slots(scores, rows[:, None], columns, similarity, radius=2)
    )
    rows = rows[row_indices]
    level_rows, row_indices, counts = np.unique(rows, return_inverse=True, return_counts=True)
    if level_rows.size > 1:
        row_means = np.bincount(row_indices, weights=nearby[rows, columns]) / counts
        weakest, next_weakest = np.argsort(row_means)[:2]
        if row_means[next_weakest] - row_means[weakest] >= row_mean_gap:
            # A weak row may be clipped. Occupancy is checked after alignment.
            keep = rows != level_rows[weakest]
            rows, columns = rows[keep], columns[keep]
    return anchor, rows, columns


def _align_level_rows(
    scores: np.ndarray, row_spacing: float, similarity: float
) -> Optional[Tuple[float, np.ndarray]]:
    """Return the aligned phase and confirmed slots in row order."""
    initial = _initial_level_slots(scores, row_spacing, similarity)
    if initial is None:
        return None
    anchor, rows, columns = initial

    while rows.size:
        offset, mean = _joint_level_offset(scores, rows, columns)
        keep = _confirm_level_slots(scores, rows + round(offset), columns, similarity)
        if keep.all():
            if mean <= similarity:
                return None
            # The joint peak was sampled at integer rows. Undo their mean rounding error.
            row_numbers = np.rint((rows - anchor) / row_spacing)
            phase = float((np.mean(rows - row_numbers * row_spacing) + offset) % row_spacing)
            # The last row center can be one pixel past the score map.
            row_positions = np.rint(np.arange(phase, len(scores) + 1, row_spacing)).astype(int)
            all_columns = np.arange(scores.shape[1])
            occupied = _confirm_level_slots(scores, row_positions[:, None], all_columns, similarity)
            return phase, occupied
        rows, columns = rows[keep], columns[keep]
    return None


def _estimate_row(image: np.ndarray, grid: ButtonGrid, roi: Tuple[int, int, int, int]) -> int:
    """Estimate the first card row from the top and name bars."""
    left, top, right, bottom = roi
    gray = cv2.cvtColor(image[top:bottom, left + 3:right - 3], cv2.COLOR_RGB2GRAY)
    brightness = cv2.reduce(gray, 1, cv2.REDUCE_AVG, dtype=cv2.CV_32F).ravel()
    gradient = brightness[:-1] - brightness[1:]
    # Signed edges of the two bars at offsets 4, 26, 162 and 185.
    edges = gradient[4:-181] - gradient[26:-159] + gradient[162:-23] - gradient[185:]
    pitch = int(round(grid.delta[1]))
    response = edges[:pitch].copy()
    second = edges[pitch:2 * pitch]
    response[:len(second)] += second
    return top + int(response.argmax())


def _level_scores(
    image: np.ndarray, grid: ButtonGrid, roi: Tuple[int, int, int, int], phase: Optional[float]
) -> np.ndarray:
    """Search near each predicted Lv row, or across the full ROI without a hint."""
    _, top, _, bottom = roi
    top += 2  # The template starts two pixels below the original Lv crop.
    template = TEMPLATE_LEVEL.image
    height = template.shape[0]
    length = bottom - top - height + 1
    width = 64  # The leftmost Lv starts 61 px from the card's right edge.
    rights = [grid[i, 0].area[2] for i in range(grid.grid_shape[0])]
    scores = np.full((length, len(rights)), -1, dtype=np.float32)
    if phase is None:
        windows = [(0, length)]
    else:
        radius = 5
        pitch = grid.delta[1]
        # Include clipped rows on either side of the two scanned rows.
        centers = np.rint(np.arange(phase - pitch, length + radius + 1, pitch)).astype(int)
        windows = [(max(0, y - radius), min(length, y + radius + 1)) for y in centers]

    for start, stop in windows:
        if start >= stop:
            continue
        for column, right in enumerate(rights):
            strip = image[top + start:top + stop + height - 1, right - width:right]
            result = cv2.matchTemplate(strip, template, cv2.TM_CCOEFF_NORMED)
            scores[start:stop, column] = result.max(axis=1)
    return scores


def locate(
    image: np.ndarray, grid: ButtonGrid, roi: Tuple[int, int, int, int], similarity: float = 0.70
) -> Optional[Tuple[float, int]]:
    """Return the first card row's absolute Y and the number of occupied slots."""
    roi_top = roi[1]
    rarity_bar_height = 5  # CARD_RARITY_GRIDS height above the Lv region.
    row_spacing = grid.delta[1]
    estimate = _estimate_row(image, grid, roi) - roi_top + rarity_bar_height
    # Retry across the full ROI if the predicted windows yield no usable rows.
    for hint in (estimate, None):
        scores = _level_scores(image, grid, roi, hint)
        aligned = _align_level_rows(scores, row_spacing, similarity)
        if aligned is None:
            continue
        phase, occupied = aligned
        if round(phase) < rarity_bar_height:
            phase += row_spacing
            occupied = occupied[1:]

        scanned_slots = np.flatnonzero(occupied[:grid.grid_shape[1]])
        if scanned_slots.size:
            return phase + roi_top - rarity_bar_height, int(scanned_slots[-1]) + 1
    return None
