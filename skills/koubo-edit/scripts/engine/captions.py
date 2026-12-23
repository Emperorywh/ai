"""用成片识别与原声字时钟交叉对齐。字幕文字与翻译在独立双语稿维护。"""
from timeline import *
from PIL import ImageFont
import difflib,collections
def norm(s):return re.sub('[^a-z0-9一-龥]','',s.lower()).translate(str.maketrans('的地得她它','的的的他他'))
def stamps(blocks):
    seq=[]
    for b in blocks:
        for sym,a,d in b['words']:
            s=norm(sym)
            for i,ch in enumerate(s):seq.append((ch,a+(d-a)*i/len(s),d))
    return seq
def align(text,asr):
    s=''.join(v[0] for v in asr)
    matcher=difflib.SequenceMatcher(None,text,s,autojunk=False)
    mapping={};errors=[]
    for code,i,j,a,b in matcher.get_opcodes():
        if code=='equal':
            for k in range(i,j):mapping[k]=asr[a+k-i][1]
        else:errors.append([code,i,j,text[i:j],s[a:b]])
    return mapping,errors
def cues(asr='rough'):
    cuts=edit();source=read(data/'原声.json')
    raw=[s.split('|') for s in (here/'双语稿.txt').read_text(encoding='utf-8-sig').splitlines() if s.strip() and not s.startswith('#')]
    raw=[[s.strip() for s in row] for row in raw]
    for j,row in enumerate(raw,1):
        if len(row)!=4 or not row[0].isdigit() or not norm(row[1]) or not row[2] or '待译' in row[2]:
            raise ValueError(f'双语稿第 {j} 条缺少镜号、中英字幕或分隔符，请核对翻译')
        if any(x in ''.join(row) for x in ('{','}',chr(92))):raise ValueError('请去掉字幕中的 ASS 控制符')
        if any(w not in row[1] for w in row[3].split(',') if w):raise ValueError(f'第 {j} 条强调词与原文不一致')
    ids=[int(row[0]) for row in raw]
    if ids!=sorted(ids) or sorted(set(ids))!=[t['number'] for t in cuts]:raise ValueError('双语稿镜头顺序或覆盖范围与时间轴不一致')
    whole=''.join(norm(z[1]) for z in raw)
    mapping,diff=align(whole,stamps(read(data/(asr+'.json'))))
    save(data/('比对_'+asr+'.json'),diff)
    print('识别差异',diff)
    energy=np.load(data/(asr+'_dB.npy'))
    pos=0;rows=[]
    for t in cuts:
        group=[s for s in raw if int(s[0])==t['number']]
        draft=''.join(norm(s[1]) for s in group)
        if norm(t['text'])!=draft:print('实录核对',t['number'],norm(t['text']),draft)
        a,b=[v/fps for v in t['output']]
        start=t['source'][0]/fps
        own=[(c,a+(u-start)/t['speed'],a+(v-start)/t['speed']) for c,u,v in stamps([source[k] for k in t['ids']]) if start<=u<t['source'][1]/fps]
        loc,_=align(draft,own);off=0
        for j,(_,cn,en,words) in enumerate(group):
            w=norm(cn)
            if j==0:
                loud=np.flatnonzero(energy[round(a*100):round(b*100)]>-34)
                first=a+min(.33,loud[0]/100 if len(loud) else .1)
                on=max(a,first-.095)
            else:
                x=loc.get(off,a+(b-a)*off/len(draft))
                nextx=loc.get(off+1,x+.15)
                if nextx-x>.32:x=nextx-.17
                y=mapping.get(pos,x);ny=mapping.get(pos+1,y+.15)
                if ny-y>.32:y=ny-.17
                on=(x*.6+y*.4 if abs(x-y)<.28 else x)-.025
                on=max(rows[-1]['start']+.96,min(on,b-1.05))
                on=a+cfg.get("caption_offsets",{}).get(str(t['number'])+"."+str(j),on-a)
                rows[-1]['end']=on
            end=b
            if t['number']==len(cuts):end-=.065
            rows.append(dict(shot=t['number'],start=on,end=end,cn=cn,en=en,em=[k for k in words.split(',') if k]))
            off+=len(w);pos+=len(w)
    assert pos==len(whole)
    for k,c in enumerate(rows):
        c['start']=round(c['start'],3);c['end']=round(c['end'],3)
        if k and rows[k-1]['shot']==c['shot']:rows[k-1]['end']=c['start']
        if c['end']-c['start']<=.72 or (k and c['start']<rows[k-1]['end']):
            raise ValueError(f"镜头 {c['shot']} 字幕过短或重叠，请合并短句或复核 caption_offsets")
    return rows
def srt(t):
    ms=round(t*1000)
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"
def at(t):
    cs=max(0,round(t*100))
    return f"{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}"
def write_srt(rows):
    for filename,langs in [('字幕',['cn']),('英文字幕',['en']),('中英双语字幕',['cn','en'])]:
        text=''
        for i,c in enumerate(rows):
            text+=f"{i+1}\n{srt(c['start'])} --> {srt(c['end'])}\n"+'\n'.join(c[k] for k in langs)+'\n\n'
        (out/(filename+'.srt')).write_text(text,encoding='utf-8')
