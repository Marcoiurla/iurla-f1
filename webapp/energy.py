"""Estimate of the battery use, for the cars from 2026 on.

The battery data are not public. The power at the wheels, however, can be obtained from the
acceleration; what the combustion engine cannot provide must come from the electric motor, and what
is missing at full throttle is going to the battery ("super clipping").

    wheel power = m a v + m g v slope + drag + rolling resistance

The drag area is not public either. It is found from the balance of the battery: over the clean
laps of a race the cars recover as much as they use. In the other sessions a fast lap is assumed
to use slightly more than it recovers (NET_FAST_LAP, consistent with the race of Abu Dhabi 2026).
All the cars are assumed to have the same drag and the same engine: a car with more drag looks
like a car that uses less battery."""
import numpy as np
from scipy.signal import savgol_filter

FIRST_YEAR = 2026
ENGINE, MOTOR = 400.0, 350.0       # kW
DRIVELINE = 0.95                   # efficiency, assumed
MASS = 768 + 10                    # kg: minimum weight and a little fuel
RACE_FUEL = 70                     # kg at the start, assumed
ROLLING = 0.015
STEP = 0.1                         # s
NET_FAST_LAP = 1.0                 # MJ, assumed
CAPACITY = 4.0                     # MJ that can be used: largest change of the charge allowed on track (C5.2.9)
SAMPLE = 150                       # laps used for the calibration


def motor_limit(kmh):
    """Highest electric power at a given speed: it fades out from 290 to 355 km/h."""
    return np.clip(np.where(kmh < 340, 1800 - 5 * kmh, 6900 - 20 * kmh), 0, MOTOR)


class Lap:
    """Quantities of a lap at regular time steps, drag excluded."""

    def __init__(self, time, u, speed, throttle, brake, z, mass, air):
        end = float(time[-1])
        self.t = np.arange(0, end, STEP)
        self.u = np.interp(self.t, time, u)
        v = savgol_filter(np.interp(self.t, time, speed) / 3.6, 13, 2)
        self.kmh = v * 3.6
        a = savgol_filter(v, 13, 2, deriv=1, delta=STEP)
        height = savgol_filter(np.interp(self.t, time, z / 10.0), 31, 2)
        climb = np.clip(np.gradient(height, STEP), -8, 8)       # m/s
        self.throttle = np.interp(self.t, time, throttle)
        self.brake = np.interp(self.t, time, brake) > 50
        self.base = (mass * a * v + mass * 9.81 * climb + ROLLING * mass * 9.81 * v) / 1000
        self.v3 = 0.5 * air * v ** 3 / 1000                     # kW per m2 of drag area
        self.acceleration = a

    def wheel_power(self, area):
        return self.base + area * self.v3


def battery(lap, area):
    """Electric power in kW: positive when the battery pushes, negative when it charges."""
    wheel = lap.wheel_power(area)
    power = np.zeros_like(wheel)
    full = (lap.throttle >= 98) & ~lap.brake
    # a gear change or a kerb is not a use of the battery
    pushed = np.clip(wheel / DRIVELINE - ENGINE, -MOTOR, motor_limit(lap.kmh))
    power[full] = pushed[full]
    slowing = (lap.throttle < 20) & (wheel < 0)
    power[slowing] = -np.minimum(MOTOR, -wheel[slowing] * DRIVELINE)
    return savgol_filter(power, 9, 1)


def level(lap, area, race):
    """Energy left in the battery (MJ) along the lap, from 0 to CAPACITY.

    The real charge at the start is not public: a timed lap is assumed to start with a full battery,
    a race lap with the charge that it leaves at the end."""
    used = (battery(lap, area) * STEP / 1000).tolist()
    now, out = CAPACITY, [0.0] * len(used)
    for _ in range(8 if race else 1):
        start = now
        for i, e in enumerate(used):
            now -= e
            now = CAPACITY if now > CAPACITY else 0.0 if now < 0 else now
            out[i] = now
        if abs(now - start) < 0.01:
            break
    return np.array(out)


def clipping(lap):
    """Full throttle, high speed and yet the car slows down. This is measured, not estimated."""
    on = (lap.throttle >= 98) & ~lap.brake & (lap.kmh > 230) & (lap.acceleration < -0.3)
    edges = np.diff(np.concatenate([[0], on.astype(int), [0]]))
    seconds, lost = 0.0, 0.0
    for start, end in zip(np.where(edges == 1)[0], np.where(edges == -1)[0]):
        if (end - start) * STEP >= 0.5:
            seconds += (end - start) * STEP
            lost = max(lost, float(lap.kmh[start] - lap.kmh[end - 1]))
    return seconds, lost


def drag_area(laps, net):
    """Drag area (m2) that gives the wanted balance of the battery (MJ per lap), or None."""
    laps = laps[::max(1, len(laps) // SAMPLE)]
    low, high = 0.4, 2.2

    def used(area):
        return np.mean([battery(lap, area).sum() for lap in laps]) * STEP / 1000

    if len(laps) < 4 or not used(low) < net < used(high):
        return None
    for _ in range(12):
        area = (low + high) / 2
        if used(area) > net:
            high = area
        else:
            low = area
    return (low + high) / 2


def totals(lap, area):
    power = battery(lap, area)
    seconds, lost = clipping(lap)
    full = (lap.throttle >= 98) & ~lap.brake
    return {"out": round(float(power[power > 0].sum() * STEP / 1000), 1),
            "in": round(float(-power[power < 0].sum() * STEP / 1000), 1),
            "clipIn": round(float(-power[full & (power < 0)].sum() * STEP / 1000), 2),
            "clip": round(float(seconds), 1), "lost": round(lost)}


def make_lap(telemetry, i, air, mass):
    u = np.linspace(0, 1, telemetry["time"].shape[1])
    return Lap(telemetry["time"][i], u, *(telemetry[c][i].astype(float) for c in ("speed", "throttle", "brake", "z")),
               mass, air)


def mass_at(lap_number, laps, race):
    return MASS + (RACE_FUEL * (1 - lap_number / laps) if race else 0)


def build(telemetry, wanted, air, laps, race):
    """Battery use of every driver. `wanted`: (driver, lap number) of the laps to study."""
    index = {k: i for i, k in enumerate(telemetry["keys"].tolist())}
    found = [(code, make_lap(telemetry, index[f"{code}:{n}"], air, mass_at(n, laps, race)))
             for code, n in wanted if f"{code}:{n}" in index]
    area = drag_area([lap for _, lap in found], 0 if race else NET_FAST_LAP)
    if area is None:
        return None
    drivers = {}
    for code, lap in found:
        drivers.setdefault(code, []).append(totals(lap, area))
    rows = [{"code": code, "n": len(t), **{k: round(float(np.mean([x[k] for x in t])), 2) for k in t[0]}}
            for code, t in drivers.items() if len(t) >= (5 if race else 1)]
    return {"area": round(area, 3), "air": round(air, 3), "rows": rows}
