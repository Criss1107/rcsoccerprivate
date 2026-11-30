import math

LANES = {2: -18.0, 3: -6.0, 4: 6.0, 5: 18.0}  #carril (y) de cada defensa


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def defender_target(number, ball, opps):

    bx, by = ball
    line_x = clamp(bx - 14.0, -38.0, -20.0)  #la línea sigue a la pelota
    lane = LANES.get(number, 0.0)
    y = clamp(lane + 0.25 * (by - lane), -30.0, 30.0)  #se corre un poco hacia la pelota
    x = line_x
    #marcaje: rival más cercano a mi punto, en mi zona y cerca de la línea
    best, best_d = None, 9.0
    for ox, oy in opps:
        if ox < line_x + 10.0 and abs(oy - lane) < 9.0:
            d = math.hypot(ox - line_x, oy - y)
            if d < best_d:
                best, best_d = (ox, oy), d
    if best:
        ox, oy = best
        x = clamp(ox - 2.0, -40.0, line_x + 6.0)  #entre el rival y mi arco
        y = clamp(0.5 * y + 0.5 * oy, -30.0, 30.0)
    return x, y


def clear_target(ball):
    bx, by = ball
    side = -1.0 if by < 0 else 1.0
    return min(bx + 25.0, 30.0), side * 28.0


def shot_target(opps, post=4.5):
    keeper_y, best = None, 6.0
    for ox, oy in opps:
        d = math.hypot(ox - 52.5, oy)
        if d < best:
            keeper_y, best = oy, d
    if keeper_y is None:
        return 0.0
    return -post if keeper_y > 0 else post