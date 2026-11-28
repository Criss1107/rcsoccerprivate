import argparse
import json
import os
import re
import signal
import socket
import time
from collections import defaultdict
from pathlib import Path

if __package__:
    from .perception import World, parse_see, parse_sense_body_stamina, dist_between
else:
    from perception import World, parse_see, parse_sense_body_stamina, dist_between

SERVER_HOST = "localhost"
SERVER_PORT = 6000
BUFFER_SIZE = 65535
PROTOCOL_VERSION = 15
LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs")

_INIT = re.compile(r"\(init\s+([lr])\s+(\d+)\s+(\w+)")
_REFEREE = re.compile(r"\(hear (\d+) referee ([\w]+)\)")
_SEE = re.compile(r"\(see (\d+)(?=[ )])")
_RECONNECT = re.compile(r"\(reconnect ([lr]) ([\w]+)\)")
RESTARTS = {"kick_off", "kick_in", "corner_kick", "free_kick", "indirect_free_kick", "goal_kick"}
TERMINAL = {"time_over", "time_up", "time_up_without_a_team"}

def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


class BasePlayer:
    def __init__(self, team_name, number, role, host=SERVER_HOST, port=SERVER_PORT, log_dir=LOG_DIR):
        self.team_name = team_name
        self.number = number #numero asignado por manager.py (define la posicin inicial)
        self.unum = number #numero real asignado por el servidor (se actualiza en init)
        self.role = role
        self.side = "l"
        self.play_mode = "before_kick_off"
        self.stamina = None
        self.running = True
        self.verbose = bool(os.environ.get("PLAYER_DEBUG"))
        self.kickoff_cycle = -10**9

        self.sock = None
        self.entry = (host, port)
        self.server_addr = None
        self.log_dir = Path(log_dir)
        self.last_see = -1
        self.kickoff_side = "l"
        self.keeper_restart = False
        self.restart_kick = -1000
        self.status = "starting"

        self.state = None
        self.m = defaultdict(int) #cycles, kicks, passes, shots, state_changes...
        self.state_cycles = defaultdict(int)
        self.latency_sum = 0.0
        self.latency_max = 0.0
        self.t_start = time.time()

    def send(self, msg):
        """Envia un comando al puerto del servidor dedicado a este jugador"""
        self.sock.sendto(msg.encode("ascii") + b"\0", self.server_addr)
        if self.verbose:
            print(f"-> {msg}", flush=True)

    def receive(self, timeout=1.0):
        """Devuelve (mensaje, direccion), ("", None) si hay timeout"""
        self.sock.settimeout(timeout)
        try:
            data, addr = self.sock.recvfrom(BUFFER_SIZE)
            return data.decode(errors="ignore").strip("\x00\r\n "), addr
        except socket.timeout:
            return "", None

    def start_position(self):
        """Posicion inicial por rol (siempre en la propia mitad: x < 0)"""
        positions_map = {
            1: (-50, 0), #goalkeeper
            2: (-35, -20), #defenders
            3: (-35, -7),
            4: (-35, 7),
            5: (-35, 20),
            6: (-15, -22), #attackers
            7: (-15, 0),
            8: (-15, 22),
            9: (-6, -12),
            10: (-6, 12),
            11: (-0.7, 0) if self.kickoff_side == self.side else (-10.5, 0),
        }
        return positions_map.get(self.number, (-20, 0))

    def move_to_start(self):
        x, y = self.start_position()
        self.send(f"(move {x} {y})")

    def init_connection(self, reconnect=False):
        self.entry = (socket.gethostbyname(self.entry[0]), self.entry[1])
        self.server_addr = self.entry
        goalie = " (goalie)" if self.role == "goalkeeper" else ""
        cmd = (f"(reconnect {self.team_name} {self.number})" if reconnect else
               f"(init {self.team_name} (version {PROTOCOL_VERSION}){goalie})")
        self.send(cmd)
        deadline = time.monotonic() + (330 if reconnect else 10)
        while self.running and time.monotonic() < deadline:
            msg, addr = self.receive()
            if not addr:
                if reconnect:
                    self.send(cmd)
                continue
            if addr[0] != self.entry[0]:
                continue
            if reconnect and msg == "(error cannot_reconnect_while_playon)":
                time.sleep(0.25)
                self.send(cmd)
                continue
            if msg.startswith("(error"):
                self.log(msg)
                return False
            match = (_RECONNECT if reconnect else _INIT).match(msg)
            if not match:
                continue
            if not reconnect and int(match[2]) != self.number:
                self.log(f"Se esperaba el dorsal {self.number} y llegó {match[2]}.")
                return False
            self.side, self.play_mode = match[1], match.groups()[-1]
            self.server_addr = addr
            self.log(f"conectado: lado={self.side} dorsal={self.unum} modo={self.play_mode}")
            if self.play_mode == "before_kick_off":
                self.move_to_start()
            return True
        self.log("El servidor no confirmó la conexión")
        return False

    def log(self, text):
        print(f"[{self.role.upper()} #{self.unum}] {text}", flush=True)

    def set_state(self, name):
        if name != self.state:
            self.state = name
            self.m["state_changes"] += 1
            if self.verbose:
                self.log(f"estado -> {name}")
        self.state_cycles[name] += 1

    def decide(self, w: World):
        self.set_state("IDLE")
        self.send("(turn 30)")

    def go_to(self, obj, power):
        if abs(obj.dir) > 10:
            return self.send(f"(turn {obj.dir:.0f})")
        return self.send(f"(dash {power})")

    def on_hear(self, msg):
        m = _REFEREE.fullmatch(msg)
        if not m:
            return
        cycle, mode = int(m[1]), m[2]
        if mode.startswith("goalie_catch_ball_"):
            self.keeper_restart = mode.endswith("_" + self.side)
            if self.keeper_restart and self.role == "goalkeeper":
                self.m["confirmed_catches"] += 1
            return
        if mode.startswith(("yellow_card_", "red_card_")):
            return
        if mode != "free_kick_" + self.side:
            self.keeper_restart = False
        if mode in TERMINAL:
            self.status = "time_up"
            self.running = False
        elif mode == "half_time":
            self.kickoff_side = "r"
        elif mode == "kick_off_" + self.side:
            self.kickoff_cycle = cycle
        elif re.fullmatch(r"goal_[lr]_\d+", mode):
            self.kickoff_side = "r" if mode[5] == "l" else "l"
        if mode != self.play_mode:
            self.play_mode = mode
            if mode == "before_kick_off" or re.fullmatch(r"goal_[lr]_\d+", mode):
                self.move_to_start()

    def play_restart(self, w):
        prefix, _, side = self.play_mode.rpartition("_")
        self.set_state("RESTART")
        if prefix not in RESTARTS or side != self.side:
            if w.ball and abs(w.ball.dir) > 15:
                self.send(f"(turn {w.ball.dir:.0f})")
            return
        if prefix == "kick_off":
            take = self.number == 11
        elif prefix == "goal_kick" or self.keeper_restart:
            take = self.role == "goalkeeper"
        else:
            take = self.role != "goalkeeper" and (w.ball is None or not any(
                dist_between(m, w.ball) < w.ball.dist - 0.7 for m in w.mates))
        if not take or self.last_see - self.restart_kick <= 12:
            return
        if w.ball is None:
            return self.send("(turn 60)")
        if w.ball.dist > 0.95:
            return self.go_to(w.ball, 85)
        direction = w.opp_goal.dir if w.opp_goal else None
        if direction is None and w.own_goal:
            direction = (w.own_goal.dir + 360) % 360 - 180
        if direction is None:
            return self.send("(turn 55)")
        self.kick_restart(direction, 65 if prefix == "kick_off" else 90)

    def kick_restart(self, direction, power):
        self.send(f"(kick {power} {direction:.0f})")
        self.m["kicks"] += 1
        self.m["restart_kicks"] += 1
        self.restart_kick = self.last_see

    def on_see(self, msg):
        see = _SEE.match(msg)
        if not see or int(see[1]) <= self.last_see:
            return
        self.last_see = int(see[1])
        t0 = time.perf_counter()
        w = parse_see(msg, self.team_name, self.side)
        w.stamina = self.stamina
        if self.verbose:
            b, og = w.ball, w.own_goal
            print(f"   see: ball={b and (round(b.dist, 1), round(b.dir))} "
                  f"own_goal={og and (round(og.dist, 1), round(og.dir))} "
                  f"mates={len(w.mates)} modo={self.play_mode}", flush=True)
        if self.play_mode == "play_on":
            if self.last_see - self.restart_kick <= 12:
                self.set_state("SUPPORT")
                if w.ball and abs(w.ball.dir) > 15:
                    self.send(f"(turn {w.ball.dir:.0f})")
            else:
                self.decide(w)
        elif self.play_mode.rpartition("_")[0] in RESTARTS:
            self.play_restart(w)
        dt = (time.perf_counter() - t0) * 1000.0
        self.m["cycles"] += 1
        self.latency_sum += dt
        self.latency_max = max(self.latency_max, dt)
        if self.m["cycles"] % 100 == 0:
            self.save_metrics()

    #metricas
    def save_metrics(self):
        try:
            cycles = self.m["cycles"]
            data = {
                "team": self.team_name, "role": self.role, "unum": self.unum,
                "side": self.side, "status": self.status, "last_visual_cycle": self.last_see,
                "seconds": round(time.time() - self.t_start, 1),
                "counters": dict(self.m),
                "state_cycles": dict(self.state_cycles),
                "latency_ms_mean": round(self.latency_sum / cycles, 3) if cycles else 0.0,
                "latency_ms_max": round(self.latency_max, 3),
            }
            save_json(self.log_dir / f"player_{self.unum}.json", data)
        except OSError as e:
            print(f"no se pudo guardar metricas: {e}", flush=True)

    def stop(self, *_):
        self.running = False

    def action_loop(self):
        last_packet = time.monotonic()
        while self.running:
            msg, addr = self.receive(timeout=1.0)
            if not msg or addr != self.server_addr:
                if time.monotonic() - last_packet > 12:
                    raise TimeoutError("Se perdió la comunicación con el servidor....")
                continue
            last_packet = time.monotonic()
            if msg.startswith("(see"):
                self.on_see(msg)
            elif msg.startswith("(sense_body"):
                s = parse_sense_body_stamina(msg)
                if s is not None:
                    self.stamina = s
            elif msg.startswith("(hear"):
                self.on_hear(msg)
            elif msg.startswith(("(error", "(warning")):
                self.m["server_messages"] += 1
                self.log(msg)

    def start(self, reconnect=False):
        signal.signal(signal.SIGTERM, self.stop)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("", 0))
        try:
            if not self.init_connection(reconnect):
                raise RuntimeError(f"No se pudo registrar el dorsal {self.number}.")
            self.status = "connected"
            self.save_metrics()
            self.action_loop()
        except KeyboardInterrupt:
            self.stop()
        finally:
            if self.status != "time_up":
                self.status = "interrumpido" if not self.running else "error"
            self.save_metrics()
            try:
                if self.server_addr and self.server_addr != self.entry:
                    self.send("(bye)")
            except OSError:
                pass
            self.sock.close()
            self.log("fin")

def player_cli(cls, role):
    parser = argparse.ArgumentParser()
    parser.add_argument("number", type=int)
    parser.add_argument("role", nargs="?", default=role, choices=[role])
    parser.add_argument("--team", default="LosTroncos")
    parser.add_argument("--host", default=SERVER_HOST)
    parser.add_argument("--port", type=int, default=SERVER_PORT)
    parser.add_argument("--log-dir", default=LOG_DIR)
    parser.add_argument("--reconnect", action="store_true")
    args = parser.parse_args()
    cls(args.team, args.number, role, args.host, args.port, args.log_dir).start(args.reconnect)
