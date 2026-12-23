"""逐帧提取脸、虹膜、嘴部和肩部运动特征，供选条及复查使用。"""
from base import *
import cv2, mediapipe as mp
cv2.setNumThreads(2)
ids=[33,133,159,145,468,362,263,386,374,473,1,152,234,454,10,13,14,61,291,70,300,105,334]
def info(face,width,height):
    a=np.array([[face.landmark[k].x*width,face.landmark[k].y*height,face.landmark[k].z*width] for k in ids])
    xy=a[:,:2]; z=a[:,2]
    le,re=xy[[4,9]]
    vec=xy[6]-xy[0];dist=np.linalg.norm(vec);r=vec/dist;d=np.array([-r[1],r[0]])
    def eye(o):
        l,h,u,b,c=xy[o:o+5]
        size=np.linalg.norm(l-h)
        return [(c-(l+h)*.5)@r/size,(c-(l+h)*.5)@d/size,(b-u)@d/size,(c-(u+b)*.5)@d/size]
    yaw=np.degrees(np.arctan2(z[6]-z[0],dist))
    pitch=np.degrees(np.arctan2(z[11]-z[14],np.linalg.norm(xy[11]-xy[14])))
    return [*((xy[0]+xy[6])*.5),dist,np.degrees(np.arctan2(r[1],r[0])),yaw,pitch,*eye(0),*eye(5),
            np.linalg.norm(xy[16]-xy[15])/dist,*xy[15],*(xy[18]-xy[17]),xy[14,1],*xy[:10].flatten()]
def trace():
    cap=cv2.VideoCapture(str(cache/'proxy.mp4'))
    stats=[];before=None;sample=[]
    with mp.solutions.face_mesh.FaceMesh(max_num_faces=1,refine_landmarks=True,min_detection_confidence=.48,min_tracking_confidence=.52) as mesh:
        while True:
            ok,b=cap.read()
            if not ok:break
            h,w=b.shape[:2];n=len(stats)
            lum=cv2.cvtColor(b,cv2.COLOR_BGR2GRAY)
            if before is None:before=lum
            r=mesh.process(cv2.cvtColor(b,cv2.COLOR_BGR2RGB))
            a=info(r.multi_face_landmarks[0],w,h) if r.multi_face_landmarks else [np.nan]*40
            dif=cv2.absdiff(before,lum)
            stats.append([*a,lum.mean(),lum.std(),dif.mean(),dif[int(h*.7):].mean(),cv2.Laplacian(lum,cv2.CV_32F).var()])
            before=lum
            if n%800==0:print(n,round(n*step/fps,1),np.round(a[:15],3),flush=True)
    cap.release()
    np.save(data/'proxy.npy',np.array(stats,np.float32))
    print(len(stats),'lost',np.isnan(np.array(stats)[:,0]).sum())
def sheet():
    cap=cv2.VideoCapture(str(cache/'proxy.mp4'))
    blocks=read(data/'原声.json')
    frames={}
    for i,o in enumerate(blocks):
        t0=o['t0'];t1=o['t1']
        for j,t in enumerate(np.linspace(t0+.29,t1-.29,3)):
            frames[round(t*fps/step)]=(i,j,t)
    nx=3;sy=126;sx=151
    grid=np.zeros((sy*16,3*nx*sx,3),np.uint8)
    n=0
    while True:
        ok,b=cap.read()
        if not ok:break
        if n in frames:
            i,j,t=frames[n]; row=(i//nx)%16; col=(i%nx)*3+j
            h,w=b.shape[:2]; small=cv2.resize(b[round(h*.275):round(h*.675),round(w*.17):round(w*.83)],(sx-2,sy-3),interpolation=cv2.INTER_AREA)
            cv2.putText(small,str(i)+' '+str(round(t,1)),(2,14),cv2.FONT_HERSHEY_SIMPLEX,.45,(0,255,255),1,cv2.LINE_AA)
            grid[row*sy:row*sy+sy-3,col*sx:col*sx+sx-2]=small
            if (i%(16*nx)==16*nx-1 or i==len(blocks)-1) and j==2:
                save_image(cache/f'takes{i//(16*nx)}.jpg',grid,[1,92]);grid.fill(0)
        n+=1
if __name__=='__main__': (sheet if 'sheet' in sys.argv else trace)()
