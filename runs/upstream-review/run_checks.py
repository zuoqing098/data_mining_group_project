"""Independent local checks; never edits source, task state or prior evidence."""
import hashlib, io, json, os, subprocess, sys, time, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
PY = ROOT / '.venv/Scripts/python.exe'
PRS = json.loads((OUT/'pr-snapshots.json').read_text(encoding='utf-8'))
STATE = json.loads((OUT/'remote-state.initial.json').read_text(encoding='utf-8'))

def save(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')

def run(task, label, args, cwd):
    start=time.monotonic()
    env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1', MPLCONFIGDIR=str(OUT/task/'mpl'), PYTHONUTF8='1')
    p=subprocess.run([str(a) for a in args],cwd=cwd,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace')
    folder=OUT/task/'logs'; folder.mkdir(parents=True,exist_ok=True)
    (folder/(label+'.log')).write_text(p.stdout+'\nSTDERR:\n'+p.stderr,encoding='utf-8')
    record={'command':[str(a) for a in args],'cwd':str(cwd),'exit_code':p.returncode,'seconds':time.monotonic()-start,'log':str(folder/(label+'.log')),'stdout_tail':p.stdout[-1800:],'stderr_tail':p.stderr[-1000:]}
    save(folder/(label+'.json'),record)
    print(task,label,p.returncode,p.stdout[-250:],flush=True)
    return record

def archive(task,sha):
    dest=OUT/task/'checkpoint'
    if dest.exists(): raise RuntimeError('Do not overwrite checkpoint '+str(dest))
    data=subprocess.check_output(['git','archive','--format=zip',sha],cwd=ROOT)
    dest.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z: z.extractall(dest)
    files={str(p.relative_to(dest)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in dest.rglob('*') if p.is_file()}
    save(OUT/task/'source-integrity.json',{'sha':sha,'files':files,'archive_sha256':hashlib.sha256(data).hexdigest()})
    return dest

if __name__=='__main__':
    for task,num in [('P00',6),('P01',4),('P02',5),('P03',7),('P04a',9),('P04b',10),('P05',8)]:
        archive(task,PRS[str(num)]['head_sha'])
        save(OUT/task/'task-definition.json',STATE['tasks'][task])
    main=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    archive('shared-main',main)
    run('P02','pip-check',[PY,'-m','pip','check'],OUT/'P02/checkpoint')
    run('P02','environment',[PY,'-m','pip','list','--format=json'],OUT/'P02/checkpoint')
    run('P02','pytest',[PY,'-m','pytest','-q','-p','no:cacheprovider','--basetemp',OUT/'P02/pytest-tmp'],OUT/'P02/checkpoint')
    run('P05','pytest-formal-import',[PY,'-m','pytest','-q','-p','no:cacheprovider','tests/test_formal_import.py','--basetemp',OUT/'P05/pytest-tmp'],OUT/'P05/checkpoint')
    run('shared-main','pytest-analysis',[PY,'-m','pytest','-q','-p','no:cacheprovider','tests/test_analysis.py','--basetemp',OUT/'shared-main/pytest-tmp'],OUT/'shared-main/checkpoint')
