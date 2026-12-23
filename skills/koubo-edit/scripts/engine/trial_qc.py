from gaze import *
def test():
    c=cv2.VideoCapture(str(cache/'compare.mp4'))
    checks=[];grid=[];blinks=[];rows=[]
    for t in edit():
        if t['number'] not in samples:continue
        gstat=np.load(tmp/(key(t)+'.npy'))[stream(t)-t['source'][0]]
        prev=None
        grab=np.argmin(gstat[:,5:7].mean(1))
        for j,s in enumerate(gstat):
            ok,b=c.read()
            assert ok,(t['number'],j)
            top=b[210:500,210:1070];bot=b[842:1132,210:1070]
            if prev is None:prev=(top,bot)
            diff=cv2.absdiff(top,bot)
            mot=[cv2.absdiff(q,w).mean() for q,w in zip(prev,(top,bot))]
            checks.append([t['number'],j,*s[1:11],*mot,np.abs(diff).mean(),cv2.absdiff(prev[0],prev[1]).mean()])
            pair=cv2.resize(np.hstack([top,bot]),(960,162),interpolation=cv2.INTER_AREA)
            if j==int(.55*len(gstat)) or (j==grab and s[5:7].mean()<.18):grid.append(pair)
            if grab-4<=j<=grab+6 and t['number']==samples[min(2,len(samples)-1)]:blinks.append(pair)
            prev=top,bot
    assert not c.read()[0]
    c.release()
    mat=np.asarray(checks);np.save(data/'试片复核.npy',mat)
    print('frames',len(mat),'motion percentiles',np.round(np.percentile(mat[:,12:15],[50,95,99,100],axis=0),2))
    print('excess',np.round(np.percentile(mat[:,13]-mat[:,12],[50,90,99,100]),3))
    print('worst',mat[np.argsort(mat[:,13]-mat[:,12])[-4:]].round(2))
    save_image(cache/'testall.jpg',np.vstack(grid),[1,95])
    save_image(cache/'blink.jpg',np.vstack(blinks),[1,94])
if __name__=='__main__':test()
