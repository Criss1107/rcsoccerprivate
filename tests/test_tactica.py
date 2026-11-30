import unittest
from unittest.mock import Mock, patch

from players.attacker import Attacker
from players.defender import Defender
from players.perception import Obj, Pose, World
from players.tactica import clear_target, defender_target, shot_target


def agent(kind, number, role):
    p = kind('UD', number, role)
    p.side, p.play_mode = 'l', 'play_on'
    p.send = Mock()
    return p


class Funciones(unittest.TestCase):
    def test_linea_defensiva_sigue_a_la_pelota(self):
        self.assertEqual(defender_target(3, (0, 0), []), (-20.0, -4.5))
        self.assertEqual(defender_target(3, (-45, 0), [])[0], -38.0)
        self.assertEqual(defender_target(5, (-20, 30), [])[1], 21.0)

    def test_marcaje_se_pone_entre_rival_y_arco(self):
        x, y = defender_target(3, (0, 0), [(-25.0, -5.0)])
        self.assertEqual((x, round(y, 2)), (-27.0, -4.75))
        #un rival de otra zona no se marca
        self.assertEqual(defender_target(3, (0, 0), [(-25.0, 25.0)]), (-20.0, -4.5))

    def test_despeje_a_la_banda(self):
        self.assertEqual(clear_target((-40, -3)), (-15.0, -28.0))
        self.assertEqual(clear_target((20, 5)), (30.0, 28.0))

    def test_tiro_al_lado_libre(self):
        self.assertEqual(shot_target([(51, 2)]), -4.5)
        self.assertEqual(shot_target([(51, -3)]), 4.5)
        self.assertEqual(shot_target([(30, 0)]), 0.0)  #no es el portero
        self.assertEqual(shot_target([]), 0.0)


class Agentes(unittest.TestCase):
    def test_defensa_vuelve_a_su_carril(self):
        p = agent(Defender, 3, 'defender')
        pose = Pose(-30, 0, 0)
        with patch('players.defender.ZONA_DEF', True):
            p.decide(World(ball=pose.relative(0, 0), pose=pose))
        self.assertEqual(p.state, 'COVER')
        self.assertTrue(p.send.call_args.args[0].startswith('(turn'))

    def test_defensa_en_su_punto_mira_la_pelota(self):
        p = agent(Defender, 3, 'defender')
        pose = Pose(-20, -0.75, 0)  #su punto cuando la pelota está en (0, 15)
        with patch('players.defender.ZONA_DEF', True):
            p.decide(World(ball=pose.relative(0, 15), pose=pose))
        p.send.assert_called_once_with('(turn 38)')

    def test_defensa_despeja_a_la_banda(self):
        p = agent(Defender, 3, 'defender')
        pose = Pose(-40, 3, 0)
        with patch('players.defender.ZONA_DEF', True):
            p.decide(World(ball=Obj(.7, 0), pose=pose))
        self.assertEqual(p.state, 'CLEAR')
        self.assertTrue(p.send.call_args.args[0].startswith('(kick 100'))

    def test_sin_pose_se_mantiene_el_comportamiento_anterior(self):
        p = agent(Defender, 3, 'defender')
        with patch('players.defender.ZONA_DEF', True):
            p.decide(World(ball=Obj(10, 0)))
        self.assertEqual(p.state, 'INTERCEPT')

    def test_delantero_tira_al_lado_libre(self):
        p = agent(Attacker, 10, 'attacker')
        pose = Pose(35, 0, 0)
        w = World(ball=Obj(.7, 0), opp_goal=pose.relative(52.5, 0), pose=pose,
                  opps=[pose.relative(51, 2)])
        with patch('players.attacker.TIRO_ESQUINA', True):
            p.decide(w)
        self.assertEqual(p.state, 'SHOOT')
        p.send.assert_called_once_with('(kick 100 -14)')

    def test_delantero_sin_pose_tira_al_centro(self):
        p = agent(Attacker, 10, 'attacker')
        with patch('players.attacker.TIRO_ESQUINA', True):
            p.decide(World(ball=Obj(.7, 0), opp_goal=Obj(19, 7)))
        p.send.assert_called_once_with('(kick 100 7)')


if __name__ == '__main__':
    unittest.main()