"""统一入口。每个子阶段独立执行并保留可回查的日志。"""
from base import *
import datetime,hashlib,contextlib,msvcrt,shutil

def invoke(file,*args):
    print('\n>>>',file,*args,flush=True)
    log=data/('运行_'+file+'.log')
    with log.open('a',encoding='utf8') as f:
        print(datetime.datetime.now().isoformat(),*args,file=f,flush=True)
        with sp.Popen([sys.executable,'-u',here/(file+'.py'),*args],cwd=root,stdout=sp.PIPE,
                      stderr=sp.STDOUT,text=True,encoding='utf8',errors='replace') as p:
            for line in p.stdout:
                print(line,end='',flush=True);f.write(line);f.flush()
        if p.returncode:raise RuntimeError(f'{file} 中断，详情见 {log}')

def signature():
    fields={k:cfg[k] for k in ('source','source_bytes','source_mtime','eye_enabled','eye_blend','eye_overrides','sample')}
    h=hashlib.sha256(json.dumps(fields,sort_keys=True).encode())
    from composition import board
    h.update(str([cfg.get('mode'),cfg.get('pip_eye_blend'),sorted(board()[0])]).encode())
    for path in [data/'时间轴.json',here/'gaze.py',here/'eyefx.py',here/'maxine.py',here/'timeline.py']:
        h.update(path.read_bytes())
    return h.hexdigest()
def trial_ready():
    f=data/'试片参数.json'
    if cfg['eye_enabled'] and (not f.is_file() or read(f)['sha256']!=signature() or not (cache/'compare.mp4').exists()):
        raise ValueError('时间轴、试片或眼区参数已改变，请先重新运行 test 并复查')

def propose():
    from difflib import SequenceMatcher
    from captions import norm
    from pypinyin import lazy_pinyin
    units=read(data/'原声.json')
    if not units:raise ValueError('没有识别到口播，请检查音轨、音量和第二次转写 asr.json，按需调整门限')
    if not cfg.get('script'):
        script[:]=[s['text'] or '待听辨' for s in units]
        (data/'实录底稿.txt').write_text('\n'.join(script),encoding='utf-8')
        print('无外部台本，实录底稿仅供编号，无法据此判断漏录')
    refs=[lazy_pinyin(norm(s)) for s in script]
    draft=['# 识别段号 台本序号 源入秒 源出秒 速度 构图倍率 选条理由']
    texts=[]
    for i,seg in enumerate(units):
        text=seg['text'];sound=lazy_pinyin(norm(text))
        if not sound:continue
        def score(s):
            sm=SequenceMatcher(None,sound,s,autojunk=False)
            return .7*sm.ratio()+.3*sum(b.size for b in sm.get_matching_blocks())/len(sound)
        if cfg.get('script'):
            values=[score(s) for s in refs];k=int(np.argmax(values));val=values[k]
        else:k=i;val=1.
        a=max(0,seg['t0']+.14);b=min(float(vs.get('duration',meta['format']['duration'])),seg['t1']-.14)
        if cfg.get('sources'):
            mid=(seg['t0']+seg['t1'])/2
            p=next(s for s in cfg['sources'] if s['start_sec']<=mid<s['end_sec'])
            if seg['words']:
                a=min(a,seg['words'][0][1]-.08)
                b=max(b,seg['words'][-1][2]+.08)
            a=max(p['start_sec'],a)
            b=min(p['end_sec'],b)
        if b<=a:continue
        draft.append(f"{i} {k+1} {a:.3f} {b:.3f} 1.00 1.02 待比较_{val:.2f}_{text}")
        texts.append(f"{len(texts)+1}|{text}|待译|")
    for file,lines in [('候选选条.tsv',draft),('候选双语稿.txt',texts)]:
        (data/file).write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('已生成候选表。初稿含重录和低匹配项，请逐句对照原声、校订与翻译。')

def step_run(s):
    if s=='inspect':
        print(src,'台本',len(script),'段，素材',meta['format']['duration'],'秒',W,H,rate)
        print('工程版本',cfg['version'],'色彩',vs.get('color_space'),vs.get('color_transfer'),'像素格式',vs.get('pix_fmt'),'代理采样步长',step)
        for path in (cache,out):print(path,'可用 GiB',round(shutil.disk_usage(path).free/2**30,2))
        try:check_render()
        except ValueError as err:print('需适配',err)
        for f in [Path(ff),Path(probe),rt/cfg['asr_model']/'model_quant.onnx',cache/'fonts'/'NotoBold.otf',cache/'fonts'/'Caption.ttf']:
            if not f.is_file():raise FileNotFoundError(f)
        if cfg['eye_enabled'] and not (rt/'maxine'/'nvARPose.dll').is_file():print('缺少眼区推理组件，先处理独立步骤')
        if shutil.which('nvidia-smi'):run(['nvidia-smi','--query-gpu=name,memory.free,driver_version','--format=csv'])
        else:print('需要适配非 NVIDIA 模式')
    elif s=='prepare':prepare()
    elif s=='asr':invoke('speech');invoke('speech','asr','-74')
    elif s=='proxy':invoke('vision');invoke('vision','sheet')
    elif s=='propose':propose()
    elif s=='edl':invoke('timeline')
    elif s=='board':
        if cfg.get('mode')=='demo':invoke('composition')
        else:print('纯口播使用全屏人物，跳过演示合成')
    elif s=='test':
        if cfg['eye_enabled']:
            invoke('gaze','test');invoke('trial_qc')
            save(data/'试片参数.json',{'sha256':signature()})
        else:print('此工程关闭视线修正，跳过对比片')
    elif s=='eyes':
        trial_ready()
        if cfg['eye_enabled']:invoke('gaze')
    elif s=='sound':
        trial_ready();invoke('sound');invoke('speech','rough','-37')
    elif s=='subs':invoke('captions')
    elif s=='audit':invoke('audit')
    elif s=='render':
        check_render();trial_ready()
        # 改用新交付目录时从本工程有效的时钟和试听母带还原独立附件。
        if not all((out/name).is_file() for name in ('字幕.srt','英文字幕.srt','中英双语字幕.srt')):
            from captions import write_srt
            write_srt(read(data/'字幕时钟.json'))
        proof=out/'视线修正对比.mp4'
        if cfg['eye_enabled'] and not proof.exists():
            run([ff,'-nostdin','-v','error','-n','-i',cache/'compare.mp4','-i',cache/'trial.wav',
                 '-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','320k','-movflags','+faststart',proof])
        if not cfg['eye_enabled'] and proof.exists():
            raise ValueError('该目录有旧视线对比片，当前关闭了视线修正，请用独立交付子目录')
        invoke('render')
    elif s=='qc':
        invoke('qc','ref');invoke('qc');invoke('final_asr')
        if cfg['eye_enabled']:invoke('detail_qc')
        invoke('summary')
    else:raise SystemExit('未知步骤 '+s)
jobs={'analyze':'inspect prepare asr proxy propose','preview':'edl board test','finish':'eyes sound subs audit render qc',
      'recaption':'subs audit render qc','resume':'inspect eyes sound subs audit render qc'}
if __name__=='__main__':
    with (cache/'active.lock').open('a+b') as f:
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise SystemExit('该工程已有任务在运行')
        for s in (sys.argv[1:] or ['inspect']):
            for name in jobs.get(s,s).split():
                with (data/'执行记录.txt').open('a',encoding='utf-8') as log:
                    def note(event):print(datetime.datetime.now().isoformat(),name,event,file=log,flush=True)
                    note('开始')
                    try:step_run(name)
                    except BaseException:note('中断');raise
                    note('完成')
