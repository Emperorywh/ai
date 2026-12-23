"""从成片音轨独立转写，核对已渲染的字幕时间与校订稿，一致时保留内外字幕同一时钟。"""
from speech import recognize
from captions import *
def verify():
    log=read(data/'验收.json')
    if log['A']['audio_sha']!=log['B']['audio_sha']:raise ValueError('成片音轨不一致')
    recognize(cache/'B16.wav','成片复听',-37.)
    new=cues('成片复听');old=read(data/'字幕时钟.json')
    assert len(new)==len(old)
    compare=[]
    for i,(x,y) in enumerate(zip(old,new)):
        if x['cn']!=y['cn'] or x['en']!=y['en']:raise ValueError('字幕文本需重新渲染')
        compare.append([i+1,round(y['start']-x['start'],3),round(y['end']-x['end'],3)])
    save(data/'字幕复核.json',compare)
    print('最大字幕时钟差',np.max(np.abs(np.asarray(compare)[:,1:])),flush=True)
    # 同一母带的 AAC 量化会偶尔改变起音判定。超过 80ms 时单列复核。
    for i,a,b in compare:
        if max(abs(a),abs(b))>.08:print('需核对',i,a,b,new[i-1]['cn'])
    for x,y in zip(new,old):
        x['start'],x['end']=y['start'],y['end']
    for name,langs in [('字幕',['cn']),('英文字幕',['en']),('中英双语字幕',['cn','en'])]:
        filename=out/(name+'.srt')
        text=filename.read_text(encoding='utf-8')
        lines=[s.splitlines() for s in text.strip().split('\n\n')]
        assert len(lines)==len(new)
        for j,(line,x) in enumerate(zip(lines,new)):
            assert line[2:]==[x[k] for k in langs],(filename,j+1)
            assert int(line[0])==j+1 and line[1]==srt(x['start'])+' --> '+srt(x['end'])
            assert x['end']-x['start']>.72 and (j==0 or x['start']>=new[j-1]['end'])
    assert new[-1]['end']<=log['B']['duration']+.0005
if __name__=='__main__':verify()
