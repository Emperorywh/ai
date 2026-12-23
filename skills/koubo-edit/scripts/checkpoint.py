"""把技能的可编辑文件按版本留档。仅收录技能本体，排除运行库、缓存、媒体和项目数据。"""
from pathlib import Path
import hashlib, json, os, re, zipfile
base=Path(__file__).resolve().parents[1]
def main():
    cfg=json.loads((base/'assets'/'defaults.json').read_text(encoding='utf-8-sig'))
    v=cfg['version']
    if not re.fullmatch(r'\d+\.\d+\.\d+',v):raise ValueError('版本格式应为三段数字')
    runtime=Path(os.environ.get('KOUBO_RUNTIME') or cfg['runtime']).resolve(strict=True)
    directory=runtime.parent/'versions'
    directory.mkdir(exist_ok=True)
    dest=directory/f'koubo-edit-{v}.zip'
    files={}
    for pat in ['SKILL.md','agents/openai.yaml','assets/defaults.json','assets/demo.json','references/*.md',
                'scripts/*.ps1','scripts/*.py','scripts/engine/*.py','scripts/engine/*.ps1',
                'scripts/engine/requirements.txt']:
        for p in sorted(base.glob(pat)):
            if not p.resolve().is_relative_to(base) or not p.is_file():raise ValueError(p)
            if p.suffix=='.py':compile(p.read_bytes(),str(p),'exec')
            files['koubo-edit/'+p.relative_to(base).as_posix()]=p.read_bytes()
    if not dest.exists():
        with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED) as z:
            for name,b in files.items():z.writestr(name,b)
    with zipfile.ZipFile(dest) as z:
        if set(z.namelist())!=set(files) or any(z.read(name)!=b for name,b in files.items()):
            raise SystemExit('本版本已有不同内容的快照，未覆盖。请核对版本号。')
    print(dest,len(files),'份文件，SHA-256',hashlib.sha256(dest.read_bytes()).hexdigest())
if __name__=='__main__':main()
