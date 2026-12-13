"""
patch_recorder.py — carry the recorder's browser-side fixes into any
fresh installation (local venvs, Streamlit Cloud containers).

Why this exists
---------------
The audio_recorder_streamlit component (0.0.10) ships a compiled JS
bundle with three defects that we fixed by patching the bundle on this
development machine. Those fixes must also apply on Streamlit Cloud,
where the package is freshly installed from requirements.txt:

  1. getUserMedia failures hung the icon red with no feedback
     -> now reports MIC_PERMISSION_DENIED back to the app.
  2. Stereo WAV + JSON byte-array payloads blew past Streamlit's
     25 MB websocket limit for longer recordings (connection closed,
     audio never reached Python)
     -> WAV writer patched to MONO.
  3. Default 48 kHz sample rate inflates payloads
     -> default AudioContext forced to 16 kHz (speech quality).
  4. Recordings could run unbounded
     -> hard 30-second auto-stop.

The patch is IDEMPOTENT (skips if the marker string is present) and
FAILS SILENTLY: if the installed bundle differs, voice input still
works with the stock component behaviour, and the app boots normally.
"""

import json
import os
import shutil

MARKER = "MIC_PERMISSION_DENIED"

# (old, new) exact-string replacements against the compiled bundle.
PATCHES = [
    # 1. Permission failure must reset the icon and report to Python.
    (
        'this.setupMic=async()=>{try{window.stream=this.stream=await this.getStream()}'
        'catch(c){console.log("Error: Issue getting mic",c)}this.startRecording()}',
        'this.setupMic=async()=>{try{window.stream=this.stream=await this.getStream()}'
        'catch(c){console.log("Error: Issue getting mic",c);this.recording=!1;'
        'this.setState({color:this.props.args.neutral_color});'
        'try{PS.setComponentValue(JSON.stringify(Array.from('
        'new TextEncoder().encode("MIC_PERMISSION_DENIED"))))}catch(e){};return}'
        'this.startRecording()}',
    ),
    # 2+3. Mono WAV header + left-channel-only PCM writer.
    (
        'e=new ArrayBuffer(44+2*c.length),t=new DataView(e);'
        'this.writeUTFBytes(t,0,"RIFF"),t.setUint32(4,44+2*c.length,!0),'
        'this.writeUTFBytes(t,8,"WAVE"),this.writeUTFBytes(t,12,"fmt "),'
        't.setUint32(16,16,!0),t.setUint16(20,1,!0),t.setUint16(22,2,!0),'
        't.setUint32(24,this.sampleRate,!0),t.setUint32(28,4*this.sampleRate,!0),'
        't.setUint16(32,4,!0),t.setUint16(34,16,!0),'
        'this.writeUTFBytes(t,36,"data"),t.setUint32(40,2*c.length,!0);'
        'let l=c.length,n=44;for(let s=0;s<l;s++)t.setInt16(n,32767*c[s],!0),n+=2;',
        'e=new ArrayBuffer(44+c.length),t=new DataView(e);'
        'this.writeUTFBytes(t,0,"RIFF"),t.setUint32(4,44+c.length,!0),'
        'this.writeUTFBytes(t,8,"WAVE"),this.writeUTFBytes(t,12,"fmt "),'
        't.setUint32(16,16,!0),t.setUint16(20,1,!0),t.setUint16(22,1,!0),'
        't.setUint32(24,this.sampleRate,!0),t.setUint32(28,2*this.sampleRate,!0),'
        't.setUint16(32,2,!0),t.setUint16(34,16,!0),'
        'this.writeUTFBytes(t,36,"data"),t.setUint32(40,c.length,!0);'
        'let l=Math.floor(c.length/2),n=44;'
        'for(let s=0;s<l;s++)t.setInt16(n,32767*c[2*s],!0),n+=2;',
    ),
    # 3b. 16 kHz default when no sample_rate arg is supplied.
    (
        'null===c?(this.context=new this.AudioContext,'
        'this.sampleRate=this.context.sampleRate):',
        'null===c?(this.context=new this.AudioContext({sampleRate:16e3}),'
        'this.sampleRate=16e3):',
    ),
    # 4. 30-second hard cap.
    (
        'l.leftchannel.push(new Float32Array(t)),'
        'l.rightchannel.push(new Float32Array(n)),l.recordingLength+=e}}',
        'l.leftchannel.push(new Float32Array(t)),'
        'l.rightchannel.push(new Float32Array(n)),l.recordingLength+=e;'
        'l.recording&&l.recordingLength>l.sampleRate*30&&l.stop()}}',
    ),
]


def patch_recorder() -> bool:
    """
    Apply the bundle patches if needed. Returns True when the bundle is
    (already) patched. Never raises.
    """
    try:
        import audio_recorder_streamlit as pkg
    except ImportError:
        return False

    try:
        build = os.path.join(os.path.dirname(pkg.__file__), "frontend", "build")
        manifest = os.path.join(build, "asset-manifest.json")
        if not os.path.exists(manifest):
            return False

        with open(manifest, "r", encoding="utf-8") as f:
            entries = json.load(f).get("files", {})

        # Patch every main JS bundle referenced by the manifest
        patched_any = False
        for key, rel in entries.items():
            if not key.endswith(".js") and "main" not in rel:
                continue
            if not rel.endswith(".js"):
                continue
            js_path = os.path.normpath(os.path.join(build, rel.lstrip("./")))
            if not os.path.isfile(js_path):
                continue

            with open(js_path, "r", encoding="utf-8") as f:
                content = f.read()

            if MARKER in content:
                patched_any = True
                continue

            changed = False
            for old, new in PATCHES:
                if old in content:
                    content = content.replace(old, new)
                    changed = True

            if changed:
                shutil.copyfile(js_path, js_path + ".bak")
                with open(js_path, "w", encoding="utf-8", newline="") as f:
                    f.write(content)
                patched_any = True

        return patched_any
    except Exception:
        # Any failure here must never block app startup.
        return False
