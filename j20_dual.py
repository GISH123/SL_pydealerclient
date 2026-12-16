"""J20 BAC deployment paths and explicit offline self-test."""
import os
import sys
import json
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
TEST = sys.argv[1:2] == ["--j20-selftest"]
APP = Path(sys.executable if FROZEN else __file__).resolve().parent
if TEST and not FROZEN and len(sys.argv) == 3:
    APP = Path(sys.argv[2]).resolve()
B = APP / "models/saved_model"
H = APP / "models/saved_model_horizontal"

def check(ok, msg):
    if not ok:
        raise RuntimeError(str(msg))

def start():
    if TEST:
        os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
        os.chdir(APP / "offline_check")
    elif FROZEN:
        os.chdir(APP)

def configure(cfg):
    if cfg.gametype != "BAC" or int(cfg.onelabel) != 1:
        return
    root = APP if TEST or FROZEN else Path.cwd()
    check(cfg.dnn_model.strip(), "Missing dnn model")
    base = (root / cfg.dnn_model.strip()).resolve()
    cfg.dnn_model = str(base)
    if not cfg.dnn_model_horizontal:
        return
    horizontal = (root / cfg.dnn_model_horizontal).resolve()
    for path in (base, horizontal):
        for name in ("saved_model.pb", "variables/variables.index"):
            check((path/name).is_file(), "Missing model file: "+str(path/name))
        check(any((path/"variables").glob("variables.data-*")), "Missing weights: "+str(path))
    check(not base.samefile(horizontal), "BAC model paths must be different")
    check(cfg.model_class_mapping_mode=="numeric_folder_lexicographic",
          "Check BAC model_class_mapping_mode for green_v4 and E49")
    cfg.dnn_model_horizontal = str(horizontal)

def exercise(cfg,Detector,VideoManager):
    import numpy as np, tensorflow as tf
    from datamanager import DataMgrInstance
    check(cfg.gametype=="BAC" and cfg.onelabel==1,"BAC config failed")
    DataMgrInstance().gmtype="BAC"
    have=len(tf.config.list_physical_devices("GPU"))
    check(not have,"Requested device unavailable or CPU isolation failed")
    orig=tf.saved_model.load
    nets={}
    def track(path,*a,**kw):
        p=Path(os.fsdecode(path)).resolve()
        check(p in (B,H) and p not in nets,"Unexpected model load "+str(p))
        nets[p]=orig(path,*a,**kw)
        return nets[p]
    tf.saved_model.load=track
    try:d=Detector()
    finally:tf.saved_model.load=orig
    check(set(nets)=={B,H} and d.model is nets[B] and d._horizontal_model is nets[H],"Wrong loaded models")
    class Count:
        def __init__(self,net):self.net=net;self.n=0
        def __call__(self,x,*args,**kw):
            self.n+=1
            y=self.net(x,*args,**kw)
            arr=y.numpy()
            check(arr.shape==(1,54) and np.isfinite(arr).all() and abs(float(arr.sum())-1)<1e-4 and arr.min()>=0,"Invalid output")
            self.out=arr[0]
            self.device=y.device
            return y
    base=d.model=Count(d.model)
    horizontal=d._horizontal_model=Count(d._horizontal_model)
    vm=VideoManager.__new__(VideoManager)
    vm.gametype="BAC"
    vm.onelabel=cfg.onelabel
    pos={p.index:p for p in cfg.pos_list}
    ids=sorted([*range(53),99],key=str)
    checks=[]
    rng=np.random.default_rng(49)
    for fid,i in enumerate([5,1,6,2,4,3,6,3,5,4,2,1],1):
        shape=(180,120,3) if i<5 else (120,180,3)
        img=rng.integers(256,size=shape,dtype=np.uint8)
        before=(base.n,horizontal.n)
        result=vm.predict_card(d,img,"offline",pos[i],fid)
        delta=(base.n-before[0],horizontal.n-before[1])
        check(delta==((1,0) if i<=4 else (0,1)),("routing",i,delta))
        counter=base if i<=4 else horizontal
        p=counter.out
        cid=ids[int(p.argmax())]
        check(int(result[-1])==cid,("mapping",i,cid,result[-1]))
        score=float(p.max())
        checks.append(dict(slot=i,file=str(fid),route="green_v4" if i<=4 else "E49",cid=cid,score=score,
            at85=score>=.85,xml=1<=cid<=52 and score>=cfg.scoremap[cid],prob=p.tolist(),output_device=counter.device))
        print("Index",i,checks[-1]["route"],"id",cid,"score",round(score,6),flush=True)
    check((base.n,horizontal.n)==(8,4),"Unexpected forward count")
    report=dict(frozen=FROZEN,gpu_devices=have,tf=tf.__version__,base=str(B),horizontal=str(H),checks=checks)
    path=APP/"offline_check"/("exe.json" if FROZEN else "python.json")
    path.write_text(json.dumps(report,indent=2),encoding="utf8")
    print("ROUTING PASS 12/12 | 1 forward/ROI | base 8 E49 4 | offline only",flush=True)
