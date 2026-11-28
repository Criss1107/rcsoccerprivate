import math
import re
from dataclasses import dataclass, field
from typing import Optional

NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
_OBJECT = re.compile(r"\(\(([^()]*)\)\s+(" + NUMBER + r")\s+(" + NUMBER + r")(?=[\s)])")
_PLAYER = re.compile(r'^p "([^"]+)"(?: (\d+))?')
_STAMINA = re.compile(r"\(stamina\s+(" + NUMBER + ")")

def wrap(angle):
    return (angle + 180) % 360 - 180

@dataclass
class Obj:
    dist: float
    dir: float

    def xy(self):
        angle = math.radians(self.dir)
        return self.dist * math.cos(angle), self.dist * math.sin(angle)

@dataclass
class Mate(Obj):
    unum: Optional[int] = None

@dataclass
class Pose:
    x: float
    y: float
    heading: float

    def relative(self, x, y):
        dx, dy = x - self.x, y - self.y
        return Obj(math.hypot(dx, dy), wrap(math.degrees(math.atan2(dy, dx)) - self.heading))

    def absolute(self, obj):
        angle = math.radians(self.heading + obj.dir)
        return self.x + obj.dist * math.cos(angle), self.y + obj.dist * math.sin(angle)

@dataclass
class World:
    ball: Optional[Obj] = None
    own_goal: Optional[Obj] = None
    opp_goal: Optional[Obj] = None
    mates: list = field(default_factory=list)
    opps: list = field(default_factory=list)
    stamina: Optional[float] = None
    pose: Optional[Pose] = None

def landmark_map():
    flags = {'f c': (0, 0), 'f c t': (0, -34), 'f c b': (0, 34)}
    for side, sign in [('l', -1), ('r', 1)]:
        flags[f'g {side}'] = (sign * 52.5, 0)
        for end, sy in [('t', -1), ('b', 1)]:
            flags[f'f {side} {end}'] = (sign * 52.5, sy * 34)
            flags[f'f g {side} {end}'] = (sign * 52.5, sy * 7.01)
            flags[f'f p {side} {end}'] = (sign * 36, sy * 20.16)
            for offset in (10, 20, 30):
                flags[f'f {side} {end} {offset}'] = (sign * 57.5, sy * offset)
            for offset in (10, 20, 30, 40, 50):
                flags[f'f {end} {side} {offset}'] = (sign * offset, sy * 39)
            flags[f'f {end} 0'] = (0, sy * 39)
        flags[f'f p {side} c'] = (sign * 36, 0)
        flags[f'f {side} 0'] = (sign * 57.5, 0)
    return flags

LANDMARKS = landmark_map()

def estimate_pose(observations):
    if len(observations) < 2:
        return None
    n = len(observations)
    mx, my, gx, gy = [sum(col) / n for col in zip(*observations)]
    dot = cross = spread = 0.0
    for x, y, a, b in observations:
        x, y, a, b = x - mx, y - my, a - gx, b - gy
        dot += x * a + y * b
        cross += x * b - y * a
        spread += a*a + b*b
    if spread < 9 or math.hypot(dot, cross) < 1:
        return None
    angle = math.atan2(cross, dot)
    c, s = math.cos(angle), math.sin(angle)
    tx, ty = gx - c * mx + s * my, gy - s * mx - c * my
    residual = sum((tx+c*x-s*y-a)**2 + (ty+s*x+c*y-b)**2 for x,y,a,b in observations)
    if residual / n > 9:
        return None
    return Pose(tx, ty, math.degrees(angle))

def parse_see(msg: str, team: str, side: str) -> World:
    w, observations = World(), []
    sign = 1 if side == 'l' else -1
    for name, dist, angle in _OBJECT.findall(msg):
        obj = Obj(float(dist), float(angle))
        if name in ('b', 'B'):
            w.ball = obj
        elif name in LANDMARKS:
            x, y = LANDMARKS[name]
            observations.append((*obj.xy(), sign*x, sign*y))
            if name in ('g l', 'g r'):
                if name == f'g {side}':
                    w.own_goal = obj
                else:
                    w.opp_goal = obj
        elif name[:1] in ('p', 'P'):
            player = _PLAYER.match(name)
            if player and player[1] == team:
                w.mates.append(Mate(obj.dist, obj.dir, int(player[2]) if player[2] else None))
            else:
                #un jugador lejano sin camiseta identificable puede bloquear un pase.
                w.opps.append(obj)
    w.pose = estimate_pose(observations)
    if w.pose:
        w.opp_goal = w.opp_goal or w.pose.relative(52.5, 0)
        w.own_goal = w.own_goal or w.pose.relative(-52.5, 0)
    return w

def parse_sense_body_stamina(msg):
    match = _STAMINA.search(msg)
    return float(match[1]) if match else None

def dist_between(a, b):
    ax, ay = a.xy()
    bx, by = b.xy()
    return math.hypot(ax-bx, ay-by)
