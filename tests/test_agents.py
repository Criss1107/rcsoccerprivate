import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from players.attacker import Attacker
from players.base_player import BasePlayer
from players.defender import Defender
from players.goalkeeper import Goalkeeper
from players.perception import Mate, Obj, Pose, World, parse_see

def agent(kind, number=1, side='l'):
    roles = {Attacker:'attacker', Goalkeeper:'goalkeeper', Defender:'defender'}
    player = kind('UD', number, roles[kind])
    player.side, player.play_mode = side, 'play_on'
    player.send = Mock()
    return player

def observations(side, x, y, yaw, ball):
    #las coordenadas de referencia son globales
    pose = Pose(x, y, yaw)
    sign = 1 if side == 'l' else -1
    data = []
    for name, fx, fy in [('f c',0,0), ('f p l t',-36,-20.16), ('f l b',-52.5,34)]:
        obj = pose.relative(sign*fx,sign*fy)
        data.append(f'(({name}) {obj.dist:.6f} {obj.dir:.6f})')
    return '(see 57 ' + ' '.join(data) + f' ((b) {ball.dist} {ball.dir}))'

class Protocol(unittest.TestCase):
    def test_cada_dorsal_usa_el_puerto_asignado_y_termina(self):
        for side in 'lr':
            for n in range(1,12):
                kind = Goalkeeper if n == 1 else Defender if n <= 5 else Attacker
                role = {Goalkeeper:'goalkeeper', Defender:'defender', Attacker:'attacker'}[kind]
                with self.subTest(side=side,n=n), tempfile.TemporaryDirectory() as tmp:
                    player = kind('UD',n,role,log_dir=tmp)
                    peer = ('127.0.0.1',40100+n)
                    def packet(s): return (s.encode() + b'\0',peer)
                    frames = [packet(f'(init {side} {n} before_kick_off)'),
                              packet('(hear 1 referee play_on)'), packet('(sense_body 1 (stamina 8000 1 1))'),
                              packet('(see 1 ((b) 7 0))'),packet('(see 1 ((b) 7 0))'),
                              packet('(hear 1500 referee half_time)'),packet('(hear 1500 referee before_kick_off)'),
                              packet('(hear 1501 referee play_on)'), packet('(see 1501 ((b) 3 13))'),
                              packet('(hear 3000 referee time_up)')]
                    with patch('players.base_player.socket.socket') as socket, patch('signal.signal'):
                        sock = socket.return_value
                        sock.recvfrom.side_effect = frames
                        player.start()
                        calls = [call.args for call in sock.sendto.call_args_list]
                    self.assertEqual(calls[0][1], ('127.0.0.1',6000))
                    self.assertEqual(b'(goalie)' in calls[0][0], n == 1)
                    self.assertTrue(all(addr == peer for _,addr in calls[1:]))
                    self.assertEqual(calls[-1][0], b'(bye)\0')
                    log = json.loads((Path(tmp)/f'player_{n}.json').read_text())
                    self.assertEqual((log['status'],log['counters']['cycles']),('time_up',2))

    def test_restart_uses_old_number(self):
        player = Attacker('UD',10,'attacker')
        player.sock = Mock()
        peer = ('127.0.0.1',40199)
        player.sock.recvfrom.return_value = (b'(reconnect r kick_off_r)\0',peer)
        player.init_connection(True)
        calls = player.sock.sendto.call_args_list
        self.assertEqual(calls[0].args,(b'(reconnect UD 10)\0',('127.0.0.1',6000)))
        self.assertEqual(player.server_addr,peer)

    def test_error_del_servidor_no_confirma_conexion(self):
        p = Attacker('UD',9,'attacker')
        p.sock = Mock()
        p.sock.recvfrom.return_value = (b'(error no_more_team)\0',('127.0.0.1',6000))
        self.assertFalse(p.init_connection())

class Roles(unittest.TestCase):
    def test_pose_simetrica_y_porteria(self):
        for side in 'lr':
            w = parse_see(observations(side, -44, 3, -20, Obj(1, 10)), 'UD', side)
            self.assertAlmostEqual(w.pose.x,-44, places=4)
            self.assertAlmostEqual(w.pose.heading,-20,places=4)
            self.assertAlmostEqual(w.opp_goal.dist, math.hypot(96.5,3),places=4)

    def test_arquero_solo_atrapa_en_el_area_y_respeta_la_espera(self):
        for side in 'lr':
            p = agent(Goalkeeper, side=side)
            p.on_see(observations(side,-46,0,0, Obj(1,0)))
            p.send.assert_called_once_with('(catch 0)')
            p.on_see(observations(side,-46,0,0, Obj(0.7,0)).replace('see 57','see 58'))
            self.assertEqual(p.m['catches'],1)
            self.assertEqual(p.state,'CLEAR')
            p.on_see(observations(side,-35,0,0, Obj(0.7,0)).replace('see 57','see 75'))
            self.assertEqual(p.state,'CLEAR')

    def test_arquero_no_atrapa_sin_referencias(self):
        p = agent(Goalkeeper)
        p.decide(World(ball=Obj(.9,0), own_goal=Obj(3,165)))
        self.assertEqual(p.state,'CLEAR')
        self.assertEqual(p.m['catches'],0)

    def test_tiro_pase_o_conduccion_segun_la_jugada(self):
        p = agent(Attacker,10)
        w = World(ball=Obj(.7,0),opp_goal=Obj(19,0))
        p.decide(w)
        self.assertEqual(p.state,'SHOOT')
        w.opp_goal, w.mates = Obj(40,0), [Mate(16,0,9)]
        p.decide(w)
        self.assertEqual(p.state,'PASS')
        w.opps = [Obj(8,0)]
        p.decide(w)
        self.assertEqual(p.state,'DRIBBLE')

    def test_compara_distancia_del_companero_al_balon(self):
        p = agent(Attacker,10)
        p.decide(World(ball=Obj(6,0),mates=[Mate(7.5,0,9)]))
        self.assertEqual(p.state,'SUPPORT')

    def test_defensa_intercepta_y_despeja_en_sentido_contrario_a_su_arco(self):
        p = agent(Defender,3)
        p.decide(World(ball=Obj(10,0)))
        self.assertEqual(p.state,'INTERCEPT')
        p.decide(World(ball=Obj(.6,-5),own_goal=Obj(8,0)))
        p.send.assert_called_with('(kick 100 180)')

    def test_saque_propio_y_rival(self):
        p = agent(Attacker,11,side='r')
        w = World(ball=Obj(.7,0),opp_goal=Obj(52,0))
        p.on_hear('(hear 30 referee kick_off_l)')
        p.play_restart(w)
        p.send.assert_not_called()
        p.on_hear('(hear 31 referee kick_off_r)')
        p.play_restart(w)
        p.send.assert_called_once_with('(kick 65 0)')

    def test_cesion_del_saque_al_arquero(self):
        for kind, n in [(Goalkeeper,1),(Attacker,10)]:
            p = agent(kind,n)
            p.on_hear('(hear 3 referee goalie_catch_ball_l)')
            p.on_hear('(hear 3 referee free_kick_l)')
            p.play_restart(World(ball=Obj(.5,0),opp_goal=Obj(80,5)))
            self.assertEqual(p.m['restart_kicks'],int(n == 1))

    def test_inicio_en_campo_propio_y_separado(self):
        positions = [BasePlayer('UD',n,'player').start_position() for n in range(1,12)]
        self.assertTrue(all(x<0 for x,y in positions))
        self.assertEqual(len(set(positions)),11)
