"""Windows x64 的 NVIDIA AR 0.8.7 运行库，直接在本机显卡上调用 GazeRedirection。"""
import ctypes as c
from base import *
P=c.c_void_p
def ck(e,what=''):
    if e:raise RuntimeError(f'NvAR 返回 {e}，位置 {what}')
class Maxine:
    def __init__(self,w,h):
        d=rt/'maxine'
        self.path=os.add_dll_directory(str(d));os.environ['PATH']=str(d)+os.pathsep+os.environ['PATH']
        ar=self.ar=c.CDLL(str(d/'nvARPose.dll'));cv=self.cv=c.CDLL(str(d/'NVCVImage.dll'))
        self.w=w;self.h=h
        s=self.s=P();a=self.a=P()
        ck(ar.NvAR_CudaStreamCreate(c.byref(s)),'stream')
        ck(ar.NvAR_Create(b'GazeRedirection',c.byref(a)),'create')
        cfgb=b'NvAR_Parameter_Config_'
        self.model=os.fsencode(str(d/'models'))
        ck(ar.NvAR_SetString(a,cfgb+b'ModelDir',self.model),'model')
        for k,val in [('Landmarks_Size',68),('Temporal',-1),('GazeRedirect',1),('UseCudaGraph',1),('EyeSizeSensitivity',2)]:
            ck(ar.NvAR_SetU32(a,cfgb+k.encode(),val),k)
        ck(ar.NvAR_SetCudaStream(a,cfgb+b'CUDAStream',s))
        ck(ar.NvAR_Load(a),'load')
        self.i,self.o,self.tmp,self.ci,self.co=[c.create_string_buffer(64) for _ in range(5)]
        for b,kind in [(self.i,b'Input'),(self.o,b'Output')]:
            ck(cv.NvCVImage_Alloc(b,w,h,5,1,0,1,1),'gpu')
            ck(ar.NvAR_SetObject(a,b'NvAR_Parameter_'+kind+b'_Image',b,64),'image')
        for k,n in [(b'Width',w),(b'Height',h)]:
            ck(ar.NvAR_SetS32(a,b'NvAR_Parameter_Input_'+k,n))
        self.arr={}
        for k,n,size in [('Landmarks',136,8),('GazeOutputLandmarks',24,8),('LandmarksConfidence',68,0),
                         ('OutputGazeVector',2,0),('OutputHeadTranslation',3,0),('HeadPose',4,16),('GazeDirection',6,12)]:
            buf=self.arr[k]=np.zeros(n,np.float32)
            fn=ar.NvAR_SetObject if size else ar.NvAR_SetF32Array
            ck(fn(a,b'NvAR_Parameter_Output_'+k.encode(),P(buf.ctypes.data),size or n),k)
        class Boxes(c.Structure):
            _fields_=[('data',P),('n',c.c_uint8),('limit',c.c_uint8)]
        self.rect=(c.c_float*4)()
        self.box=Boxes(c.addressof(self.rect),1,1)
        ck(ar.NvAR_SetObject(a,b'NvAR_Parameter_Output_BoundingBoxes',c.byref(self.box),c.sizeof(Boxes)),'box')
        self.dst=np.empty((h,w,3),np.uint8)
        ck(cv.NvCVImage_Init(self.co,w,h,3*w,P(self.dst.ctypes.data),5,1,0,0))
    def process(self,img):
        assert img.flags.c_contiguous and img.shape==self.dst.shape and img.dtype==np.uint8
        cv=self.cv
        ck(cv.NvCVImage_Init(self.ci,self.w,self.h,3*self.w,P(img.ctypes.data),5,1,0,0))
        ck(cv.NvCVImage_Transfer(self.ci,self.i,c.c_float(1),self.s,self.tmp))
        rc=self.ar.NvAR_Run(self.a)
        conf=float(self.arr['LandmarksConfidence'].mean())
        if rc or not self.box.n or conf<.15:
            return img,0.
        ck(cv.NvCVImage_Transfer(self.o,self.co,c.c_float(1),self.s,self.tmp))
        return self.dst,conf
    def close(self):
        self.ar.NvAR_Destroy(self.a)
        for obj in (self.i,self.o,self.tmp):self.cv.NvCVImage_Dealloc(obj)
        self.ar.NvAR_CudaStreamDestroy(self.s)
