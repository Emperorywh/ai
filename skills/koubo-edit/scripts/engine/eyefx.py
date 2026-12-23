"""只在眼裂周围做网络输出的稠密配准和高光保护。原始十位 YUV 直接叠加局部差值。"""
from maxine import Maxine
from timeline import *
import cv2
cv2.setNumThreads(2)
def sat(a):return np.clip(a,0,1)
def smooth(a):
    a=sat(a)
    return a*a*(3-2*a)
class Refine:
    def __init__(self):
        self.dis=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
        self.dis.setFinestScale(1)
        self.dis.setGradientDescentIterations(12)
        self.v=np.mgrid[:180,:256][::-1].transpose(1,2,0).astype(np.float32)
    def one(self,img,est,pts,amt):
        # 根据眼角方向构建软遮罩。运动估计在左右眼内独立运行，力度由双眼共享。
        delta=[]
        for eye in pts:
            mean=eye[[0,3]].mean(0)
            x,y=np.rint(mean-[128,90]).astype(int)
            a=img[y:y+180,x:x+256]
            b=est[y:y+180,x:x+256]
            if a.shape!=(180,256,3):continue
            u=eye[3]-eye[0];d=np.linalg.norm(u);u/=max(d,.01)
            offset=self.v-(mean-[x,y]).astype('f')
            xx=offset[:,:,0]*u[0]+offset[:,:,1]*u[1]
            yy=offset[:,:,1]*u[0]-offset[:,:,0]*u[1]
            rad=(xx/(d*.78))**2+((yy+d*.036)/(.46*d))**2
            mask=smooth((1.06-rad)*1.75)
            # 蓝紫色镜片反射沿用原帧，保护镜架和皮肤。用亮度配准避开色散。
            blue=sat((a[:,:,0].astype('f')-a[:,:,2]-8)/30)
            blue=cv2.GaussianBlur(cv2.dilate(blue,np.ones((3,3),'uint8')),(7,7),1.15)
            org=cv2.cvtColor(a,cv2.COLOR_BGR2GRAY);new=cv2.cvtColor(b,cv2.COLOR_BGR2GRAY)
            f=self.dis.calc(new,org,None)
            f=cv2.GaussianBlur(f,(17,17),4.0)
            f=np.clip(f,-d*.14,d*.14)
            # 从目标眼型反向配准，减少合成眼过度睁开以及混合重影。
            mix=amt
            p=self.v-f*(1-mix)
            b2=cv2.remap(b,p,None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REFLECT_101)
            a2=cv2.remap(a,p+f,None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REFLECT_101)
            orgf=a.astype('f');result=b2.astype('f')
            # 压低合成眼白亮度和高光强度，保留原来室内暖色环境的反射
            luma=cv2.cvtColor(b2,cv2.COLOR_BGR2GRAY).astype('f')
            extra=sat((luma-52)/105.)[:,:,None]
            result-=extra*np.array([29,24,16],np.float32)
            result=result*mix+a2*(1-mix)
            delta.append((x,y,(result-orgf)*(mask*(1-blue)*smooth(amt*3.5))[:,:,None]))
        return delta
