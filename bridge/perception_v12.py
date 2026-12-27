"""Additional depth-only veto. The decoder has no Gazebo world or model access."""
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import math
import struct
import threading
import time

from bridge.geometry_v11 import HULLS

TOPIC = "/v12/wide"
WIDTH, HEIGHT = 160, 96
UNPACK = struct.Struct(f"<{WIDTH*HEIGHT}f")
FRAME = "perseverance::base_link::wide"
# Horizontal FOV, vertical camera offset from base, height above local tangent plane,
# minimum height for occupied points, longitudinal allowance for optics.
MOUNTS = {"rover": (2.46, 1.25, 1.26, .075, .025),
          "vacuum": (1.50, .04, .0899, .015, .010)}
MAX_SIM_AGE = .20
MAX_HOST_AGE = .40


@dataclass(frozen=True)
class Cloud:
    stamp: int
    received: float
    digest: str
    floor: float
    # Nearest forward return for each of nine lateral strips, in metres.
    strips: tuple

    def fault(self, now, sim):
        if (type(self.stamp) is not int or type(self.received) not in (float, int)
                or type(self.floor) not in (float, int) or type(self.digest) is not str
                or len(self.digest) != 64 or any(c not in "0123456789abcdef" for c in self.digest)
                or type(self.strips) not in (list, tuple) or not .7 <= self.floor <= 1
                or len(self.strips) != 9 or self.stamp <= 0 or
                any(v is not None and (type(v) not in (float,int) or not 0 <= v <= 10) for v in self.strips)):
            return "cloud_invalid"
        if not (0 <= now-self.received <= MAX_HOST_AGE and
                -.005 <= sim-self.stamp/1e9 <= MAX_SIM_AGE):
            return "cloud_stale"
        return None

    @property
    def gap(self):
        return min((x for x in self.strips if x is not None), default=None)


@lru_cache(maxsize=2)
def projection(profile):
    f = WIDTH/(2*math.tan(MOUNTS[profile][0]/2))
    return ([(WIDTH/2-c-.5)/f for c in range(WIDTH)],
            [(HEIGHT/2-r-.5)/f for r in range(HEIGHT)], 1/f)


def project(data, profile, stamp, received):
    """Unproject axial metre depths. Ignore the floor only in this level body frame."""
    u, v, pixel = projection(profile)
    _, _, height, threshold, allowance = MOUNTS[profile]
    width = HULLS[profile][1]
    columns = [None]*9
    floor = 0
    for i, x in enumerate(UNPACK.unpack(data)):
        if x == math.inf:
            continue
        if not .02 <= x <= 10:
            raise ValueError("invalid axial range")
        r, c = divmod(i, WIDTH)
        z = height+x*v[r]
        if r >= HEIGHT-6 and abs(z) < threshold:
            floor += 1
        if z < threshold:
            continue
        y = x*u[c]
        # Include a pixel of lateral uncertainty on both edges of the swept path.
        if abs(y) > width+x*pixel+allowance:
            continue
        j = min(8,max(0,int((y/width+1)*4.5)))
        distance = max(0., x-allowance)
        if columns[j] is None or distance < columns[j]:
            columns[j] = distance
    return Cloud(stamp, received, hashlib.sha256(data).hexdigest(), floor/(WIDTH*6), tuple(columns))


def decode(msg, profile, previous, now):
    stamp = msg.header.stamp
    ns = stamp.sec*10**9+stamp.nsec
    frames = [list(x.value) for x in msg.header.data if x.key == "frame_id"]
    if (not 0 <= stamp.nsec < 10**9 or ns <= previous or frames != [[FRAME]] or
            (msg.width,msg.height,msg.step) != (WIDTH,HEIGHT,WIDTH*4) or
            msg.DESCRIPTOR.fields_by_name["pixel_format_type"].enum_type.values_by_number[
                msg.pixel_format_type].name != "R_FLOAT32"):
        raise ValueError("invalid depth header")
    return project(msg.data, profile, ns, now)


class DepthStream:
    def __init__(self, profile):
        from gz.transport13 import Node
        from gz.msgs10.image_pb2 import Image
        self.profile = profile
        self.lock = threading.Lock()
        self.latest = None
        self.stamp = 0
        self.node = Node()
        if not self.node.subscribe(Image, TOPIC, self.receive):
            raise RuntimeError("missing depth subscription")

    def receive(self, msg):
        now = time.monotonic()
        with self.lock:
            try:
                cloud = decode(msg, self.profile, self.stamp, now)
            except (KeyError, TypeError, AttributeError, ValueError, OverflowError, struct.error):
                self.latest = None
                return
            self.stamp = cloud.stamp
            self.latest = cloud

    def read(self):
        with self.lock:
            return self.latest

    def close(self):
        self.node.unsubscribe(TOPIC)
