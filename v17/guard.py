"""Additional vetoes only. The v16 supervisor retains authority on every tick."""

from hermes_safety import Observation, Packet, Supervisor, number


class Guard:
    def __init__(self, limits):
        self.base = Supervisor(limits)
        self.width = limits.half_width
        self.last = None
        self.prev = self.sample = None

    def veto(self, p, frame):
        if type(p) is not Packet or not number(p.now, 0, 1e10):
            return "bad_packet"
        if type(frame) is not list or len(frame) != 2:
            return "missing_frame"
        stamp, row = frame
        if (
            type(stamp) is not int
            or stamp <= 0
            or not 0 <= round(p.now * 1e9) - stamp <= 60_000_000
        ):
            return "frame_age"
        if (
            type(row) is not list
            or len(row) != 128
            or any(type(x) is not int or not 25 <= x <= 5000 for x in row)
        ):
            return "frame_data"
        if self.last and (
            stamp < self.last[0] or stamp == self.last[0] and self.last[1] != row
        ):
            return "frame_order"
        self.last = [stamp, row.copy()]
        if any(not 3000 <= x <= 3750 for x in row[:2] + row[-2:]):
            return "reference"
        # Horizontal pinhole projection, focal length 64 / tan(1.2) pixels.
        if any(
            mm <= 1080 and abs(i - 63.5) * mm / 24.88 <= self.width * 1000 + 80
            for i, mm in enumerate(row)
        ):
            return "optical_range"
        o = p.track
        if type(o) is not Observation or not (
            number(o.stamp, 0, p.now)
            and number(o.x, 0, 10)
            and number(o.y, -10, 10)
            and number(o.radius, 0.01, 2)
        ):
            return "bad_track"
        if o != self.sample:
            self.prev, self.sample = self.sample, o
        if self.prev:
            dt = o.stamp - self.prev.stamp
            if not 0.004 <= dt <= 0.1:
                return "track_time"
            closure = (self.prev.x - o.x) / dt
            if (
                closure > 0.15
                and abs(o.y) <= self.width + o.radius + 0.02
                and o.x <= 1.06 + closure * 1.25
            ):
                return "approach"
        return None

    def tick(self, p, frame, drive):
        permit = self.base.tick(p, drive)
        reason = self.veto(p, frame)
        return self.base.stop(reason) if reason else permit

    def recover(self, p, frame, *, trusted, rest):
        if self.veto(p, frame) or min(frame[1]) < 1500:
            return False
        return self.base.rearm(
            p,
            operator=trusted,
            rest_confirmed=rest,
            scene_verified=p.primary_clear is True and p.track.x >= 1.5,
        )
