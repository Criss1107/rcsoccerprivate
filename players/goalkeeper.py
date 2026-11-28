if __package__:
    from .base_player import BasePlayer, player_cli
    from .perception import World
else:
    from base_player import BasePlayer, player_cli
    from perception import World

KICKABLE = 1.0
CATCHABLE = 1.1 #umbral conservador de intento, en metros
HOME_RADIUS = 5.0 #distancia maxima a la propia porteria al esperar
SALLY_RANGE = 12.0 #si la pelota esta mas cerca el portero sale a buscarla


def norm_angle(a):
    while a > 180:
        a -= 360
    while a <= -180:
        a += 360
    return a


class Goalkeeper(BasePlayer):
    """FSM: SEARCH -> POSITION -> CATCH / CLEAR -> RETURN."""
    last_catch = -100

    def decide(self, w: World):
        ball, og = w.ball, w.own_goal

        if ball is None:
            if og is not None and og.dist > HOME_RADIUS:
                self.set_state("RETURN")
                return self.go_to(og, 60)
            self.set_state("SEARCH")
            return self.send("(turn 60)")

        bx, by = w.pose.absolute(ball) if w.pose else (None, None)
        in_area = bx is not None and -51.8 < bx < -37 and abs(by) < 19
        if (in_area and ball.dist <= CATCHABLE and abs(ball.dir) <= 88
                and self.last_see - self.last_catch >= 6):
            self.set_state("CATCH")
            self.m["catches"] += 1  # intentos; el árbitro confirma la captura
            self.last_catch = self.last_see
            return self.send(f"(catch {ball.dir:.0f})")

        #si la pelota esta al alcance de los pies: despejar lejos de la porteria propia
        if ball.dist <= KICKABLE:
            self.set_state("CLEAR")
            if w.opp_goal is not None:
                d = w.opp_goal.dir
            elif og is not None:
                d = norm_angle(og.dir + 180) #lado contrario a mi porteria
            else:
                return self.send("(turn 55)")
            self.m["kicks"] += 1
            self.m["clearances"] += 1
            return self.send(f"(kick 100 {d:.0f})")

        #si la pelota esta cercana y yo estoy cerca de mi arco, salir a buscarla
        if ball.dist < SALLY_RANGE and in_area:
            self.set_state("POSITION")
            return self.go_to(ball, 100)

        if w.pose:
            #cubrir el ángulo entre la pelota y el centro del arco
            x = -49.5 if bx > -35 else -48
            y = max(-6, min(6, by*(x+52.5) / max(bx+52.5, 1)))
            target = w.pose.relative(x, y)
            if target.dist > 2.5:
                self.set_state("POSITION")
                return self.go_to(target, 70)
            self.set_state("POSITION")
            if abs(ball.dir) > 10:
                self.send(f"(turn {ball.dir:.0f})")
            return

        #volver a porteria si está lejos de la porteria
        if og is not None and og.dist > HOME_RADIUS:
            self.set_state("RETURN")
            return self.go_to(og, 60)

        self.set_state("POSITION")
        if abs(ball.dir) > 10:
            return self.send(f"(turn {ball.dir:.0f})")
        #alineado con la pelota y en su sitio


if __name__ == "__main__":
    player_cli(Goalkeeper, "goalkeeper")
