from base import *
import re
def build():
    check_render()
    nsrc=sum(1 for _ in (data/'帧时钟.csv').open() if _.strip())
    spans=read(data/'原声.json')
    z=np.load(data/'proxy.npy');db=np.load(data/'原声_dB.npy')
    takes=[];index=0
    table=(here/'选条.tsv').read_text(encoding='utf-8-sig')
    for line in table.splitlines():
        if not line.strip() or line.startswith('#'):continue
        ids,para,t0,t1,speed,zoom,why=line.split(maxsplit=6)
        ids=[int(x) for x in ids.split(',')]
        if any(not 0<=i<len(spans) for i in ids) or not 1<=int(para)<=len(script):raise ValueError('无效的识别或台本编号 '+line)
        if not (1<=float(speed)<=2 and 1<=float(zoom)<=2):raise ValueError('倍速或构图超出当前渲染支持范围 '+line)
        a,b=[round(float(t)*fps) for t in [t0,t1]]
        if not 0<=a<b<=nsrc:raise ValueError('入出点超出原片 '+line)
        n=round((b-a)/float(speed))
        assert 0<=a<b and n>0
        w=[word for j in ids for word in spans[j]['words'] if a/fps <= word[1] < b/fps]
        s=z[round(a/step):round(b/step)]
        if not len(s) or not np.isfinite(s[:,0]).any():
            if cfg['eye_enabled']:raise ValueError('选中的时间段未稳定检测到单人脸，检查原片及选条 '+line)
            x,y,d=W*.5,H*.48,W*.2
        else:x,y,d=np.nanmedian(s[:,:3],0)*[W/PX,H/PY,W/PX]
        # 构图以中心为基准，适度抵消不同录次的头部位移
        factor=float(zoom)
        cw=round(W/factor/4)*4;ch=round(H/factor/4)*4
        left=int(np.clip(round(((W-cw)*.5+.68*(x-W*.5))/2)*2,0,W-cw))
        top=int(np.clip(round(((H-ch)*.9+.50*(y-H*.478))/2)*2,0,H-ch))
        left,top=cfg.get('crop_offsets',{}).get(str(len(takes)+1),(left,top))
        assert 0<=left<=W-cw and 0<=top<=H-ch and not (left%2 or top%2)
        v=db[round(a/fps*100):round(b/fps*100)]
        takes.append(dict(number=len(takes)+1,ids=ids,line=int(para),reason=why,
            source=[a,b],output=[index,index+n],speed=round((b-a)/n,7),crop=[cw,ch,left,top],
            face=[round(float(x)),round(float(y)),round(float(d))],text=''.join(t[0] for t in w).replace('@@',''),
            voice95=round(float(np.percentile(v,95)),2),mid_s=round((a+b)*.5/fps,3)))
        if cfg.get('sources'):
            item=next((p for p in cfg['sources'] if p['start_frame']<=a<b<=p['start_frame']+p['frames']),None)
            if item is None:raise ValueError('所选镜头跨越录制文件边界，请在交界处分成两条 '+line)
            local=[a-item['start_frame'],b-item['start_frame']]
            takes[-1]['original']={'path':item['path'],'frames':local,'seconds':[v/fps for v in local]}
        index+=n
    if not takes:raise ValueError('选条为空')
    save(data/'时间轴.json',dict(file=src.name,rate=rate,frames=index,cuts=takes))
    print(len(takes),index,index/fps,sum(x['source'][1]-x['source'][0] for x in takes)/fps)
    return takes
def stream(t):
    a,b=t['source'];n=t['output'][1]-t['output'][0]
    return np.floor((np.arange(n)+.5)*(b-a)/n).astype('i')+a
def edit():
    return read(data/'时间轴.json')['cuts']
if __name__=='__main__':build()
