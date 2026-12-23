"""保存每条候选和每个剪辑点的量化依据，输出原片、成片时间码以及字级对照。"""
from gaze import *
from captions import norm,srt,stamps,align
from scipy import ndimage
from difflib import SequenceMatcher
import csv
def marker(t):
    s=srt(t);return s[:-1].replace(',','.')
def stats():
    blocks=read(data/'原声.json')
    cuts=edit()
    cues=read(data/'字幕时钟.json')
    z=np.load(data/'proxy.npy');db=np.load(data/'原声_dB.npy');rough=np.load(data/'rough_dB.npy')
    v0=ndimage.maximum_filter1d(db,17)>cfg['threshold_db']
    v1=ndimage.maximum_filter1d(rough,17)>-33
    rows=[];info=[];index={j:t for t in cuts for j in t['ids']}
    for i,b in enumerate(blocks):
        a,c=b['t0'],b['t1']
        s=z[round((a+.21)*fps/step):round((c-.21)*fps/step)]
        s=s[np.isfinite(s[:,0])]
        volume=db[round(100*a):round(100*c)]
        text=norm(b['text'])
        scores=[SequenceMatcher(None,text,norm(x)).ratio() for x in script]
        best=int(np.argmax(scores))
        t=index.get(i)
        line=t['line'] if t is not None else (best+1 if scores[best]>.33 else 0)
        values=('','','','','','','','','','','')
        if len(s):
            vals=np.array([np.mean(s[:,3]),np.mean(s[:,4]),np.mean(s[:,5]),np.mean(s[:,6]+s[:,10])*.5,
                np.std(s[:,6]+s[:,10])*.5,np.mean(s[:,9]+s[:,13])*.5,np.mean(s[:,8]+s[:,12]<.36),
                np.mean(s[:,14]),np.mean(s[:,43]),np.std(s[:,0]),np.mean(s[:,44])])
            values=tuple(np.round(vals,4))
        info.append([i,marker(a),marker(c),b['text'],line or '',script[line-1] if line else '',round(scores[line-1],2) if line else '',
                     t['number'] if t else '',t['reason'] if t else '未入选',round(np.percentile(volume,95),2),*values])
    with (data/'候选镜头.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['识别序号','起','止','粗识别','台本段落或近似候选','台本','文字相似度','成片镜头','选用备注','近峰值dBFS','倾斜角','转头估计','俯仰相对值','横向虹膜偏移','横向虹膜波动','纵向虹膜偏移','闭眼比例','唇间距比例','肩部画面运动','横向变化px','清晰度指标'])
        w.writerows(info)
    clocks=[];allg=[];events=[];clips=[]
    for t in cuts:
        num=t['number']
        cc=[c for c in cues if c['shot']==num]
        line=''.join(c['cn'] for c in cc)
        a,b=t['source'];l,h=t['output'];n=h-l
        g=track(t)[stream(t)-a]
        clocks.extend(zip(range(l,h),stream(t)))
        allg.append(g)
        count=int(np.sum(g[:,8]>.08))
        # 逐帧标记未修正和低力度帧，闭眼回退不等于补录事件。
        for mask,reason in [(g[:,8]<=.08,'闭眼、眨眼边缘或网络未输出有效差值' if cfg['eye_enabled'] and blend(t)>0 else '按配置保留原眼神'),(g[:,4]>23,'视线偏差估计较大，保留部分自然眼动')]:
            ii=np.flatnonzero(mask)
            if len(ii):
                for group in np.split(ii,np.where(np.diff(ii)>1)[0]+1):
                    events.append([num,marker((l+group[0])/fps),marker((l+group[-1]+1)/fps),len(group),reason])
        clips.append([num,t['line'],marker(a/fps),marker(b/fps),marker(l/fps),marker(h/fps),line,round(t['speed'],3),round(W/t['crop'][0],3),round(len(norm(line))*fps*60/n),count,n,round(float(g[:,1].min()),3)])
    for file,head,items in [
      ('眼部保护区间',['镜头','成片开始','成片结束','帧数','处理'],events),
      ('源帧映射',['成片帧号','原片帧号'],clocks),
      ('逐镜核对',['镜头','台本','原片入','原片出','成片入','成片出','校订实录','倍速','画幅放大','每分钟字数','改动眼区帧','镜头帧数','最低关键点置信度'],clips)]:
        with (data/(file+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(head);w.writerows(items)
    g=np.vstack(allg)
    np.savez_compressed(data/'眼区逐帧.npz',track=g,frame_map=np.array(clocks))
    for i,line in enumerate(script,1):
        ss=[t for t in cuts if t['line']==i]
        r=[c for c in cues if any(t['number']==c['shot'] for t in ss)]
        rows.append(dict(number=i,script=line,source=[[t['source'][0]/fps,t['source'][1]/fps] for t in ss],
                         output=[r[0]['start'],r[-1]['end']] if r else [],chinese=''.join(c['cn'] for c in r),english=' '.join(c['en'] for c in r)))
    save(data/'台本匹配.json',rows)
    def pauses(voice):
        x=np.flatnonzero(voice)
        return [round((b-a-1)/100,3) for a,b in zip(x,x[1:]) if b-a>=10]
    nwords=len(norm(''.join(c['cn'] for c in cues)))
    duration=len(g)/fps
    original_duration=float(meta['format']['duration'])
    rawsum=sum((b-a)/fps for a,b in [t['source'] for t in cuts])
    rawvoice=sum(v0[round(a*100/fps):round(b*100/fps)].sum()/100 for a,b in [t['source'] for t in cuts])
    ctrls={'原片秒':original_duration,'选用原片秒':rawsum,'成片秒':duration,'剪去秒':original_duration-rawsum,'变速节约秒':rawsum-duration,
           '片段数':len(cuts),'段数':len([r for r in rows if r['output']]),'字幕数':len(cues),'字数':nwords,
           '原片可用字每分':nwords*60/original_duration,'原选字每分':nwords*60/rawsum,'成片字每分':nwords*60/duration,
           '原选发声字每分':nwords*60/max(rawvoice,.01),'成片发声字每分':nwords*60/max(.01,v1.sum()/100),
           '全原片非发声估计':float(1-v0.mean()),'成片非发声估计':float(1-v1.mean()),
           '原片停顿秒':pauses(v0),'成片停顿秒':pauses(v1),
           '眼部改动帧':int((g[:,8]>.08).sum()),'全部帧':len(g),'眼部置信最低':float(g[:,1].min()),
           '保留低力度帧':int((g[:,8]<=.08).sum()),'大角度帧':int((g[:,4]>23).sum())}
    save(data/'统计.json',ctrls)
    print({k:v for k,v in ctrls.items() if not isinstance(v,list)})
    if ctrls['成片停顿秒']:print('停顿',np.percentile(ctrls['成片停顿秒'],[0,50,90,100]))
if __name__=='__main__':stats()
