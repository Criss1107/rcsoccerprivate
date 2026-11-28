"""Inicia los 11 agentes en orden de dorsal y supervisa sus procesos"""
import argparse
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

from players.base_player import save_json

ROOT = Path(__file__).resolve().parent
ROLES = ['goalkeeper'] + ['defender'] * 4 + ['attacker'] * 6

@dataclass
class Slot:
    number: int
    role: str
    restarts: int = 0
    process: subprocess.Popen = None

def launch_player(slot, args, folder):
    attempt = folder if not slot.restarts else folder / f'reinicio_{slot.restarts}'
    attempt.mkdir(exist_ok=True)
    cmd = [sys.executable, '-m', 'players.' + slot.role, str(slot.number),
           '--team', args.team, '--host', args.host, '--port', str(args.port),
           '--log-dir', str(attempt)]
    if slot.restarts:
        cmd.append('--reconnect')
    slot.process = subprocess.Popen(cmd, cwd=ROOT)
    return attempt / f'player_{slot.number}.json'

def cleanup(slots):
    for slot in slots:
        if slot.process and slot.process.poll() is None:
            slot.process.terminate()
    for slot in slots:
        if slot.process:
            try:
                slot.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                slot.process.kill()
                slot.process.wait()

def run_team(args):
    folder = Path(args.log_dir).resolve() / (args.team + '-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    folder.mkdir(parents=True)
    print(f'Registros del equipo: {folder}', flush=True)
    slots = [Slot(i, role) for i, role in enumerate(ROLES, 1)]
    started = time.monotonic()
    status = 'error'
    try:
        for slot in slots:
            marker = launch_player(slot, args, folder)
            deadline = time.monotonic() + 12
            while not marker.exists() and slot.process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.025)
            if not marker.exists() or json.loads(marker.read_text())['status'] != 'connected':
                raise RuntimeError(f'No se confirmó el dorsal {slot.number}. Revisa el servidor, el puerto y el nombre del equipo.')
        print(f'{args.team}: 11/11 dorsales confirmados.', flush=True)
        finish_deadline = None
        while True:
            codes = [slot.process.poll() for slot in slots]
            if all(code == 0 for code in codes):
                status = 'time_up'
                return 0
            if 0 in codes:
                if finish_deadline is None:
                    finish_deadline = time.monotonic() + 8
                if time.monotonic() > finish_deadline:
                    raise RuntimeError('Hubo señal de fin, pero faltan confirmaciones de jugadores.')
            else:
                for slot, code in zip(slots, codes):
                    if code is not None:
                        if slot.restarts >= 2:
                            raise RuntimeError(f'Reconexión agotada para #{slot.number}.')
                        slot.restarts += 1
                        print(f'#{slot.number}: reconexión {slot.restarts} con el mismo dorsal.', flush=True)
                        launch_player(slot, args, folder)
            time.sleep(0.15)
    except KeyboardInterrupt:
        status = 'interrumpido'
        return 130
    finally:
        cleanup(slots)
        save_json(folder / 'manager.json', dict(team=args.team, status=status, seconds=round(time.monotonic()-started,1),
                  restarts={f'{s.role}-{s.number}':s.restarts for s in slots},
                  total_restarts=sum(s.restarts for s in slots)))

def stop(signum, frame):
    raise KeyboardInterrupt

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--team', default='LosTroncos')
    cli.add_argument('--host', default='127.0.0.1')
    cli.add_argument('--port', type=int, default=6000)
    cli.add_argument('--log-dir', default='logs/equipos')
    args = cli.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,15}', args.team):
        cli.error('Usa un nombre de equipo de 1 a 15 caracteres: letras ASCII, números, guion o guion bajo.')
    if not 1 <= args.port <= 65535:
        cli.error('Puerto fuera de rango.')
    signal.signal(signal.SIGTERM, stop)
    try:
        return run_team(args)
    except (OSError, RuntimeError) as exc:
        print(exc, file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
