"""Where is the car on the track at a given time?

The distance obtained from the speed drifts along the lap (up to a few tenths of a second), the
GPS position does not drift but is noisy. They are combined: the speed gives the shape, a smooth
correction comes from the GPS, and the official sector times fix the position of two lines.
Every lap is described by u: 0 at the start line, 1 at the finish line."""
import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import median_filter

POINTS = 3000        # of the reference line
SEARCH = 0.045       # part of the lap where a GPS sample is searched, around the first estimate
MAX_OFF_LINE = 250   # 1/10 m: samples further from the reference line are wrong
SMOOTH = 0.03        # part of the lap over which the GPS correction is averaged


class Track:
    """Reference line: the path of the fastest lap."""

    def __init__(self, times, u, pos_times, xy):
        keep = np.r_[True, np.diff(pos_times) > 0]
        self.u = np.linspace(0, 1, POINTS)
        at = np.interp(self.u, u, times)
        inside = (at >= pos_times[keep][0]) & (at <= pos_times[keep][-1])
        at = np.clip(at, pos_times[keep][0], pos_times[keep][-1])
        self.xy = np.c_[[CubicSpline(pos_times[keep], xy[keep, k])(at) for k in (0, 1)]].T
        self.valid = inside.mean() > 0.98
        self.lines = None

    def project(self, guess, xy):
        """Position along the track of the GPS samples, NaN when it is not reliable."""
        half = int(SEARCH * POINTS)
        centre = np.rint(guess * (POINTS - 1)).astype(int)
        index = np.clip(centre[:, None] + np.arange(-half, half + 1), 0, POINTS - 1)
        d2 = ((self.xy[index] - xy[:, None, :]) ** 2).sum(2)
        best = d2.argmin(1)
        found = self.u[index[np.arange(len(xy)), best]]
        edge = (best == 0) | (best == 2 * half)
        return np.where((d2.min(1) < MAX_OFF_LINE ** 2) & ~edge, found, np.nan)

    def correct(self, times, u, pos_times, xy):
        """Apply the GPS correction to the positions `u` at `times`."""
        inside = (pos_times > times[0]) & (pos_times < times[-1])
        if inside.sum() < 60:
            return u
        guess = np.interp(pos_times[inside], times, u)
        shift = self.project(guess, xy[inside]) - guess
        ok = np.isfinite(shift)
        if ok.mean() < 0.7:
            return u
        guess, shift = guess[ok], median_filter(shift[ok], 7, mode="nearest")
        centres = np.linspace(0, 1, 60)
        weight = np.exp(-0.5 * ((centres[:, None] - guess) / SMOOTH) ** 2)
        total = weight.sum(1)
        smooth = np.where(total > 1, (weight * shift).sum(1) / np.maximum(total, 1e-9), 0)
        smooth *= np.clip(np.minimum(centres, 1 - centres) / 0.02, 0, 1)   # both ends are exact
        return np.clip(np.maximum.accumulate(u + np.interp(u, centres, smooth)), 0, 1)

    def anchor(self, times, u, sectors, use=(0, 1)):
        """Move the sector lines where they are for everybody."""
        if self.lines is None or sectors is None:
            return u
        have, want = [0.0], [0.0]
        for k in use:
            line, here = self.lines[k], float(np.interp(times[0] + sectors[k], times, u))
            if abs(here - line) < 0.03:
                have.append(here)
                want.append(line)
        return np.interp(u, have + [1.0], want + [1.0])

    def set_lines(self, measured):
        measured = np.asarray(measured, dtype=float)
        self.lines = np.median(measured, axis=0) if len(measured) >= 3 else None
