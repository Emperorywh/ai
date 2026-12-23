"""原录音逐段处理，48k 浮点母带。时间伸缩前后用短时包络作延迟复核。"""
from gaze import *
from scipy import signal,ndimage
import soundfile as sf, pyloudnorm as pyln
def db(x):return 20*np.log10(np.maximum(x,1.e-9))
def amp(x):return 10**(x/20)
def env(x,hop=144):
    return db(np.mean(x[:len(x)//hop*hop].reshape(-1,hop)**2,axis=1)**.5)
def comp(x,fr=R):
    # 先清理低频振动，再用本条自身的环境声做温和的频谱降噪
    mid=x.mean(1)
    x=mid[None,:]+.3*(x.T-mid[None,:])
    x=signal.sosfiltfilt(signal.butter(3,78,fs=fr,btype='highpass',output='sos'),x).astype('f')
    freq,tm,S=signal.stft(x,fs=fr,nperseg=1536,noverlap=1152,nfft=2048)
    P=np.abs(S.mean(0))**2
    noise=np.percentile(P,12,axis=1,keepdims=True)*4.0
    noise=np.minimum(ndimage.gaussian_filter1d(noise,1.3,axis=0),3e-7)
    clean=np.sqrt(np.maximum(.145,1-1.36*noise/(ndimage.gaussian_filter(P,(.95,1.4))+1.e-13)))
    clean=ndimage.gaussian_filter(clean,(1.7,1.8))
    # 孤立齿音比普通字高时才衰减，轻微改善清晰度
    hf=np.sqrt(P[(freq>4900)&(freq<10500)].sum(0))
    broad=np.sqrt(P[(freq>160)&(freq<4300)].sum(0))
    sibilant=ndimage.gaussian_filter1d(np.clip((db(hf)+50)*.32,0,3.5)*np.clip((db(hf)-db(broad)+6)/9,0,1),1.7)
    def bell(f,width):
        return np.exp(-.5*(np.log2(np.maximum(freq,3)/f)/width)**2)
    eq=1.4*bell(3300,.82)-1.25*bell(320,.70)+.55*bell(148,.45)-.9*bell(7350,.40)
    filt=clean*amp(eq[:,None]-sibilant[None,:]*bell(7300,.52)[:,None])
    _,y=signal.istft(S*filt[None],fs=fr,nperseg=1536,noverlap=1152,nfft=2048)
    return y.T[:x.shape[1]].astype('f')
def tempo(x,speed,flavor='wsola'):
    if abs(speed-1)<.0005:return x
    af=f'atempo={speed:.8f}' if flavor=='wsola' else f'rubberband=tempo={speed:.8f}:pitch=1:window=short:channels=together:transients=mixed'
    raw=sp.check_output([ff,'-v','error','-f','f32le','-ar',str(R),'-ac','2','-i','-','-af',af,'-f','f32le','-'],input=np.ascontiguousarray(x,'f').tobytes())
    return np.frombuffer(raw,np.float32).reshape(-1,2)
def track_delay(x,y,speed):
    ex=env(x.mean(1));ey=env(y.mean(1))
    ex=np.interp(np.arange(len(ey))*speed,np.arange(len(ex)),ex)
    ex=ex.clip(-65,-25);ey=ey.clip(-65,-25)
    d=np.arange(-22,23)
    scores=[np.corrcoef(ex[24:-24],ey[24+h:len(ey)-24+h])[0,1] for h in d]
    return int(d[np.argmax(scores)]*144),round(float(max(scores)),4)

def local_audio(z,cuts,orig):
    """仅根据人工听辨后的清单等长换词或叠加演示原声。所有位置按成片帧时钟取样。"""
    by_id={t['number']:t for t in cuts}
    log=[]
    def level(x):
        rms=float(np.mean(np.square(x,dtype=np.float64)))**.5
        if not np.isfinite(rms) or rms<1.e-5:raise ValueError('音频片段静音或异常，请复听入出点')
        return 20*math.log10(rms)
    for field in ('voice_repairs','demo_audio'):
        repair=field=='voice_repairs'
        used=[]
        for item in cfg.get(field,[]):
            shot=item['shot']
            if type(shot)!=int or shot not in by_id:raise ValueError(f'{field} 镜头号无效 {shot}')
            lo,hi=[round(v*R/fps) for v in by_id[shot]['output']]
            a,b=[round(float(v)*R) for v in item['source']]
            start=lo+round(float(item['at'])*R)
            end=start+b-a
            k=round(float(item['fade_ms'])*R/1000)
            gain=float(item.get('gain_db',0 if repair else -20))
            if not (0<=a<b and lo<=start<end<=hi and 2<=k<=(b-a)//2):
                raise ValueError(f'{field} 第 {shot} 镜音频区间或淡化长度无效，检查原片与镜内秒数')
            if any(i<end and j>start for i,j in used):raise ValueError(f'{field} 第 {shot} 镜同类区间重叠')
            used.append((start,end))
            target=z[start:end]
            weight=np.ones((b-a,1),'f')
            weight[:k,0]=np.sin(np.linspace(0,np.pi/2,k))**2
            weight[-k:]=weight[:k][::-1]
            if repair:
                if 'file' in item or not isinstance(item.get('word'),str) or not item['word'].strip():
                    raise ValueError('换词仅取自本人原片，需填已复听的 word，不接受外部音源')
                if not -6<=gain<=6 or b>len(orig) or b-a<.04*R:
                    raise ValueError('换词请检查增益、起止位置与完整读音')
                if cfg.get('sources') and not any(round(s['start_sec']*R)<=a<b<=round(s['end_sec']*R) for s in cfg['sources']):
                    raise ValueError('换词跨越录制文件边界，请重新选取')
                pad=min(a,round(.115*R))
                orig.seek(a-pad)
                x=comp(orig.read(b-a+pad+round(.12*R),dtype='float32'))[pad:pad+b-a]
                gain+=float(np.clip(level(target)-level(x),-6,6))
                target[:]=target*(1-weight)+x*amp(gain)*weight
            else:
                file=Path(item['file'])
                if not file.is_absolute() or file.drive[1:]!=':' or not file.is_file() or file.suffix.lower() not in ('.wav','.mp4','.mov','.m4a'):
                    raise ValueError('请指定本地 WAV、MP4、MOV 或 M4A 演示原声的绝对路径')
                if not -60<=gain<=-6:raise ValueError('演示原声相对口播增益应在 -60 至 -6 dB 之间')
                raw=sp.check_output([ff,'-nostdin','-v','error','-xerror','-protocol_whitelist','file,pipe',
                    '-ss',f'{a/R:.9f}','-i',str(file),'-map','0:a:0','-t',f'{(b-a)/R:.9f}',
                    '-ac','2','-ar',str(R),'-f','f32le','-'])
                x=np.frombuffer(raw,np.float32).reshape(-1,2)[:b-a]
                if len(x)!=b-a:raise ValueError(f'第 {shot} 镜演示原声不足，请检查源出点')
                # 相对本镜口播调小演示声，额外限制瞬态，避免盖字。
                gain+=min(level(z[lo:hi])-level(x),float(db(abs(z[lo:hi]).max())-db(abs(x).max())))
                target+=x*amp(gain)*weight
            log.append(dict(kind=field,request=item,output_sec=[start/R,end/R],applied_db=round(gain,3)))
    return log

def master(flavor='wsola'):
    cuts=edit();orig=sf.SoundFile(str(cache/'orig.wav'));clips=[];log=[]
    for t in cuts:
        a,b=[round(v*R/fps) for v in t['source']]
        m,n=[round(v*R/fps) for v in t['output']]
        pad=min(a,round(.115*R))
        orig.seek(a-pad)
        x=orig.read(b-a+pad+round(.12*R),dtype='float32')
        if len(x)+round(.05*R)<b-a+pad:raise ValueError(f"原声比所选画面短，复核镜头 {t['number']}")
        x=np.pad(x,((0,max(0,b-a+pad+round(.12*R)-len(x))),(0,0)))
        y=comp(x)
        z=tempo(y,t['speed'],flavor)
        delta,corr=track_delay(y,z,t['speed'])
        first=round(pad/t['speed'])+delta
        if first<0 and a==0 and first>=-int(.05*R):
            z=np.pad(z,((-first,0),(0,0)));first=0
        assert first>=0 and len(z)>=first+n-m,(t['number'],first,len(z),n-m)
        part=z[first:first+n-m].copy()
        # 句内慢速压缩，先统一各条正常发声的电平，保留问句轻重。
        lv=env(part.mean(1),480)
        P=np.percentile(lv,88)
        g0=np.clip((-34-P)*.78,-4.0,3.5)
        if t.get('gain'):g0+=t['gain']
        lv+=g0
        attenuation=np.clip((lv+35)*.35,0,4)
        attenuation+=np.clip((-lv-49)*.35,0,3.8)
        delta_g=ndimage.gaussian_filter1d(attenuation,4)
        gain=g0-np.interp(np.arange(n-m),np.arange(len(lv))*480+240,delta_g)
        for l,i,j,h,dbgain in cfg.get('gain_envelopes',[]):
            if h > a/R and l < b/R:
                gain+=np.interp((a+np.arange(n-m)*t['speed'])/R,[l,i,j,h],[0,dbgain,dbgain,0])
        part*=amp(gain[:,None])
        # 极短等功率接缝，保留当前片段的准确帧数
        k=round(.015*R)
        ramp=np.sin(np.linspace(0,np.pi*.5,k))[:,None]
        part[:k]*=ramp;part[-k:]*=ramp[::-1]
        if clips:
            combined=clips[-1][-k:]*ramp[::-1]+part[:k]*ramp
            clips[-1][-k:]+=combined*ramp*.4
            part[:k]+=combined*ramp[::-1]*.4
        clips.append(part)
        log.append(dict(shot=t['number'],delay_ms=delta/48,env_corr=corr,voice88=round(float(P),2),gain=round(float(g0),2)))
    z=np.vstack(clips)
    edits=local_audio(z,cuts,orig)
    orig.close()
    z[-4800:]*=np.linspace(1,0,4800)[:,None]
    meter=pyln.Meter(R)
    vol=meter.integrated_loudness(z)
    if not np.isfinite(vol):raise ValueError('原声响度异常，请先复查声道或静音')
    z*=amp(cfg['lufs']-vol)
    # 联动双声道前瞻限幅。预留 AAC 真峰值余量。
    peaks=ndimage.maximum_filter1d(abs(z).max(axis=1),int(R*.008))
    g=np.minimum(1,amp(cfg['limit_db'])/np.maximum(peaks,.00001))
    g=ndimage.uniform_filter1d(ndimage.minimum_filter1d(g,int(R*.016)),int(R*.012))
    z*=g[:,None]
    print('综合响度',meter.integrated_loudness(z),'峰值',db(abs(z).max()),'包络最小相关',min(v['env_corr'] for v in log),flush=True)
    save(data/('音频裁切_'+flavor+'.json'),log)
    fn='master' if flavor=='wsola' else flavor
    sf.write(cache/(fn+'.wav'),z,R,subtype='FLOAT')
    if flavor=='wsola':
        if edits or (data/'原声处理.json').exists():save(data/'原声处理.json',edits)
        run([ff,'-v','error','-y','-i',cache/'master.wav','-ac',1,'-ar',16000,cache/'rough.wav'])
        if not cfg['eye_enabled']:return
        # 预览使用与成片相同的母带
        preview=np.vstack([z[round(t['output'][0]*R/fps):round(t['output'][1]*R/fps)] for t in cuts if t['number'] in samples])
        sf.write(cache/'trial.wav',preview,R,subtype='FLOAT')
        run([ff,'-v','error','-y','-i',cache/'compare.mp4','-i',cache/'trial.wav','-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','320k','-movflags','+faststart',out/'视线修正对比.mp4'])
if __name__=='__main__':master(*sys.argv[1:])
