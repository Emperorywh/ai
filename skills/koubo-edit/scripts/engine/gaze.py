"""原片局部解码，帧序号严格对应。每条保留眼区无损 YUV 缓存、角度和可信度记录。"""
from eyefx import *
import composition
import hashlib
from PIL import Image,ImageFont,ImageDraw
geo=1280
pw,ph=896,384
ox,oy=(geo-pw)//2,336
tmp=cache/'eye';tmp.mkdir(exist_ok=True)
def choose_samples():
    if not cfg['eye_enabled']:return []
    cuts=edit()
    by_id={t['number']:(t['output'][1]-t['output'][0])/fps for t in cuts}
    ids=cfg.get('sample') or []
    if not ids:
        # 先抽取常态、眨眼、视线移动、转头和末段，再按时间分散补足。
        z=np.load(data/'proxy.npy');scores=[]
        for t in cuts:
            a,b=t['source'];s=z[a//step:(b+step-1)//step]
            s=s[np.isfinite(s[:,0])]
            if len(s):scores.append([t['number'],-np.min(s[:,8]+s[:,12]),np.std(s[:,6]+s[:,10]),np.ptp(s[:,4]),np.ptp(s[:,5])])
        if not scores:raise ValueError('无可跟踪的试片，需检查代理和选条')
        order=[1]+[int(scores[np.argmax(np.array(scores)[:,k])][0]) for k in range(1,5)]+[len(cuts)]
        for scale in (3,7,len(cuts)):
            order.extend(int(q) for q in np.linspace(1,len(cuts),scale).round())
        for idx in dict.fromkeys(order):
            span=sum(by_id[i] for i in ids)
            if span>=21:break
            if span+by_id[idx]<=30:ids.append(idx)
        if sum(by_id[i] for i in ids)<15 and sum(by_id.values())>=15:
            single=next((k for k,v in by_id.items() if 15<=v<=30),None)
            if single:ids=[single]
    if len(set(ids))!=len(ids) or not ids or set(ids)-set(by_id):
        raise ValueError('请按本片镜头号设置 sample，长镜头可先按语义拆分')
    span=sum(by_id[i] for i in ids)
    if not min(15,sum(by_id.values()))-.03<=span<=30.05:
        raise ValueError(f'试片合计 {span:.2f} 秒。请调整 sample 或拆分长镜头至 15 至 30 秒，短片可全选')
    return sorted(ids)
samples=choose_samples()
def blend(t):
    default=cfg.get('pip_eye_blend',.18) if composition.is_pip(t) else cfg['eye_blend']
    return float(cfg.get('eye_overrides',{}).get(str(t['number']),default))
def track(t):
    if cfg['eye_enabled']:return np.load(tmp/(key(t)+'.npy'))
    # 手动关闭时只给出原始位置用于切点抽检，统计不计为 AI 修正。
    v=np.zeros((t['source'][1]-t['source'][0],37),np.float32)
    v[:,11:13]=np.array(t['face'][:2])-np.array(offset(t))
    return v
def offset(t):
    x,y,_=t['face']
    return (int(np.clip(x//2*2-geo//2,0,W-geo)) if W>=geo else -((geo-W)//4*2)),int(np.clip(y//2*2-528,0,H-geo))
def key(t):
    h=hashlib.sha1()
    for p in ('eyefx.py','maxine.py','gaze.py'):
        h.update((here/p).read_bytes())
    h.update(str([src.stat().st_mtime_ns,t['source'],t['face'],blend(t),cfg['key']]).encode())
    return '%02d_'%t['number']+h.hexdigest()[:10]
def patch(t):return tmp/(key(t)+'.yuv')
def sourcecmd(t):
    # seek 位置距目标前 1/4 帧，从首个大于等于 seek 时间的画面读起。
    return [ff,'-nostdin','-v','error','-ss',f"{max(0,(t['source'][0]-.25)/fps):.8f}",'-hwaccel','cuda','-i',str(src)]
def stamp():
    layer=Image.new('RGB',(1280,1264),(15,23,32))
    g=ImageDraw.Draw(layer)
    for yy,title,en in [(0,'原始画面','ORIGINAL'),(632,'视线优化','EYE CONTACT')]:
        g.rounded_rectangle((40,27+yy,46,57+yy),3,(117,229,202) if yy else (222,229,230))
        g.text((66,17+yy),title,font=ImageFont.truetype(str(cache/'fonts'/'NotoBold.otf'),32),fill='white')
        g.text((227,28+yy),en,font=ImageFont.truetype(str(cache/'fonts'/'Caption.ttf'),21),fill=(177,201,208))
    return cv2.cvtColor(np.asarray(layer),cv2.COLOR_RGB2BGR)
def patchplanes(planes):
    return [a[oy//k:(oy+ph)//k,ox//k:(ox+pw)//k].copy() for k,a in zip((1,2,2),planes)]
def correct(t,g,r,proof=None):
    start=time.time();tag=key(t);file=patch(t);stat=tmp/(tag+'.npy')
    n=t['source'][1]-t['source'][0]
    if not proof and file.exists() and file.stat().st_size==n*pw*ph*3 and stat.exists():return
    rows=[];left,top=offset(t)
    crop=f'crop={min(W,geo)}:{geo}:{max(left,0)}:{top}'
    if W<geo:crop+=f',pad={geo}:{geo}:{-left}:0'
    cmd=sourcecmd(t)+['-an','-map','0:v:0','-frames:v',str(n),'-vf',crop+',format=yuv420p10le','-fps_mode','passthrough','-pix_fmt','yuv420p10le','-f','rawvideo','-']
    source=sp.Popen(cmd,stdout=sp.PIPE,bufsize=geo*geo*3)
    if proof:
        plate=stamp()
        keep=set(stream(t)-t['source'][0])
        cv2.putText(plate,f"SOURCE    {t['source'][0]/fps:06.2f} s",(975,52),cv2.FONT_HERSHEY_DUPLEX,.75,(193,203,207),1,cv2.LINE_AA)
    level=None
    with file.with_suffix('.part').open('wb',buffering=2**22) as buf:
        for j in range(n):
            raw=source.stdout.read(3*geo*geo)
            if len(raw)<3*geo*geo:raise ValueError(f'{tag} 读到第 {j} 帧中断')
            yuv=np.frombuffer(raw,np.uint16)
            planes=[yuv[:geo**2].reshape(geo,geo),*yuv[geo**2:].reshape(2,geo//2,geo//2)]
            chunks=patchplanes(planes)
            small=cv2.convertScaleAbs(yuv.reshape(geo*3//2,geo),alpha=.25)
            bgr=cv2.cvtColor(small,cv2.COLOR_YUV2BGR_I420)
            # 从 601 解码近似值还原 709 色度，用于推理。底片始终保留原生位深和色彩。
            bgr=cv2.transform(bgr,np.array([[1.0418,-.0277,-.0141],[-.0664,1.172,-.1056],[-.0141,-.0723,1.0864]],'f'))
            if j==0:
                for _ in range(6):g.process(bgr)
            est,conf=g.process(bgr)
            pts=g.arr['Landmarks'].reshape(-1,2)[36:48].reshape(2,6,2)
            angles=g.arr['OutputGazeVector'].copy()
            widths=np.linalg.norm(pts[:,3]-pts[:,0],axis=1)
            opens=np.linalg.norm(pts[:,1:3].mean(1)-pts[:,4:].mean(1),axis=1)/np.maximum(1,widths)
            angle=float(np.linalg.norm(angles)*180/np.pi)
            # 已经正视或极大偏转时不处理；眨眼时双眼共同回到原帧。
            goal=float(blend(t)*smooth((angle-2.8)/8.0)*(1-smooth((angle-23.)/10)))
            level=goal if level is None else .85*level+.15*goal
            blink=float(smooth((opens.min()-.13)/.13))
            strength=level*blink*float(smooth((conf-.28)/.24))
            if widths.min()<46 or widths.max()>200 or np.abs(pts.mean((0,1))-[640,528]).max()>170:strength=0.
            centers=np.rint(pts[:,[0,3]].mean(1))-[ox,oy]
            if not np.isfinite(centers).all() or not np.isfinite(strength) or (np.abs(centers-[pw/2,ph/2])>[pw/2-130,ph/2-92]).any():strength=0.
            change=0.;bright=0.;gap=0.;maxd=0.
            if strength>.025:
                for x,y,df in r.one(bgr,est,pts,strength):
                    change+=np.abs(df).mean()*.5;maxd=max(maxd,float(np.abs(df).max()))
                    bright+=df.mean()*.5
                    # 奇数边界向外补齐，防止半采样色度发生相位偏移。
                    xx=x-ox;yy=y-oy
                    if xx<0 or yy<0 or xx+256>=pw or yy+180>=ph:
                        raise ValueError((xx,yy,tag,j))
                    if xx%2 or yy%2:
                        df=cv2.copyMakeBorder(df,yy%2,yy%2,xx%2,xx%2,cv2.BORDER_CONSTANT);xx-=xx%2;yy-=yy%2
                    ycc=cv2.transform(df,np.array([[.2480,2.45698,.73035],[1.75686,-1.35417,-.40269],[-.16109,-1.59577,1.75686]],'f'))
                    for k,a,base in zip((1,2,2),cv2.split(ycc),chunks):
                        if k==2:a=cv2.resize(a,None,fx=.5,fy=.5,interpolation=cv2.INTER_AREA)
                        v=base[yy//k:yy//k+len(a),xx//k:xx//k+a.shape[1]]
                        v[:]=np.clip(v.astype('i')+np.rint(a).astype('i'),64,940 if k==1 else 960)
            for plane in chunks:buf.write(plane)
            if proof and j in keep:
                plate[80:632]=bgr[252:804]
                plate[712:1264]=plate[80:632]
                # 实际取修正后的十位缓存作对照
                y21=np.concatenate([q.ravel() for q in chunks]).reshape(ph*3//2,pw)
                q=cv2.cvtColor(cv2.convertScaleAbs(y21,alpha=.25),cv2.COLOR_YUV2BGR_I420)
                q=cv2.transform(q,np.array([[1.0418,-.0277,-.0141],[-.0664,1.172,-.1056],[-.0141,-.0723,1.0864]],'f'))
                plate[712+oy-252:712+oy-252+ph,ox:ox+pw]=q
                proof.stdin.write(plate)
            rows.append([j,conf,*angles,angle,*opens,strength,change,bright,maxd,*pts.mean((0,1)),*pts.ravel()])
    source.stdout.close()
    if source.wait():raise RuntimeError('原片解码异常')
    np.save(stat,np.array(rows,dtype='f'))
    file.with_suffix('.part').replace(file)
    print(tag,n,'耗时',round(time.time()-start,1),'有效',sum(x[8]>.08 for x in rows),'平均角度',np.round(np.mean(rows,axis=0)[[4,5,6,7,8,9]],2),flush=True)
def process(test):
    check_render()
    if any(not 0<=blend(t)<=1 for t in edit()):raise ValueError('眼区强度范围为 0 至 1')
    proof=None
    if test:
        save(data/'试片镜头.json',samples)
        print('试片镜头',samples,flush=True)
        proof=sp.Popen([ff,'-v','error','-y','-f','rawvideo','-s','1280x1264','-pix_fmt','bgr24','-r',rate,'-i','-','-vf','scale=out_color_matrix=bt709,format=yuv420p','-c:v','h264_nvenc','-preset','p5','-cq','14','-b:v','0','-colorspace','bt709',str(cache/'compare.mp4')],stdin=sp.PIPE)
    g=Maxine(geo,geo);r=Refine()
    for t in edit():
        if not test or t['number'] in samples:correct(t,g,r,proof)
    g.close()
    if test:
        proof.stdin.close()
        if proof.wait():raise RuntimeError('试片生成失败')
if __name__=='__main__':process('test' in sys.argv)
