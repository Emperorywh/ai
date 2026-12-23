"""将本轮实测结果整理成剪辑记录的依据，主观审片和漏句判断由编辑另写。"""
from base import *
import hashlib
def report():
    stats=read(data/'统计.json');results=read(data/'验收.json')
    sub=read(data/'字幕复核.json');diff=read(data/'比对_成片复听.json')
    matches=read(data/'台本匹配.json');shots=read(data/'时间轴.json')['cuts']
    issues=[]
    lines=[f"# {cfg['title']}｜技术核对", '',f"口播精剪 {cfg['version']}，工程号 {cfg['key']}。"]
    lines.extend(['',f"原片 {stats['原片秒']:.3f} 秒，入选 {stats['选用原片秒']:.3f} 秒，原片未采用约 {stats['剪去秒']:.3f} 秒，变速节省 {stats['变速节约秒']:.3f} 秒。",
        f"成片 {stats['成片秒']:.3f} 秒，{len(shots)} 个镜头，{len(sub)} 条双语字幕。{W} × {H}，{rate} 帧每秒。",
        f"入选原段与成片每分钟约 {stats['原选字每分']:.0f}、{stats['成片字每分']:.0f} 字。按能量估计，成片非发声占比 {stats['成片非发声估计']:.1%}。",
        '', '| 文件 | 解码帧数 | 音频秒 | 画面秒 | LUFS | dBTP | 音频偏移采样 | 口部样本 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|'])
    files=['字幕.srt','英文字幕.srt','中英双语字幕.srt']
    for v,f in [('B','成片.mp4'),('A','精剪纯净版.mp4'),('C','视线修正对比.mp4')]:
        if v=='C' and not cfg['eye_enabled']:continue
        files.append(f);r=results[v]
        lines.append(f"| {f} | {r['frames']} | {r['audio_sec']} | {r['video_sec']} | {r['loudness']} | {r['peak']} | {r['max_audio_lag_samples']} | {r.get('mouth_comparisons','—')} |")
        for key,desc in [('black','黑帧候选'),('repeats','重复帧候选'),('abrupt','突变候选'),('mouth_check','口型偏移或无法测量的镜头')]:
            if r.get(key):issues.append(f"{v} {desc}共 {len(r[key])} 项，前五项 {r[key][:5]}。")
        if r['max_audio_lag_samples']>48 or r['min_correlation']<.98:issues.append(f'{v} 复听各镜头同步记录和原始声音。')
        if float(r['peak'])>-.9 or (v!='C' and abs(float(r['loudness'])-cfg['lufs'])>1):
            issues.append(f'{v} 复查峰值或综合响度。')
    lines.extend(['','音频偏移按各段解码声音与母带互相关测量。口型对照来自原片代理，仍需回看说话和切点。'])
    if cfg.get('mode')=='demo':
        board=read(data/'演示时钟.json')
        count=sum(g['shots'][1]-g['shots'][0]+1 for g in board['groups'])
        lines.append(f"全屏 {len(shots)-count} 镜，圆窗 {count} 镜，共 {len(board['groups'])} 组演示，{len(board['marks'])} 条标注。分组核对 demo_review 图和演示时钟.json。")
    if cfg.get('voice_repairs') or cfg.get('demo_audio'):
        for item in read(data/'原声处理.json'):
            request=item['request']
            effect='换词 '+request['word'] if item['kind']=='voice_repairs' else '混入演示原声'
            a,b=item['output_sec']
            lines.append(f"镜头 {request['shot']}，成片 {a:.3f} 至 {b:.3f} 秒，{effect}。复听前后和实际接缝。")
    if cfg['eye_enabled']:
        eye=read(data/'高清眼区计数.json')
        lines.append(f"试片镜头 {read(data/'试片镜头.json')}。超过眼区变化阈值 {stats['眼部改动帧']} 帧，共 {stats['全部帧']} 帧。原分辨率复核有 {eye['missing']} 帧跟踪不足，已选出 {eye['pairs']} 组相邻帧。变化量并不代表视线准确率。")
        if eye['missing'] or not stats['眼部改动帧']:issues.append('检查眼部跟踪不足及未改动原因，结合保护区间判读。')
    else:lines.append('本工程保留原眼神，未进行 AI 视线修正。')
    if cfg['script']:
        missing=[m['number'] for m in matches if not m['output']]
        if missing:issues.append(f'未单独映射的台本段号 {missing}，查跨段合并、漏录和其他录次。')
    else:lines.append('没有独立台本，以实际口播核对，无法判定台本缺失。')
    if diff:issues.append(f'导出音轨和校订字幕有 {len(diff)} 处识别差异，参阅 比对_成片复听.json 并听辨。')
    worst=max(max(abs(a),abs(b)) for i,a,b in sub)
    lines.append(f'导出音轨起止估计与字幕时间轴最大差 {worst:.3f} 秒。')
    if worst>.08:issues.append('有字幕时钟相差超过 80 毫秒，查 字幕复核.json。')
    lines.extend(['','## 需要编辑核查的项目','']+['- '+s for s in (issues or ['程序未发现需要单列的异常，仍需画面和声音审片。'])])
    lines.extend(['','## 选条记录',''])
    for s in shots:
        a,b=s['source'];l,h=s['output']
        original=s.get('original',{'path':str(src),'seconds':[a/fps,b/fps]})
        u,v=original['seconds']
        lines.append(f"- 镜头 {s['number']}，原片 {Path(original['path']).name} 内 {u:.2f} 至 {v:.2f} 秒，成片 {l/fps:.2f} 至 {h/fps:.2f} 秒，{s['speed']:.3f} 倍。{s['reason']}。")
    (data/'技术核对.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    hashes={}
    for name in files:
        with (out/name).open('rb') as f:hashes[name]=hashlib.file_digest(f,'sha256').hexdigest()
    save(data/'定版核对.json',dict(version=cfg['version'],issues=issues,sha256=hashes))
    print('需复核项目',issues,'\n详见',data/'技术核对.md')
if __name__=='__main__':report()
