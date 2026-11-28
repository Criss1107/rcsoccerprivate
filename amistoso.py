"""Ejecuta un amistoso local 11 vs 11 y guarda un archivo rcg para ver el partido ya jugado"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

from torneo import read_match

ROOT = Path(__file__).resolve().parent

def wait_for_line(path, text, process, seconds):
    deadline = time.monotonic() + seconds
    while process.poll() is None and time.monotonic() < deadline:
        if path.exists() and text in path.read_text(errors='replace'):
            return
        time.sleep(0.1)
    raise RuntimeError(f'No se confirmó «{text}». Consulta {path}.')

def match(args):
    executable = (shutil.which(args.bin) or args.bin) if args.bin else (
        shutil.which('rcssserver') or str(Path.home()/'robocup2d/tools/rcssserver'))
    if not Path(executable).is_file():
        raise ValueError('Indica el ejecutable con --bin /ruta/a/rcssserver.')
    folder = Path(args.logs).resolve()/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    folder.mkdir(parents=True)
    print(f'Carpeta del amistoso: {folder}', flush=True)
    processes = []

    def start(name, command):
        path = folder / f'{name}.log'
        with path.open('w') as log:
            p = subprocess.Popen([sys.executable,'-u',*command], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        processes.append(p)
        return path,p

    try:
        log, server = start('server',['torneo.py','servidor','--bin',executable,'--port',str(args.port),'--logs',str(folder)])
        wait_for_line(log,'Hit CTRL-C to exit',server,20)
        teams = []
        for name in ('LosTroncos','Visitante'):
            log,p = start(name,['manager.py','--team',name,'--port',str(args.port),'--log-dir',str(folder/'equipos')])
            wait_for_line(log,'11/11',p,35)
            teams.append(p)
            print(f'{name}: 11/11 conectados.', flush=True)
        end = time.monotonic()+600
        while server.poll() is None:
            if any(p.poll() not in (None,0) for p in teams):
                raise RuntimeError(f'Falló un equipo. Consulta los .log en {folder}')
            if time.monotonic() > end:
                raise TimeoutError('El partido superó 10 minutos.')
            time.sleep(0.3)
        files = list(folder.rglob('*.rcg'))
        if server.returncode or len(files)!=1:
            raise RuntimeError('El servidor terminó sin generar un único RCG. Consulta server.log.')
        data = read_match(files[0])
        data['rcg'] = str(files[0].relative_to(folder))
        codes = [p.wait(timeout=13) for p in teams]
        data['salida_equipos'] = codes
        managers = [json.loads(p.read_text()) for p in (folder/'equipos').glob('*/manager.json')]
        data['reinicios_por_equipo'] = {m['team']:m['total_restarts'] for m in managers}
        data['cierre_limpio'] = codes == [0,0] and len(managers)==2 and all(m['status']=='time_up' for m in managers)
        out = json.dumps(data,indent=2,ensure_ascii=False)
        (folder/'resultado.json').write_text(out+'\n')
        print(out, flush=True)
        return 0 if data['formato_verificado'] and data['cierre_limpio'] else 1
    finally:
        for p in reversed(processes):
            if p.poll() is None:
                p.terminate()
        for p in processes:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--bin',help='Ruta al servidor oficial o a su lanzador.')
    cli.add_argument('--port',type=int,default=6000)
    cli.add_argument('--logs',default=str(ROOT/'logs'/'amistosos'))
    try:
        return match(cli.parse_args())
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(exc,file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130

if __name__ == '__main__':
    sys.exit(main())
