"""新片只读输入。每次冻结当前处理代码和偏好，分离运行库、媒体缓存、工程与成品。"""
from pathlib import Path
import argparse, datetime, hashlib, json, os, shutil, subprocess, sys, uuid

BASE=Path(__file__).resolve().parents[1]
def write(path, obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--video',action='append',required=True,type=Path)
    parser.add_argument('--demo',action='store_true')
    for n in ('runtime','script','project'):
        parser.add_argument('--'+n,type=Path,required=n=='runtime')
    parser.add_argument('--analyze',action='store_true')
    opt=parser.parse_args()
    rt=opt.runtime.resolve(strict=True)
    paths=[p.resolve(strict=True) for p in opt.video]
    if len(set(paths))!=len(paths) or not all(p.is_file() for p in paths):
        raise SystemExit('请逐个指定不同的口播原片')
    src=paths[0]
    ref=opt.script.resolve(strict=True) if opt.script else None
    if ref:
        if not ref.is_file() or ref in paths:raise SystemExit('请使用独立的 UTF-8 台本')
        if not ref.read_text(encoding='utf-8-sig').strip():raise SystemExit('台本为空。无台本时省略 -Script')
    cfg=json.loads((BASE/'assets/defaults.json').read_text(encoding='utf-8-sig'))
    if opt.demo:cfg.update(json.loads((BASE/'assets/demo.json').read_text(encoding='utf-8-sig')))
    key=datetime.datetime.now().strftime('%Y%m%d_%H%M%S_')+uuid.uuid4().hex[:8]
    root=(opt.project or rt.parent/'work'/key).resolve()
    if root.exists():raise SystemExit('工程目录已存在，未写入。续作请运行已有工程中的 制作\\开始.ps1')
    if root.is_relative_to(rt) or root.is_relative_to(BASE):raise SystemExit('请将临时工程放在独立工作目录')
    cache=rt.parent/'projects'/key
    for f in ('bin/ffmpeg.exe','bin/ffprobe.exe','python/python.exe','extras','fonts/Caption.ttf','fonts/NotoBold.otf'):
        if not (rt/f).exists():raise SystemExit('缺少本地组件 '+str(rt/f))
    # 只复制小型脚本、授权字体和版本信息，素材与推理模型保持原位。
    root.mkdir(parents=True)
    cache.mkdir(parents=True)
    engine=root/'制作'
    shutil.copytree(BASE/'scripts'/'engine',engine,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copytree(rt/'fonts',cache/'fonts')
    if len(paths)>1:
        sys.path.insert(0,str(engine))
        from sources import assemble
        src,cfg['sources']=assemble(paths,cache,rt)
        (engine/'数据').mkdir(exist_ok=True)
        write(engine/'数据'/'原片映射.json',cfg['sources'])
    if opt.demo:write(engine/'分镜.json',{'groups':[],'marks':[]})
    cfg.update(source=str(src),script=str(ref) if ref else None,title=paths[0].stem,output='内部验收',
               runtime=str(rt),cache=str(cache),key=key,
               source_bytes=src.stat().st_size,source_mtime=src.stat().st_mtime_ns)
    write(engine/'project.json',cfg)
    serial={'skill':'koubo-edit','version':cfg['version'],'key':key,
            'files':{f.relative_to(BASE).as_posix():digest(f) for f in BASE.rglob('*')
                     if f.is_file() and f.suffix in ('.py','.ps1','.json','.md','.yaml','.txt') and '.git' not in f.parts}}
    if (rt/'runtime.json').exists(): serial['runtime_sha256']=digest(rt/'runtime.json')
    write(engine/'工程版本.json',serial)
    print('工程',root,'\n缓存',cache,'\n入口',engine/'开始.ps1',flush=True)
    env=os.environ.copy()
    env.update(PYTHONPATH=str(rt/'extras'),PYTHONUTF8='1',PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',
               TMP=str(cache),TEMP=str(cache),PATH=str(rt/'bin')+os.pathsep+env['PATH'])
    return subprocess.call([sys.executable,'-u',str(engine/'run.py'),'analyze' if opt.analyze else 'inspect'],cwd=root,env=env)
if __name__=='__main__':sys.exit(main())
