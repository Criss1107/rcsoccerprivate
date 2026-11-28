import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import manager

class ManagerTests(unittest.TestCase):
    def run_example(self, failure):
        with tempfile.TemporaryDirectory() as tmp:
            args = argparse.Namespace(team='UD',log_dir=tmp,host='localhost',port=6000)
            launches = []

            def launch(slot, args, folder):
                launches.append((slot.number,slot.restarts))
                slot.process = Mock()
                #mantener vivos los otros diez jugadores durante la reconexión.
                slot.process.poll.side_effect = None
                if failure and not slot.restarts:
                    slot.process.poll.side_effect = iter([1 if slot.number == 6 else None,0,0,0])
                else:
                    slot.process.poll.return_value = 0
                path = folder / f'player_{slot.number}.json'
                path.write_text('{"status":"connected"}')
                return path

            with patch('manager.launch_player',side_effect=launch), patch('time.sleep'):
                self.assertEqual(manager.run_team(args),0)
            report = json.loads(next(Path(tmp).rglob('manager.json')).read_text())
            return launches,report

    def test_time_up_no_reinicia_jugadores(self):
        launches,report = self.run_example(False)
        self.assertEqual(len(launches),11)
        self.assertEqual((report['status'],report['total_restarts']),('time_up',0))

    def test_fallo_del_seis_se_reconecta_con_el_mismo_dorsal(self):
        launches,report = self.run_example(True)
        self.assertEqual(launches[-1],(6,1))
        self.assertEqual(len(launches),12)
        self.assertEqual(report['total_restarts'],1)
