"""录屏：python -X utf8 rec.py start <局名> | stop | status
画面：ffmpeg ddagrab（主屏，游戏全屏所在）→ 缩到 1920x1080 30fps → h264_nvenc；声音：WASAPI 回环（系统声音）另存 wav。
文件：runs/<局名>/game.mkv、game.wav、rec.json（开始时刻，用来对齐思考日志）。
start 会在后台起 rec_daemon，stop 写停止标记并等它收尾。
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(os.path.dirname(HERE), "runs")
FF = os.environ.get("NA_FFMPEG", "ffmpeg")   # ffmpeg 7+（需要 ddagrab 和 h264_nvenc）
CUR = os.path.join(RUNS, "current.json")


class Keeper:
    """录的是整块主屏：游戏被别的窗口盖住时，每 4 秒把它拉回前台（借桥接服务的前台截图），记在 keeper.log。"""
    def __init__(self, run_dir):
        self.last, self.log = 0, os.path.join(run_dir, "keeper.log")

    def tick(self):
        if time.time() - self.last < 4:
            return
        self.last = time.time()
        try:
            import win32gui
            sys.path.insert(0, HERE)
            from client import call
            fg = win32gui.GetWindowText(win32gui.GetForegroundWindow())
            if fg != "崩坏：因缘精灵":
                call("shot", {"ocr": False}, timeout=20)
                open(self.log, "a", encoding="utf-8").write(f"{time.strftime('%H:%M:%S')} 前台是「{fg}」，已拉回游戏" + chr(10))
        except Exception as error:
            open(self.log, "a", encoding="utf-8").write(f"{time.strftime('%H:%M:%S')} {error}" + chr(10))


def daemon(run_dir):
    import threading
    import wave
    import pyaudiowpatch as pa

    stop = os.path.join(run_dir, "stop")
    t0 = time.time()
    vf = os.path.join(run_dir, "game.mkv")
    ff = subprocess.Popen([FF, "-y", "-v", "error", "-filter_complex",
                           "ddagrab=output_idx=0:framerate=30:draw_mouse=0,hwdownload,format=bgra,scale=1920:1080:flags=bicubic,format=yuv420p[v]",
                           "-map", "[v]", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "23", "-b:v", "0",
                           "-g", "60", vf], stdin=subprocess.PIPE, stderr=open(os.path.join(run_dir, "ffmpeg.log"), "w"),
                          creationflags=0x08000000)   # CREATE_NO_WINDOW：别弹黑框（会被录进去）
    p = pa.PyAudio()
    dev = p.get_default_wasapi_loopback()
    rate, ch = int(dev["defaultSampleRate"]), int(dev["maxInputChannels"])
    wf = wave.open(os.path.join(run_dir, "game.wav"), "wb")
    wf.setnchannels(ch); wf.setsampwidth(2); wf.setframerate(rate)
    state = {"frames": 0}
    lock = threading.Lock()   # 回调线程和补静音的主线程都会写：必须加锁，且只用 writeframesraw（writeframes 会回头改文件头，并发时把音频写进文件头）

    def cb(data, n, info, status):
        with lock:
            wf.writeframesraw(data)
            state["frames"] += n
        return (None, pa.paContinue)

    st = p.open(format=pa.paInt16, channels=ch, rate=rate, input=True, input_device_index=dev["index"],
                frames_per_buffer=1024, stream_callback=cb)
    st.start_stream()
    json.dump({"start": t0, "start_local": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0)),
               "audio": f"{rate}/{ch}", "fps": 30}, open(os.path.join(run_dir, "rec.json"), "w"))
    # 回环在没有声音时不出数据：用静音补齐，保证 wav 时长 = 录像时长
    keep = Keeper(run_dir)
    while not os.path.exists(stop) and ff.poll() is None:
        time.sleep(0.5)
        keep.tick()
        want = int((time.time() - t0) * rate)
        with lock:
            if want - state["frames"] > rate // 2:
                pad = want - state["frames"]
                wf.writeframesraw(b"\x00" * pad * ch * 2)
                state["frames"] += pad
    st.stop_stream(); st.close(); p.terminate()
    with lock:
        wf.close()            # close 时按实际写入长度补好文件头
    try:
        ff.stdin.write(b"q"); ff.stdin.flush()
    except Exception:
        pass
    ff.wait(timeout=30)
    json.dump({**json.load(open(os.path.join(run_dir, "rec.json"))), "end": time.time()},
              open(os.path.join(run_dir, "rec.json"), "w"))
    open(os.path.join(run_dir, "done"), "w").close()


def start(name):
    run_dir = os.path.join(RUNS, name)
    os.makedirs(run_dir, exist_ok=True)
    for f in ("stop", "done"):
        if os.path.exists(os.path.join(run_dir, f)):
            os.remove(os.path.join(run_dir, f))
    subprocess.Popen([sys.executable, "-X", "utf8", __file__, "_daemon", run_dir],
                     creationflags=0x00000008 | 0x00000200, close_fds=True)   # DETACHED + NEW_GROUP
    json.dump({"run": name, "dir": run_dir}, open(CUR, "w", encoding="utf-8"), ensure_ascii=False)
    for _ in range(20):
        if os.path.exists(os.path.join(run_dir, "rec.json")):
            break
        time.sleep(0.5)
    return status()


def stop():
    cur = json.load(open(CUR, encoding="utf-8"))
    open(os.path.join(cur["dir"], "stop"), "w").close()
    for _ in range(60):
        if os.path.exists(os.path.join(cur["dir"], "done")):
            break
        time.sleep(0.5)
    return status()


def status():
    if not os.path.exists(CUR):
        return {"recording": False}
    cur = json.load(open(CUR, encoding="utf-8"))
    d = cur["dir"]
    out = {"run": cur["run"], "dir": d, "done": os.path.exists(os.path.join(d, "done"))}
    for f in ("game.mkv", "game.wav"):
        p = os.path.join(d, f)
        out[f] = round(os.path.getsize(p) / 1e6, 1) if os.path.exists(p) else None
    rj = os.path.join(d, "rec.json")
    if os.path.exists(rj):
        r = json.load(open(rj))
        out["elapsed"] = round((r.get("end") or time.time()) - r["start"], 1)
    return out


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "_daemon":
        daemon(sys.argv[2])
    elif cmd == "start":
        print(json.dumps(start(sys.argv[2]), ensure_ascii=False))
    elif cmd == "stop":
        print(json.dumps(stop(), ensure_ascii=False))
    else:
        print(json.dumps(status(), ensure_ascii=False))
