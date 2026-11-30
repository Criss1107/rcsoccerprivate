import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from torneo import main, read_match

class Torneo(unittest.TestCase):
    def rcg(self, *, active=11, end=True, skip=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / 'partido.rcg'
        players = ' '.join(f'(({s} {i}) 0 0x1 0 0)' for s in 'lr' for i in range(1,active+1))
        with path.open('w') as f:
            print('ULG5\n(server_param (half_time 150)(simulator_step 100)(nr_normal_halfs 2)(nr_extra_halfs 0))', file=f)
            print('(team 1 LosTroncos Visitante 0 0)\n(playmode 1 kick_off_l)', file=f)
            for cycle in range(1,3000):
                if cycle == 1501:
                    print('(playmode 1501 kick_off_r)', file=f)
                if cycle != skip:
                    print(f'(show {cycle} ((b) 0 0 0 0) {players})', file=f)
            if end:
                print('(playmode 3000 time_over)\n(team 3000 LosTroncos Visitante 3 2)', file=f)
        return path

    def test_lee_marcador_y_dos_tiempos(self):
        acta = read_match(self.rcg())
        self.assertEqual((acta['goles'],acta['formato_verificado']), ([3,2],True))

    def test_detecta_alineacion_incompleta(self):
        acta = read_match(self.rcg(active=10))
        self.assertFalse(acta['formato_verificado'])
        self.assertEqual(acta['minimo_jugadores_por_lado'], [[10,10],[10,10]])

    def test_detecta_registro_incompleto(self):
        self.assertFalse(read_match(self.rcg(skip=1700, end=False))['formato_verificado'])

    def test_parametros_reales_para_el_servidor(self):
        with tempfile.TemporaryDirectory() as directory, patch('sys.argv', ['torneo.py','servidor','--bin','/bin/true','--logs',directory]), patch('os.execv') as launch:
            main()
            args = launch.call_args.args[1]
            for option in ['server::half_time=150','server::simulator_step=100',
                           'server::nr_normal_halfs=2','server::nr_extra_halfs=0',
                           'server::penalty_shoot_outs=false']:
                self.assertIn(option,args)
