"""From the repository root: python -B build_dual.py"""
import argparse, datetime, hashlib, json, os, shutil, subprocess, sys
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
SPEC = ROOT / "ImageDetector_Latency.spec"

def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda:f.read(1<<20),b""):h.update(chunk)
    return h.hexdigest()

def model(path):
    for f in ("saved_model.pb","variables/variables.index"):
        if not (path/f).is_file():raise FileNotFoundError(path/f)
    if not list((path/"variables").glob("variables.data-*")):
        raise ValueError("Missing variables data in "+str(path))
    return {f.relative_to(path).as_posix():sha(f) for f in path.rglob("*") if f.is_file()}

def fixture(app):
    t=app/"offline_check"
    d=t/"models"
    d.mkdir(parents=True)
    (t/"config.xml").write_text("""<config>
<common vid="J20_TEST" freq="3" onelabel="1" detecttimes="3" saveimagescore="0.85"/>
<model_class_mapping_mode>numeric_folder_lexicographic</model_class_mapping_mode>
<dealer id="1001" host="127.0.0.1" port="1"/><ftp host="127.0.0.1" port="1" user="" password=""/>
<save folder="./disabled" savebigImage="0" autoUpload="0"/><save_small_image>0</save_small_image>
<video_loop>0</video_loop><max_grab_fps>60</max_grab_fps><cap_buffersize>2</cap_buffersize>
<stream_publish_fps>60</stream_publish_fps><stream_drain_grab_max>200</stream_drain_grab_max></config>""",encoding="utf8")
    (d/"videolist.xml").write_text('<config><dnn model="./models/saved_model" model_horizontal="./models/saved_model_horizontal"/><videolist><video vid="J20_TEST" gametype="BAC" stream="./disabled.mp4" position_file="./models/test.xml" width="1920" height="1080"/></videolist></config>',encoding="utf8")
    (d/"test.xml").write_text('<annotation><size><width>1920</width><height>1080</height></size>'+''.join('<object><name>card_%d</name><bndbox><xmin>1</xmin><ymin>1</ymin><xmax>120</xmax><ymax>180</ymax></bndbox></object>'%i for i in range(1,7))+'</annotation>',encoding="utf8")
    (d/"score-threshold.xml").write_text("<pukes>"+"".join("<puke><index>%d</index><threshold>%s</threshold></puke>"%(i,.97 if i==40 else .90) for i in [*range(53),99])+"</pukes>",encoding="utf8")

def compare(t):
    a,b=[json.loads((t/n).read_bytes()) for n in ("python.json","exe.json")]
    if a["frozen"] or not b["frozen"] or a["tf"]!=b["tf"] or len(a["checks"])!=12 or len(b["checks"])!=12:
        raise RuntimeError("Invalid comparison")
    delta=0
    for x,y in zip(a["checks"],b["checks"]):
        for k in ("slot","file","route","cid","at85","xml"):
            if x[k]!=y[k]:raise RuntimeError((x["slot"],k,x[k],y[k]))
        delta=max(delta,max(abs(p-q) for p,q in zip(x["prob"],y["prob"])))
    if delta>1e-5:raise RuntimeError(("CPU score delta",delta))
    return delta

