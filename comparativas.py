
import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OWN = 'LosTroncos'
FOLDER = re.compile(r'Carpeta del amistoso: (.+)')


def run_one(i, args, env, out):
 
    swap = i % 2 == 1
    side = 'visitante' if swap else 'local'
    cmd = [sys.executable, 'amistoso.py', '--port', str(args.port + 10 * i),
           '--logs', str(out / '_crudos'), '--rival-name', args.rival_name]
    if args.bin:
        cmd += ['--bin', args.bin]
    if args.rival_dir:
        cmd += ['--rival-dir', args.rival_dir]
    if swap:
        cmd.append('--swap')
    print(f'\n== Partido {i + 1}/{args.partidos} ({side}) ==', flush=True)
    proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=args.timeout)
    found = FOLDER.search(proc.stdout)
    row = dict(partido=i + 1, lado=side, rival=args.rival_name, GF='', GC='', dif='',
               reinicios='', formato_ok=False, nota='')
    if not found or not (Path(found[1].strip()) / 'resultado.json').is_file():
        row['nota'] = ('sin resultado: ' + (proc.stderr.strip().splitlines() or ['revisa los .log'])[-1])[:120]
        return row
    folder = Path(found[1].strip())
    data = json.loads((folder / 'resultado.json').read_text())
    teams, goals = data['equipos'], data['goles']
    if OWN not in teams:
        row['nota'] = f'equipos en el acta: {teams}'
        return row
    k = teams.index(OWN)
    gf, gc = goals[k], goals[1 - k]
    row.update(GF=gf, GC=gc, dif=gf - gc,
               reinicios=data.get('reinicios_por_equipo', {}).get(OWN, 0),
               formato_ok=bool(data.get('formato_verificado') and data.get('cierre_limpio')),
               nota='; '.join(data.get('observaciones', []))[:120])
    dest = out / f'partido_{i + 1:02d}_{side}'
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(folder / 'resultado.json', dest / 'resultado.json')
    rcg = folder / data['rcg']
    if rcg.is_file():
        shutil.copy2(rcg, dest / rcg.name)
    return row


def markdown(rows):
    head = ['Partido', 'Lado', 'Rival', 'GF', 'GC', 'Dif', 'Reinicios', 'Formato OK']
    lines = ['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)]
    for r in rows:
        lines.append(f"| {r['partido']} | {r['lado']} | {r['rival']} | {r['GF']} | {r['GC']} | "
                     f"{r['dif']} | {r['reinicios']} | {'sí' if r['formato_ok'] else 'NO'} |")
    ok = [r for r in rows if r['GF'] != '']
    if ok:
        gf, gc = sum(r['GF'] for r in ok), sum(r['GC'] for r in ok)
        w = sum(r['dif'] > 0 for r in ok)
        d = sum(r['dif'] == 0 for r in ok)
        lines.append(f"| **Total** | | | **{gf}** | **{gc}** | **{gf - gc}** | "
                     f"**{sum(r['reinicios'] for r in ok)}** | G{w}-E{d}-P{len(ok) - w - d} |")
        if len(ok) > 1:

            import statistics

        difs = [r['dif'] for r in ok]
        m, e = statistics.mean(difs), statistics.stdev(difs) / len(difs) ** 0.5
        lines.append(f'\nDiferencia media por partido: {m:+.2f} ± {e:.2f} (error estándar, n={len(difs)})')
    return '\n'.join(lines)


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument('--bin', help='Ruta a rcssserver.')
    cli.add_argument('--partidos', type=int, default=6, help='Cantidad par para que quede mitad local y mitad visitante.')
    cli.add_argument('--port', type=int, default=6000)
    cli.add_argument('--rival-dir', help='Carpeta de la versión anterior del proyecto (con su manager.py).')
    cli.add_argument('--rival-name', default='Visitante')
    cli.add_argument('--set', action='append', default=[], metavar='VAR=VALOR',
                     help='Parámetro a probar (uno solo por serie), p. ej. SHOOT_RANGE=20 o PASS_POWER_K=2.0.')
    cli.add_argument('--label', help='Nombre de la serie. Por defecto: base o el parámetro probado.')
    cli.add_argument('--out', default=str(ROOT / 'resultados'))
    cli.add_argument('--timeout', type=int, default=900, help='Segundos máximos por partido.')
    args = cli.parse_args()
    if len(args.set) > 1:
        cli.error('Cambia un parámetro a la vez: usa un solo --set por serie.')
    env = dict(os.environ)
    for item in args.set:
        key, _, value = item.partition('=')
        env[key] = value
    label = args.label or (args.set[0].replace('=', '_') if args.set else 'base')
    out = Path(args.out) / label
    out.mkdir(parents=True, exist_ok=True)

    rows = []
    for i in range(args.partidos):
        try:
            rows.append(run_one(i, args, env, out))
        except subprocess.TimeoutExpired:
            rows.append(dict(partido=i + 1, lado='?', rival=args.rival_name, GF='', GC='', dif='',
                             reinicios='', formato_ok=False, nota='timeout'))
        r = rows[-1]
        print(f"   -> GF {r['GF']} GC {r['GC']} reinicios {r['reinicios']} {r['nota']}", flush=True)
        with (out / 'tabla_III.csv').open('w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    table = markdown(rows)
    (out / 'tabla_III.md').write_text(f'Serie: {label}\n\n{table}\n')
    print(f'\nSerie: {label}\n{table}\n\nArchivos en {out}')


if __name__ == '__main__':
    main()