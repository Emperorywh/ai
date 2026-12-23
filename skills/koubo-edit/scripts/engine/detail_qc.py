"""再看正式片。按最终取景位置映射 68 点中的眼部坐标，在最终画面原生分辨率量测双眼。"""
from gaze import *
def inspect_eyes():
    path=out/'成片.mp4'
    # NVDEC 对原生分辨率作矩形裁切，保留完整水平和垂直空间采样
    # 眼部位置按本片每一镜的实际取景测量，保留原生像素。
    def coords(t,s):
        cw,ch,dx,dy=t['crop'];x,y=offset(t)
        pts=s[13:].reshape(2,6,2).mean(1)
        if s[1]<.15 or not np.all(np.isfinite(pts)):return None
        sx,sy,tx,ty=composition.mapping(t)
        return (pts+[x,y])*[sx,sy]+[tx,ty]
    pos=[p for t in edit() for s in track(t)[::4] if (p:=coords(t,s)) is not None]
    if not pos:raise ValueError('未找到可测量的眼部，检查追踪或关闭眼部处理')
    pts=np.vstack(pos);lo=np.floor((pts.min(0)-[166,112])/2)*2;hi=np.ceil((pts.max(0)+[166,112])/2)*2
    left,top=np.maximum(lo,0).astype(int);w,h=np.minimum(hi,[W,H]).astype(int)-[left,top]
    missing=0
    args=[ff,'-v','error','-nostdin','-xerror','-hwaccel','cuda',
          '-i',str(path),'-an','-map','0:v:0','-vf',f'crop={w}:{h}:{left}:{top},format=gray','-fps_mode','passthrough','-f','rawvideo','-']
    n=int(w*h);log=[];worst=[];before=None
    with (data/'高清眼区解码.log').open('wb') as f:
        proc=sp.Popen(args,stdout=sp.PIPE,bufsize=n*4,stderr=f)
        for t in edit():
            cw,ch,dx,dy=t['crop'];x,y=offset(t)
            g=track(t)[stream(t)-t['source'][0]]
            peak=-1;image=None
            for j,s in enumerate(g):
                frame=t['output'][0]+j
                raw=proc.stdout.read(n)
                if len(raw)!=n:raise RuntimeError((frame,len(raw)))
                im=np.frombuffer(raw,np.uint8).reshape(h,w)
                pts=coords(t,s)
                roi=(max(12,round(48*composition.unit)),max(8,round(26*composition.unit))) if composition.is_pip(t) else (182,90)
                margin=np.array(roi)/2
                if pts is None or np.any(pts<[left,top]+margin) or np.any(pts>[left+w,top+h]-margin):
                    log.append([frame]+[np.nan]*7);missing+=1;before=None;continue
                pts=pts-[left,top]
                eyes=np.hstack([cv2.resize(cv2.getRectSubPix(im,roi,tuple(map(float,p))),(182,90)) for p in pts])
                if j==0 or before is None:before=eyes
                diff=cv2.absdiff(eyes,before)
                pair=[diff[:,:182].mean(),diff[:,182:].mean()]
                q=cv2.Laplacian(eyes,cv2.CV_16S).var()
                log.append([frame,*pair,eyes.mean(),eyes.std(),q,s[7],s[8]])
                # 选取睁眼且相邻帧变化最大的连续帧作为逐条人工回看入口
                if j and min(s[7],g[j-1,7])>.54 and max(pair)>peak:
                    peak=max(pair)
                    image=np.vstack([before.copy(),eyes.copy()])
                    cv2.putText(image,str(frame),(3,15),cv2.FONT_HERSHEY_SIMPLEX,.48,255,1,cv2.LINE_AA)
                before=eyes
            if image is not None:worst.append((peak,image))
    assert not proc.stdout.read(1) and proc.wait()==0
    M=np.asarray(log);np.save(data/'原分辨率眼部动态.npy',M)
    worst.sort(key=lambda v:-v[0])
    thumbs=[q[1] for q in worst[:16]]
    save(data/'高清眼区计数.json',dict(frames=len(M),missing=missing,pairs=len(thumbs)))
    if thumbs:
        while len(thumbs)%4:thumbs.append(np.zeros_like(thumbs[0]))
        save_image(cache/'inspect_eyes.png',np.vstack([np.hstack(thumbs[i:i+4]) for i in range(0,len(thumbs),4)]))
    print('原生分辨率眼睛检查',len(M),'帧','眼部亮度与运动分位数',np.nanpercentile(M[:,1:6],[0,1,50,95,99,100],axis=0).round(2))
    print('开眼运动最大值',round(worst[0][0],2) if worst else '没有有效相邻帧')
if __name__=='__main__':inspect_eyes()
