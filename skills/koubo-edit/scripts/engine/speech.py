"""BiCIF 识别，保留声学时间戳和静音检测结果。"""
from base import *
import wave, re
import kaldi_native_fbank as knf
import onnxruntime as ort
def recognize(wav,label,threshold=None):
    m=rt/cfg['asr_model']
    lex=read(m/'tokens.json')
    mvn=(m/'am.mvn').read_text().splitlines()
    shift,scale=(np.array(s.split()[3:-1],np.float32) for s in mvn if s.startswith('<Learn'))
    opts=knf.FbankOptions()
    opts.frame_opts.dither=0;opts.frame_opts.window_type='hamming';opts.mel_opts.num_bins=80
    so=ort.SessionOptions();so.intra_op_num_threads=5;so.inter_op_num_threads=1
    ses=ort.InferenceSession(str(m/'model_quant.onnx'),so,providers=['CPUExecutionProvider'])
    w=wave.open(str(wav),'rb');assert w.getframerate()==16000 and w.getnchannels()==1
    x=np.frombuffer(w.readframes(w.getnframes()),np.int16).astype('f')
    rms=10*np.log10(1.e-12+np.mean((x[:len(x)//160*160].reshape(-1,160)/32768)**2,1))
    np.save(data/(label+'_dB.npy'),rms)
    v=np.flatnonzero(rms>(threshold if threshold!=None else cfg['threshold_db']))
    # 保留静音边缘和擦音，对长时间连续说话按最低能量点分块
    spans=[]
    # 合并素材的文件接缝是硬边界。成片和母带已重排，不再使用原片边界。
    bounds=[0,len(rms)]
    if label in ('原声','asr') and cfg.get('sources'):
        bounds[1:1]=[round(s['start_sec']*100) for s in cfg['sources'][1:]]
    for lo,hi in zip(bounds,bounds[1:]):
        active=v[np.searchsorted(v,lo):np.searchsorted(v,hi)]
        for group in np.split(active,np.where(np.diff(active)>62)[0]+1):
            if len(group)<4:continue
            a=max(lo,group[0]-30);b=min(hi,group[-1]+32)
            while b-a>2230:
                q=int(a+1100+np.argmin(np.convolve(rms[a+1100:a+2050],np.ones(20),'valid'))+10)
                spans.append([a,q+4]);a=q-4
            spans.append([a,b])
    result=[]
    for a,b in spans:
        f=knf.OnlineFbank(opts);f.accept_waveform(16000,x[a*160:b*160].tolist()); f.input_finished()
        mat=np.vstack([f.get_frame(j) for j in range(f.num_frames_ready)])
        idx=np.clip(np.arange(0,len(mat),6)[:,None]+np.arange(-3,4),0,len(mat)-1)
        feats=(mat[idx].reshape(-1,560)+shift)*scale
        logits,n,al,peaks=ses.run(None,{'speech':feats[None],'speech_lengths':np.asarray([len(feats)],'i')})
        n=int(n[0])
        if not n:continue
        ids=logits[0,:n].argmax(-1); tokens=[lex[k] for k in ids]
        jumps=np.where(peaks[0]>.9999)[0]
        if len(jumps)!=n+1:
            jumps=np.searchsorted(np.cumsum(al[0])*(n+1)/al.sum(),np.arange(1,n+2)-.0001)
        stamps=(jumps-1.5)*.02+a/100
        words=[]
        for j,t in enumerate(tokens):
            if t.startswith('<'):continue
            start=max(a/100,stamps[j]);end=min(b/100,start+.54,stamps[j+1])
            words.append([t,round(float(start),3),round(float(end),3)])
        txt=''.join(z[0] for z in words).replace('@@','')
        print('%7.2f %7.2f'%(a/100,b/100),txt,flush=True)
        result.append(dict(t0=float(a/100),t1=float(b/100),text=txt,words=words))
    save(data/(label+'.json'),result)
if __name__=='__main__':
    if len(sys.argv)==1: recognize(cache/'asr.wav','原声')
    else: recognize(cache/(sys.argv[1]+'.wav'),sys.argv[1],float(sys.argv[2]))
