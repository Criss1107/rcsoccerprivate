"""Servidor del amistoso 2 x 1500 y lectura del acta RCG. Solo biblioteca estandar"""
import argparse
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import sys
from datetime import datetime

HALF = 1500
TEAM = re.compile(r'^\(team \d+ (\S+) (\S+) (\d+) (\d+)(?=[ )])')
MODE = re.compile(r'^\(playmode (\d+) ([\w]+)\)')
SHOW = re.compile(r'^\(show (\d+) ')
PLAYER = re.compile(r'\(\(([lr]) (\d+)\) -?\d+ (0x[\da-fA-F]+|\d+) ')
PAR = re.compile(r'\(([\w]+) ([^()]+)\)')

def read_match(path):
    opener = gzip.open if path.suffix == '.gz' else open
    params, teams, goals = {}, None, None
    final = None
    second_kickoff = False
    frames = [0, 0]
    cycles = set()
    smallest = [[11, 11], [11, 11]]
    with opener(path, 'rt', encoding='utf-8') as stream:
        if stream.readline().strip() not in ('ULG4', 'ULG5', 'ULG6'):
            raise ValueError('Se requiere un RCG de texto ULG4, ULG5 o ULG6.')
        for line in stream:
            if line.startswith('(server_param '):
                params = dict(PAR.findall(line))
            elif line.startswith('(team '):
                m = TEAM.match(line)
                if m:
                    teams, goals = list(m.group(1, 2)), [int(m[3]), int(m[4])]
            elif line.startswith('(playmode '):
                m = MODE.match(line)
                if m and m[2] == 'time_over':
                    final = int(m[1])
                if m and m[2] == 'kick_off_r' and HALF <= int(m[1]) <= HALF+1:
                    second_kickoff = True
            elif line.startswith('(show ') and final is None:
                m = SHOW.match(line)
                if not m or int(m[1]) < 1:
                    continue
                cycle = int(m[1])
                cycles.add(cycle)
                half = int(cycle > HALF)
                on_field = {'l': set(), 'r': set()}
                for side, number, state in PLAYER.findall(line):
                    if int(state, 0) & 1:
                        on_field[side].add(int(number))
                frames[half] += 1
                for idx, side in enumerate(('l', 'r')):
                    smallest[half][idx] = min(smallest[half][idx], len(on_field[side]))
    problems = []
    expected = {'half_time': 150, 'simulator_step': 100, 'nr_normal_halfs': 2, 'nr_extra_halfs': 0}
    for key, value in expected.items():
        if params.get(key) != str(value):
            problems.append(f'{key}={params.get(key)} (esperado {value})')
    if not teams or not goals:
        problems.append('Falta el marcador de los equipos.')
    if not second_kickoff:
        problems.append('No consta el saque del segundo tiempo en 1500/1501.')
    if final != HALF*2:
        problems.append(f'Fin registrado: {final} (esperado 3000).')
    #el servidor puede omitir el cuadro de descanso y escribe aparte el final
    expected_cycles = set(range(1, HALF*2)) - {HALF}
    missing = len(expected_cycles - cycles)
    if missing:
        problems.append(f"Faltan {missing} ciclos de juego en el registro.")
    for i in range(2):
        if not frames[i] or smallest[i] != [11, 11]:
            problems.append(f'Tiempo {i+1}: no se pudo acreditar 11 contra 11 en todos los cuadros observados.')
    return dict(equipos=teams, goles=goals, ciclo_final=final,
                saque_segundo_tiempo=second_kickoff, cuadros_por_tiempo=frames,
                minimo_jugadores_por_lado=[v if n else None for v,n in zip(smallest, frames)],
                observaciones=problems, formato_verificado=not problems)

def start_server(args):
    executable = shutil.which(args.bin)
    if not executable:
        raise ValueError('Indica la ruta de rcssserver con --bin o instala el servidor.')
    if not 1 <= args.port <= 65533:
        raise ValueError('Se requieren tres puertos consecutivos válidos.')
    run = Path(args.logs).resolve() / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    run.mkdir(parents=True)
    #un paso de 100 ms simulado da 10 ciclos/segundo. Usar 150 en half_time
    options = {'port':args.port, 'coach_port':args.port+1, 'olcoach_port':args.port+2,
               'simulator_step':100, 'slow_down_factor':1, 'half_time':150,
               'nr_normal_halfs':2, 'nr_extra_halfs':0, 'penalty_shoot_outs':'false',
               'auto_mode':'true', 'synch_mode':'false', 'connect_wait':1200, 'kick_off_wait':30,
               'game_over_wait':15, 'fullstate_l':'false', 'fullstate_r':'false',
               'game_logging':'true', 'game_log_version':5, 'game_log_compression':0,
               'game_log_dir':run, 'text_logging':'true', 'text_log_dir':run,
               'keepaway_logging':'false'}
    print(f'Registros de este partido: {run}', flush=True)
    os.execv(executable, [executable, *(f'server::{key}={val}' for key,val in options.items())])

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest='command', required=True)
    server = commands.add_parser('servidor', help='Inicia un servidor oficial local para dos equipos.')
    server.add_argument('--bin', default='rcssserver')
    server.add_argument('--port', type=int, default=6000)
    server.add_argument('--logs', default='logs/partidos')
    result = commands.add_parser('resultado', help='Comprueba el formato del partido y lee los goles.')
    result.add_argument('rcg', type=Path)
    args = cli.parse_args()
    try:
        if args.command == 'servidor':
            start_server(args)
        else:
            data = read_match(args.rcg)
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0 if data['formato_verificado'] else 1
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2

if __name__ == '__main__':
    sys.exit(main())