header="""[Script Info]
ScriptType: v4.00+
PlayResX: 1728
PlayResY: 3072
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,Noto Sans CJK SC,145,&H00FFFFFF,&H00FFFFFF,&H68160E08,&H38130904,-1,0,0,0,100,100,0,0,1,4.2,5,8,0,0,0,1
Style: English,Inter Caption,79,&H00F6F9FF,&H00FFFFFF,&H60190F07,&H48130904,0,0,0,0,100,100,0,0,1,3.6,4,8,0,0,0,1
Style: Shape,Inter Caption,60,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
accent=cfg['accent_rgb'].strip('#')
if not re.fullmatch('[a-fA-F0-9]{6}',accent):raise ValueError('强调色请填六位 RGB 色值')
gold=accent[4:]+accent[2:4]+accent[:2]
lift=int(cfg['caption_lift']);scale=float(cfg['caption_scale'])
if not -220<=lift<=600 or not .8<=scale<=1.12:raise ValueError('请检查字幕位置和比例，超出默认安全区需重新排版')
def place(msg):
    # ASS 使用 1728×3072 的逻辑画布，位置随 9:16 物理分辨率缩放。
    if not lift:return msg
    def shift(m):
        args=m[2].split(',')
        for i in ([1,3] if m[1]=='move' else [1]):args[i]=str(int(args[i])-lift)
        return chr(92)+m[1]+'('+','.join(args)+')'
    return re.sub(r'\\(pos|move)\(([0-9,]+)\)',shift,msg)
def wrap(s,font,limit):
    if font.getlength(s)<limit:return [s]
    split=[(s[:m.start()],s[m.end():]) for m in re.finditer(' ',s)]
    def cost(pair):
        a,b=pair;x,y=map(font.getlength,pair)
        return abs(x-y)+4*max(0,max(x,y)-limit)+(160 if a.split()[-1].lower() in 'a the to his of as at and you he to with your an'.split() else 0)-(100 if a[-1] in ',.?' else 0)
    if not split:raise ValueError('英文单词过宽，请按含义改短 '+s)
    result=list(min(split,key=cost))
    if max(map(font.getlength,result))>limit:raise ValueError('英文超出两行安全宽度，请精简或拆条 '+s)
    return result
def compose(rows):
    enfont=ImageFont.truetype(str(cache/'fonts'/'Caption.ttf'),round(63*scale))
    cnfont=ImageFont.truetype(str(cache/'fonts'/'NotoBold.otf'),100)
    cuts=edit()
    log=[]
    def compose_range(low,high):
        events=[]
        def say(z,a,b,sty,msg):
            start=max(low,a);end=min(high,b)
            if end-start<.014:return
            events.append(f'Dialogue: {z},{at(start-low)},{at(end-low)},{sty},,0,0,0,,{place(msg)}\n')
        for c in rows:
            a,b=c['start'],c['end'];cn=c['cn'];en=c['en']
            if b<low or a>high:continue
            size=round(1.448*min(104*scale,1380/max(.1,cnfont.getlength(cn))*100))
            if size<99:raise ValueError('中文在手机上会太小，请按语义拆条 '+cn)
            # 字形外部留出手机平台侧边操作区，中文在前，英文居次
            for w in c['em']:cn=cn.replace(w,r'{\1c&H'+gold+'&}'+w+r'{\1c&HFFFFFF&}')
            lines=wrap(en,enfont,1368)
            if high==1e6:log.append([c['shot'],round(a,2),round(b,2),size,c['cn'],' / '.join(lines)])
            # 深色柔影只覆盖字后，短距离缓入
            msg=r'{\an8\move(850,2128,850,2116,0,115)\fad(63,42)\blur1.0\fs'+str(size)+'}'+cn
            enmsg=r'{\an8\move(850,2290,850,2282,0,115)\fad(68,42)\blur0.8}'+r'\N'.join(lines)
            say(3,a,b,'Main',msg);say(3,a,b,'English',enmsg)
            # 轻柔局部压暗，避免拉链等衣物细节穿过字形
            say(1,a,b,'Shape',r'{\pos(70,2104)\p1\blur72\1c&H140C05&\1a&HAD&\fad(70,48)}m 0 0 l 1560 0 1560 '+('342' if len(lines)>1 else '270')+' 0 '+('342' if len(lines)>1 else '270'))
        # 进度只用于有顺序和数量意义的排比段落
        for item in cfg.get('steps',[]):
            parts=item['shots']
            units=[x for part in parts for x in part]
            if not units or not all(parts) or min(units)<1 or max(units)>len(cuts) or units!=sorted(set(units)):raise ValueError('进度分组镜头号无效')
            for i,ids in enumerate(parts):
                a=cuts[ids[0]-1]['output'][0]/fps;b=cuts[ids[-1]-1]['output'][1]/fps
                for j in range(len(parts)):
                    xx=850-((len(parts)*99-15)//2)+99*j
                    cl=gold if j<=i else 'FFFFFF'
                    op='00' if j<=i else 'A5'
                    say(2,a,b,'Shape',r'{\pos('+str(xx)+r',2068)\p1\1c&H'+cl+r'&\1a&H'+op+r'&\3c&H20140F&\3a&H98&\bord2\blur0.9}m 5 0 l 79 0 b 86 0 86 10 79 10 l 5 10 b -2 10 -2 0 5 0')
        return header.replace('Inter Caption,79,',f'Inter Caption,{round(79*scale)},')+''.join(events)
    (data/'发布版.ass').write_text(compose_range(0,1e6),encoding='utf-8-sig')
    for t in cuts:
        a,b=t['output']
        (cache/f'seg{t["number"]:02}.ass').write_text(compose_range(a/fps,b/fps),encoding='utf-8-sig')
    (data/'断句.txt').write_text('\n'.join(' '.join(map(str,l)) for l in log),encoding='utf8')
if __name__=='__main__':
    r=cues(*sys.argv[1:]);save(data/'字幕时钟.json',r);write_srt(r);compose(r)