def main():
    import PyInstaller
    p=argparse.ArgumentParser()
    p.add_argument("--base",type=Path,default=ROOT/"models/saved_model")
    p.add_argument("--horizontal",type=Path,default=ROOT/"models/saved_model_horizontal")
    p.add_argument("--output",type=Path,default=Path(ROOT.anchor)/"J20")
    args=p.parse_args()
    paths={"saved_model":args.base.resolve(),"saved_model_horizontal":args.horizontal.resolve()}
    pins={k:model(path) for k,path in paths.items()}
    if pins["saved_model"]==pins["saved_model_horizontal"]:raise ValueError("Identical models")
    if (ROOT/"certs").exists():
        raise RuntimeError("Spec includes certs automatically. Build from a checkout without private certificates.")
    run=args.output.resolve()/datetime.datetime.now().strftime("J20_%y%m%d_%H%M%S_%f")
    run.mkdir(parents=True)
    print("Repo",ROOT,"\nSpec",SPEC,"\nOutput",run,flush=True)
    env=os.environ.copy()
    env.update(PYTHONDONTWRITEBYTECODE="1",PYTHONUTF8="1",PYINSTALLER_CONFIG_DIR=str(run/"cache"))
    env.pop("PYTHONPATH",None)
    env.pop("J20_BAC_HORIZONTAL_MODEL",None)
    lib=Path(sys.prefix)/"Library/bin"
    env["PATH"]=str(lib)+os.pathsep+env.get("PATH","")
    def call(tag,cmd,cwd,settings):
        log=run/(tag+".log")
        print(tag,log,flush=True)
        with log.open("wb") as f:
            with subprocess.Popen(cmd,cwd=cwd,env=settings,stdout=f,stderr=subprocess.STDOUT) as proc:
                while True:
                    try:
                        code=proc.wait(timeout=20)
                        break
                    except subprocess.TimeoutExpired:
                        with log.open("rb") as reader:
                            reader.seek(max(0,log.stat().st_size-1024))
                            tail=reader.read().decode("utf8","replace").strip().splitlines()
                        print(tag,"PID",proc.pid,"|",tail[-1][-140:] if tail else "running",flush=True)
        if code:
            print(log.read_bytes()[-2400:].decode("utf8","replace"))
            raise RuntimeError("See "+str(log))
    files=[SPEC,ROOT/"main.py",ROOT/"detector.py",ROOT/"config.py",ROOT/"j20_dual.py",ROOT/"build_dual.py",ROOT/"videomanager.py",ROOT/"model_class_mapping.py"]
    audit=dict(files={f.name:sha(f) for f in files},models=pins,python=sys.version,pyinstaller=PyInstaller.__version__)
    (run/"inputs.json").write_text(json.dumps(audit,indent=2),encoding="utf8")
    env["J20_DUAL_EXTERNAL_CONFIG"]="1"
    call("build",[sys.executable,"-B","-m","PyInstaller","--distpath",str(run/"dist"),"--workpath",str(run/"work"),str(SPEC)],ROOT,env)
    exe,=list((run/"dist").glob("*/*.exe"))
    app=exe.parent
    if (app/"config.xml").exists() or (app/"models/videolist.xml").exists():
        raise RuntimeError("Unexpected live configuration in dual output")
    if (ROOT/"version.txt").is_file() and not (app/"version.txt").exists():
        shutil.copy2(ROOT/"version.txt",app/"version.txt")
    dest=app/"_internal" if (app/"_internal").is_dir() else app
    for n in ("libexpat.dll","expat.dll","libexpat-1.dll"):
        if (lib/n).is_file() and not (dest/n).exists():shutil.copy2(lib/n,dest/n)
    for name,src in paths.items():
        out=app/"models"/name
        shutil.copytree(src,out)
        if model(out)!=pins[name]:raise ValueError(name+" SHA mismatch")
    fixture(app)
    test=dict(env,CUDA_VISIBLE_DEVICES="-1")
    call("python_cpu",[sys.executable,"-B",str(ROOT/"main.py"),"--j20-selftest",str(app)],run,test)
    test["PATH"]=os.pathsep.join(str(Path(os.environ["SYSTEMROOT"])/d) for d in ("System32",""))
    test.pop("CONDA_PREFIX",None)
    call("exe_cpu",[str(exe),"--j20-selftest"],run,test)
    delta=compare(app/"offline_check")
    if audit["files"]!={f.name:sha(f) for f in files}:raise RuntimeError("Repo sources changed during build")
    (run/"pass.json").write_text(json.dumps(dict(exe=str(exe),sha=sha(exe),max_abs=delta,offline=True),indent=2))
    print("PASS Python vs EXE CPU 12/12 | 1 forward/ROI | max_abs",delta)
    print("EXE",exe)
    print("Local configs not copied. --j20-selftest only for offline checks.")
if __name__=="__main__":main()
