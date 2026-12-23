"""对两个最终封装及对照视频做解码、音轨、切点、逐帧亮度/运动和口型时钟核验。"""
from gaze import *
from captions import cues,align,norm,stamps,write_srt,srt
import json,re,soundfile as sf
import hashlib
from scipy import signal
def storyboard_frames(times):
    # 组内换素材或出现标注的瞬间经常不在口播切点上，单独抽取首、中、尾。
    if cfg.get('mode')!='demo':return set()
    log=read(data/'演示时钟.json')
    points=set()
    def add(start,stop):
        if stop>start:points.update((start,(start+stop-1)//2,stop-1))
    for group in log['groups']:
        for part in group['parts']:
            start=group['start_frame']+part['first']
            add(start,start+part['frames'])
    for m in log['marks']:
        low,high=times[m['shot']-1]['output']
        a=low+math.ceil(m.get('start',0)*fps)
        b=min(high,low+math.ceil(m['end']*fps)) if 'end' in m else high
        lead=min(round(.1*fps),max(0,(b-a-1)//3))
        add(a+lead,b-lead)
    return points

def run_stats(file,ver):
    obj=getprobe(file);save(data/(ver+'探测.json'),obj)
    vs,au=obj['streams']
    pts=sp.check_output([probe,'-v','error','-select_streams','v:0','-show_entries','packet=pts','-of','csv=p=0',str(file)])
    clock=np.sort(np.fromstring(pts.decode().strip(),sep='\n'))*float(Fraction(vs['time_base']))
    q=clock-np.arange(len(clock))/fps
    n=len(clock);duration=n/fps
    assert len(clock)==sum(t['output'][1]-t['output'][0] for t in edit() if ver!='C' or t['number'] in samples)
    assert max(abs(q))<.02/fps and np.min(np.diff(clock))>.5/fps
    print(ver,'PTS error ms',np.max(abs(q))*1000,'frames',n,flush=True)
    if ver!='C':
        assert Fraction(vs['avg_frame_rate'])==Fraction(rate) and Fraction(vs['r_frame_rate'])==Fraction(rate)
        assert vs['color_space']=='bt709' and vs['pix_fmt']=='yuv420p10le'
        assert (vs['width'],vs['height'])==(W,H)
    assert au['codec_name']=='aac' and int(au['sample_rate'])==R
    assert abs(float(au['duration'])-duration)<.035
    wav=cache/f'{ver}.wav'
    p=sp.run([ff,'-v','info','-xerror','-nostdin','-y','-i',str(file),'-map','0:a','-af','loudnorm=I=-16:TP=-1.5:LRA=7:print_format=json','-f','null','-',
              '-map','0:a','-ar',str(R),'-c:a','pcm_f32le',str(wav),'-map','0:a','-ar','16000','-ac','1',str(cache/f'{ver}16.wav')],stderr=sp.PIPE,check=True)
    output=p.stderr.decode('utf8',errors='ignore')
    (data/(ver+'响度.log')).write_text(output,encoding='utf8')
    r=json.loads(re.findall(r'\{\s*"input_i"[^}]+\}',output)[-1])
    print('LUFS, TP, LRA',r['input_i'],r['input_tp'],r['input_lra'],flush=True)
    master=sf.SoundFile(str(cache/('trial.wav' if ver=='C' else 'master.wav')))
    sound=sf.SoundFile(str(wav))
    delays=[];corrs=[];curve=[];boundaries=[];a=0;peak=0
    for t in edit():
        if ver=='C' and t['number'] not in samples:continue
        n0,n1=[round(v*R/fps) for v in t['output']]
        num=n1-n0
        x=master.read(num,dtype='float32').mean(1);y=sound.read(num,dtype='float32').mean(1)
        assert len(x)==len(y)
        cc=signal.correlate(y,x,mode='full',method='fft')
        delay=int(cc.argmax())-len(x)+1
        delays.append(delay)
        val=float(cc.max()/np.sqrt(np.sum(x**2)*np.sum(y**2)))
        corrs.append(val)
        rms=float(10*np.log10(np.mean(y*y)+1.e-15))
        peak=max(peak,float(abs(y).max()))
        edge=max(float(abs(y[:96]).max()),float(abs(y[-96:]).max()))
        curve.append([t['number'],n0,n1,delay,round(val,7),round(rms,3),round(edge,7)])
        boundaries.append(edge)
        a+=num
    save(data/(ver+'同步.json'),curve)
    h=hashlib.sha256()
    with wav.open('rb') as fp:
        for buf in iter(lambda:fp.read(1048576),b''):h.update(buf)
    res=dict(frames=n,duration=duration,video_sec=vs['duration'],audio_sec=au['duration'],file_bytes=file.stat().st_size,
        video_rate=vs['avg_frame_rate'],bps=vs['bit_rate'],peak=r['input_tp'],loudness=r['input_i'],lra=r['input_lra'],
        worst_clock_ms=max(abs(q))*1000,max_audio_lag_samples=max(map(abs,delays)),min_correlation=min(corrs),edge_peak=max(boundaries),audio_sha=h.hexdigest())
    print('声音最大延迟采样',res['max_audio_lag_samples'],'最小相关',min(corrs),'切点峰值',max(boundaries),flush=True)
    return res
def reference():
    # 以每组代理采样的原帧的代理作为独立比对，按裁切几何计算口部位置
    marks=np.load(data/'proxy.npy')
    v=cv2.VideoCapture(str(cache/'proxy.mp4'))
    ids=set();rmap={}
    for t in edit():
        transform=composition.mapping(t)
        for u in range(max(0,t['source'][0]//step-6),min(len(marks),t['source'][1]//step+7)):
            rmap.setdefault(u,[]).append((t['number'],*transform))
    idx=0;outref={};coords={}
    while True:
        valid,b=v.read()
        if not valid:break
        if idx in rmap:
            gray=cv2.cvtColor(b,cv2.COLOR_BGR2GRAY)
            for shot,sx,sy,tx,ty in rmap[idx]:
                u,vv=marks[idx,15:17]
                if not np.isfinite(u+vv):continue
                px=round(float((W/PX*u*sx+tx)/W*432));py=round(float((H/PY*vv*sy+ty)/H*768))
                coords[shot,idx]=(px,py)
                outref[shot,idx]=cv2.getRectSubPix(gray,(104,56),(u,float(vv+2)))
        idx+=1
    v.release()
    ids=list(outref)
    if not ids:
        np.savez(cache/'mouth.npz',points=[],mouths=[],coords=[])
        return
    np.savez(cache/'mouth.npz',points=np.asarray(ids),mouths=np.stack(list(outref.values())),coords=np.asarray(list(coords.values())))
def video(file,ver):
    start=time.time();times=edit()
    maps=np.load(cache/'mouth.npz')
    ref={tuple(ix):(v,p) for ix,v,p in zip(maps['points'],maps['mouths'],maps['coords'])}
    dark=[];same=[];flash=[];log=[];shots=[];edges=[];before=None;before2=None;subs=[]
    # 用硬件解码完整主视频，在降采样前逐帧检查错误并随流记录帧数
    cmd=[ff,'-v','error','-nostdin','-xerror','-err_detect','explode','-hwaccel','cuda','-hwaccel_output_format','cuda',
         '-i',str(file),'-map','0:v:0','-an','-vf','scale_cuda=432:768:format=nv12:interp_algo=bilinear,hwdownload,format=nv12','-fps_mode','passthrough','-f','rawvideo','-']
    n=432*768*3//2
    sublist=read(data/'字幕时钟.json')
    cueframes={round((q['start']+q['end'])*.5*fps) for q in sublist}
    captures={};prev4=None
    demos=[]
    points=storyboard_frames(times) if ver=='B' else set()
    with (data/f'{ver}解码.log').open('wb') as logf:
        proc=sp.Popen(cmd,stdout=sp.PIPE,bufsize=n*3,stderr=logf)
        for t in times:
            l,h=t['output'];cw,ch,dx,dy=t['crop'];num=t['number'];mouths=[];x,y=offset(t)
            g=track(t)
            sx,sy,tx,ty=composition.mapping(t)
            pip=composition.is_pip(t)
            rx,ry=(30,10) if pip else (103,27)
            srcmap=stream(t);cutsnap=[];score=[];strengths=[]
            for j,u in enumerate(srcmap):
                raw=proc.stdout.read(n)
                if len(raw)!=n:raise ValueError((ver,l+j,len(raw)))
                z=np.frombuffer(raw,np.uint8).reshape(1152,432)
                gray=z[:768,:];eye_s=g[u-t['source'][0]]
                ex,ey=eye_s[11:13]
                if not np.isfinite(ex+ey) or eye_s[1]<.1:ex,ey=t['face'][0]-x,t['face'][1]-y
                cx=round(float((x+ex)*sx+tx)*432/W);cy=round(float((y+ey)*sy+ty)*768/H)
                cx=int(np.clip(cx,rx,432-rx));cy=int(np.clip(cy,ry,768-ry))
                eye=gray[cy-ry:cy+ry,cx-rx:cx+rx]
                # 每帧统计亮度、对比、脸部运动、眼区纹理、相邻帧差及剪辑位置
                mean,sd=cv2.meanStdDev(gray)
                mean=float(mean[0,0]);sd=float(sd[0,0])
                if before is None:before=gray
                diff=cv2.absdiff(gray,before)
                delta=cv2.mean(diff)[0];face=cv2.mean(diff[113:199,323:398] if pip else diff[180:493,82:350])[0]
                ed=cv2.mean(diff[cy-ry:cy+ry,cx-rx:cx+rx])[0]
                if mean<30 or sd<5:dark.append(l+j)
                if delta<.025 and j:same.append(l+j)
                if j and (delta>18 or abs(mean-log[-1][1])>6):flash.append(l+j)
                sharp=cv2.Laplacian(eye,cv2.CV_16S).var()
                log.append([l+j,mean,sd,delta,face,ed,eye.mean(),sharp,eye_s[7],eye_s[8]])
                if j==0 or j==h-l-1 or l+j in cueframes or j==len(srcmap)//2 or l+j in points:
                    rgb=cv2.cvtColor(z,cv2.COLOR_YUV2BGR_NV12)
                    if l+j in points:
                        view=cv2.resize(rgb,(270,480),interpolation=cv2.INTER_AREA)
                        cv2.putText(view,f'{num} / {l+j} / {(l+j)/fps:.2f}s',(5,23),cv2.FONT_HERSHEY_SIMPLEX,.53,(0,236,255),1,cv2.LINE_AA)
                        demos.append(view)
                    if j in (0,h-l-1):
                        cutsnap.append(cv2.resize(rgb[103:211,305:415] if pip else rgb[171:519,55:377],(152,164),interpolation=cv2.INTER_AREA))
                    if l+j in cueframes:
                        y0=int(np.clip(496-cfg['caption_lift']/4,0,624))
                        subs.append(cv2.resize(rgb[y0:y0+144],(364,120),interpolation=cv2.INTER_AREA))
                    if j==len(srcmap)//2:captures[num]=cv2.resize(rgb,(180,320),interpolation=cv2.INTER_AREA)
                if u%step==0 and (num,u//step) in ref:
                    mouth,(mx,my)=ref[num,u//step]
                    # 对同一口部区域做多档前后偏移匹配，不以封装时长代替内容核查
                    part=cv2.getRectSubPix(gray,(round(104*sx),round(56*sy)),(float(mx),float(my+2*sy)))
                    part=cv2.resize(part,(104,56),interpolation=cv2.INTER_AREA)
                    part=part[10:46,18:86]
                    losses=[]
                    for dv in range(-4,5):
                        matched=ref.get((num,u//step+dv))
                        if matched is None:losses.append(35.);continue
                        compare=matched[0][10:46,18:86]
                        q=part.astype('f')-compare
                        losses.append(q.std())
                    score.append(losses)
                before=gray
            d=np.mean(score,0) if score else np.zeros(9);best=(int(np.argmin(d))-4) if score else None
            shots.append([num,l,h,best,round(float(d[4]),2),round(float(min(d)),2),len(score)])
            if num>1:
                img=np.hstack([before2,cutsnap[0]])
                cv2.putText(img,f'{num-1:02}/{num:02}',(3,15),cv2.FONT_HERSHEY_SIMPLEX,.47,(0,242,252),1,cv2.LINE_AA)
                edges.append(img)
            before2=cutsnap[1]
            if num%12==0:print(ver,num,'decoded',h,'elapsed',round(time.time()-start,1),flush=True)
        assert not proc.stdout.read(1)
        if proc.wait():raise RuntimeError(f'{ver} 解码失败')
    mat=np.array(log,np.float32)
    np.save(data/f'{ver}动态.npy',mat)
    save(data/f'{ver}口型匹配.json',shots)
    def grid(images,cols,name):
        if not images:return
        while len(images)%cols:images.append(np.zeros_like(images[0]))
        image=np.vstack([np.hstack(images[i:i+cols]) for i in range(0,len(images),cols)])
        save_image(cache/(name+'.jpg'),image,[1,92])
    if ver=='B':
        sheets=[]
        for group,cols,arr,limit in [('joins',4,edges,28),('text',3,subs,39),('program',8,list(captures.values()),48),('demo_review',4,demos,12)]:
            for i in range(0,len(arr),limit):
                name=group+str(i//limit+1)
                grid(arr[i:i+limit],cols,name)
                sheets.append(name+'.jpg')
        save(data/'抽查图索引.json',sheets)
    problems=[s for s in shots if s[3]!=0]
    print('判定',ver,len(mat),'异常口型',problems,'暗场',dark,'重复',same,'闪变',flash,flush=True)
    return dict(black=dark,repeats=same,abrupt=flash,mouth_check=problems,
                luma_range=[float(mat[:,1].min()),float(mat[:,1].max())],mouth_comparisons=sum(s[6] for s in shots))
def inspect():
    if not (cache/'mouth.npz').exists():reference()
    results={}
    for v,filename in [('B','成片.mp4'),('A','精剪纯净版.mp4'),('C','视线修正对比.mp4')]:
        if v=='C' and not cfg['eye_enabled']:continue
        path=out/filename
        results[v]=run_stats(path,v)
        if v!='C':
            results[v].update(video(path,v))
        else:
            run([ff,'-hide_banner','-nostdin','-xerror','-v','error','-i',path,'-f','null','-'])
        save(data/'验收.json',results)
    assert results['A']['audio_sha']==results['B']['audio_sha']
    A=np.load(data/'A动态.npy');B=np.load(data/'B动态.npy')
    results['两版眼区帧间运动相关']=float(np.corrcoef(A[:,5],B[:,5])[0,1])
    results['两版脸部帧间运动相关']=float(np.corrcoef(A[:,4],B[:,4])[0,1])
    save(data/'验收.json',results)
if __name__=='__main__':
    if 'ref' in sys.argv: reference()
    else:inspect()
