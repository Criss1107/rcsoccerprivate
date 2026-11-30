import os

if __package__:
    from .base_player import BasePlayer, player_cli
    from .perception import World, dist_between
    from .tactica import shot_target
else:
    from base_player import BasePlayer, player_cli
    from perception import World, dist_between
    from tactica import shot_target

TIRO_ESQUINA = os.environ.get("TIRO_ESQUINA", "0") == "1" #1 = tirar al lado libre de la porteria

KICKABLE = 1.0 #alcance de pateo aprox
SHOOT_RANGE = 25.0 #distancia maxima a la porteria para tirar
SEARCH_TURN = 60 #grados al buscar la pelota
RECEIVER = 7 #receptor designado tras un saque inicial propio
RECEIVER_CYCLES = 25
SHOOT_RANGE = float(os.environ.get("SHOOT_RANGE", 25.0)) #distancia maxima a la porteria para tirar
PASS_POWER_K = float(os.environ.get("PASS_POWER_K", 2.5)) #factor de potencia de pase



def clamp(v, lo, hi):
    return max(lo, min(hi, v))


class Attacker(BasePlayer):
    """FSM: SEARCH -> CHASE -> (SHOOT | PASS | DRIBBLE) ; SUPPORT si otro es mas cercano"""

    def decide(self, w: World):
        ball = w.ball
        if ball is None:
            self.set_state("SEARCH")
            return self.send(f"(turn {SEARCH_TURN})")

        #posesion pelota al alcance
        if ball.dist <= KICKABLE:
            self.m["possession_cycles"] += 1
            return self.with_ball(w)

        #cooperacion solo persigue el compañero mas cercano a la pelota 
        #(distancia compañero-pelota por ley de cosenos)
        closer_mate = any(dist_between(m, ball) < ball.dist - 1.0 for m in w.mates)
        #despues de nuestro saque, el receptor designado va por la pelota aunque el cobrador este mas cerca: asi otro jugador la toca primero (sin falta)
        receiver = (self.number == RECEIVER and
                    self.last_see - self.kickoff_cycle < RECEIVER_CYCLES and ball.dist < 22)
        if closer_mate and not receiver:
            self.set_state("SUPPORT")
            return self.support(w)

        self.set_state("CHASE")
        return self.go_to(ball, 100 if (w.stamina is None or w.stamina > 1500) else 60)

    def with_ball(self, w: World):
        goal = w.opp_goal
        if goal is not None and goal.dist <= SHOOT_RANGE:
            self.set_state("SHOOT")
            self.m["kicks"] += 1
            self.m["shots"] += 1
            return self.send(f"(kick 100 {self.shot_dir(w, goal):.0f})")

        #pase compañero adelantado (mas cerca de la porteria rival) y libre
        target = self.best_pass(w)
        if target is not None:
            self.set_state("PASS")
            self.m["kicks"] += 1
            self.m["passes"] += 1
            power = clamp(target.dist * PASS_POWER_K + 10, 30, 100)  # a calibrar
            return self.send(f"(kick {power:.0f} {target.dir:.0f})")

        self.set_state("DRIBBLE")
        if goal is None:
            #sin ver la porteria rival e ntonces girar hasta encontrarla
            return self.send("(turn 45)")
        self.m["kicks"] += 1
        return self.send(f"(kick 30 {goal.dir:.0f})")
    
    def shot_dir(self, w: World, goal):
        if TIRO_ESQUINA and w.pose:
            self.m["aimed_shots"] += 1
            y = shot_target([w.pose.absolute(o) for o in w.opps])
            return w.pose.relative(52.5, y).dir
        return goal.dir

    def best_pass(self, w: World):
        goal = w.opp_goal
        if goal is None:
            return None
        best, best_gap = None, 0.0
        for m in w.mates:
            if m.unum == 1 or not (3 < m.dist < 35):
                continue
            #debe estar mas cerca de la porteria rival que yo
            gain = goal.dist - dist_between(m, goal)
            #libre: ningun rival cerca del companero
            free = all(dist_between(o, m) > 4.0 for o in w.opps)
            if free and gain > best_gap and self.pass_lane_clear(m, w.opps):
                best, best_gap = m, gain
        return best

    @staticmethod
    def pass_lane_clear(mate, opponents):
        mx, my = mate.xy()
        for rival in opponents:
            rx, ry = rival.xy()
            along = (rx*mx + ry*my) / mate.dist**2
            lateral = abs(rx*my - ry*mx) / mate.dist
            if 0 < along < 1 and lateral < 2.2:
                return False
        return True

    def support(self, w: World):

        ball = w.ball
        if w.pose:
            bx, by = w.pose.absolute(ball)
            lanes = {6: -19, 7: 0, 8: 19, 9: -16, 10: 16, 11: 0}
            x = clamp(bx + (-6 if self.number <= 8 else 4), -30, 40)
            if bx > 0:
                x = min(x, bx - 1)
            dest = w.pose.relative(x, clamp(lanes[self.number] + 0.15*by, -28, 28))
            if dest.dist > 3:
                return self.go_to(dest, 60)
            return self.send(f"(turn {ball.dir:.0f})")
        if abs(ball.dir) > 25:
            return self.send(f"(turn {ball.dir:.0f})")
        if w.opp_goal is None or w.opp_goal.dist > 20:
            return self.send("(dash 60)")
        return self.send(f"(turn {ball.dir:.0f})")


if __name__ == "__main__":
    player_cli(Attacker, "attacker")
