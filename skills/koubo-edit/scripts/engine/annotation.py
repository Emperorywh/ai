"""只在实录提示点显示短注或圆环。时间相对当前镜头，不改动双语字幕和原素材。"""
from composition import fields, number, is_pip, cfg, fps, cache
from captions import at, header, gold
from PIL import ImageFont

def events(cuts,marks):
    result={}
    windows={}
    for m in marks:
        fields(m,'shot start end text x size ring')
        i=m['shot']
        if type(i)!=int or not 1<=i<=len(cuts):raise ValueError('标注镜头编号无效')
        t=cuts[i-1]
        total=(t['output'][1]-t['output'][0])/fps
        a=number(m.get('start',0))
        b=number(m.get('end',total))
        if not 0<=a<b<=total+.0001 or at(a)==at(b):
            raise ValueError(f'镜头 {i} 标注时段超出镜长 {total:.3f} 秒或太短')
        pip=is_pip(t)
        ring='ring' in m
        if ring==('text' in m):raise ValueError('每条标注指定一个 text 或 ring')
        slot=windows.setdefault((i,ring),[])
        if any(a<hi and b>lo for lo,hi in slot):raise ValueError(f'镜头 {i} 同类标注重叠')
        slot.append((a,b))
        def emit(style,fmt,text):
            row=f'Dialogue: 2,{at(a)},{at(b)},{style},,0,0,0,,'
            result.setdefault(i,[]).append(row+'{'+fmt+r'\fad(85,65)}'+text+'\n')
        if ring:
            if not pip:raise ValueError('圆环仅用于分镜中的演示区')
            x,y,r=[round(number(v)) for v in m['ring']]
            if r<15 or x-r<84 or x+r>1644 or y-r<872 or y+r>1732:
                raise ValueError('请在 1728×3072 成片的演示区内圈选细节，留足边距')
            # 双轮廓在明暗两种背景下均有边界。中心透明。
            k=round(.552285*r)
            path=(f'm {r} 0 b {r+k} 0 {2*r} {r-k} {2*r} {r} {2*r} {r+k} {r+k} {2*r} {r} {2*r} '
                  f'{r-k} {2*r} 0 {r+k} 0 {r} 0 {r-k} {r-k} 0 {r} 0')
            for color,thick in [('131313',12),(gold,8)]:
                emit('Shape',rf'\an7\pos({x-r},{y-r})\p1\1a&HFF&\3c&H{color}&\bord{thick}\shad0',path)
        else:
            text=m['text']
            if not isinstance(text,str) or not text.strip() or len(text)>60 or any(c in text for c in '{}\\\r\n'):
                raise ValueError('请填写简短的单行标注纯文字')
            x=round(number(m.get('x',864)))
            y=1888 if pip else 360
            size=round(number(m.get('size',94)))
            if not 64<=size<=110:raise ValueError('标注字号须在 64 至 110 之间')
            font=ImageFont.truetype(str(cache/'fonts'/'NotoBold.otf'),round(size*.73))
            w=round(font.getlength(text)/2)+64
            if x-w<40 or x+w>1688 or (pip and cfg['caption_lift']>100):
                raise ValueError(f'镜头 {i} 标注可能出框或挡字幕，请精简或重新排版')
            if not pip:
                emit('Shape',rf'\pos({x-w},{y-68})\p1\blur4\1c&H191716&\1a&H2A&',f'm 0 0 l {2*w} 0 {2*w} 136 0 136')
            emit('Main',rf'\an5\pos({x},{y})\fs{size}\bord0\shad0\1c&H{gold}&',text)
    for i,lines in result.items():
        content=(header+''.join(lines)).encode('utf-8-sig')
        (cache/f'mark{i:02}.ass').write_bytes(content)
        result[i]=content
    return result
