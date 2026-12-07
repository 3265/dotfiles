#!/usr/bin/env python3
"""LAN share: send files/text from any device, pick up from any other.

Everything lands in ~/Share on this PC - nothing leaves the network.
No auth (same as the other services here): reachable by anything on the
LAN/tailnet, so don't port-forward it.
"""
import datetime
import html
import json
import mimetypes
import os
import re
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 6004
SHARE_DIR = os.path.expanduser("~/Share")
MAX_UPLOAD_BYTES = 4 * 1024 ** 3  # 4GB
MAX_TEXT_BYTES = 1024 ** 2
CHUNK = 1024 * 1024
TEXT_PREFIX = "text-"


def safe_name(name):
    """Reduce a client-supplied name to a plain file name inside SHARE_DIR."""
    name = os.path.basename(name.replace("\\", "/")).strip()
    name = re.sub(r"[\x00-\x1f]", "", name)
    if not name or name in (".", "..") or name.startswith("."):
        return None
    return name[:200]


def unique_path(name):
    """~/Share/name, or name (2).ext etc. if taken - never overwrite an existing file."""
    base, ext = os.path.splitext(name)
    path = os.path.join(SHARE_DIR, name)
    n = 2
    while os.path.exists(path):
        path = os.path.join(SHARE_DIR, f"{base} ({n}){ext}")
        n += 1
    return path


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024


def list_items():
    try:
        names = [n for n in os.listdir(SHARE_DIR) if not n.startswith(".")]
    except OSError:
        return []
    items = []
    for n in names:
        p = os.path.join(SHARE_DIR, n)
        if not os.path.isfile(p):
            continue
        st = os.stat(p)
        items.append({"name": n, "size": st.st_size, "mtime": st.st_mtime})
    items.sort(key=lambda i: i["mtime"], reverse=True)
    return items


def read_text_preview(name):
    try:
        with open(os.path.join(SHARE_DIR, name), encoding="utf-8") as f:
            return f.read(MAX_TEXT_BYTES)
    except (OSError, UnicodeDecodeError):
        return None


THUMB_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}  # no .svg: it can carry script
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".m4v"}
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac"}
INLINE_EXTS = THUMB_EXTS | VIDEO_EXTS | AUDIO_EXTS
# Python maps .wav to audio/x-wav; Safari is happier with the standard type
mimetypes.add_type("audio/wav", ".wav")
NEW_SECONDS = 120


def kind_icon(name):
    ext = os.path.splitext(name)[1].lower()
    mime = mimetypes.guess_type(name)[0] or ""
    if mime.startswith("image/"):
        return "&#x1F5BC;&#xFE0F;"
    if mime.startswith("video/"):
        return "&#x1F3AC;"
    if mime.startswith("audio/"):
        return "&#x1F3B5;"
    if ext in (".zip", ".tar", ".gz", ".7z", ".rar", ".xz"):
        return "&#x1F4E6;"
    if ext == ".pdf":
        return "&#x1F4D5;"
    return "&#x1F4C4;"


def render_items():
    items = list_items()
    if not items:
        return '<p class="empty">nothing shared yet</p>'
    now = datetime.datetime.now().timestamp()
    out = [f'<div class="list-head">shared <span class="count">{len(items)}</span></div>']
    for it in items:
        name = it["name"]
        q = urllib.parse.quote(name)
        when = datetime.datetime.fromtimestamp(it["mtime"]).strftime("%m-%d %H:%M")
        new = " new" if now - it["mtime"] < NEW_SECONDS else ""
        delete = (f'<form method="post" action="/delete?name={q}" '
                  f'onsubmit="return confirm(\'delete {html.escape(name, quote=True)}?\')">'
                  f'<button class="icon-btn" type="submit" title="delete">&#x1F5D1;&#xFE0F;</button></form>')
        text = read_text_preview(name) if name.startswith(TEXT_PREFIX) and name.endswith(".txt") else None
        if text is not None:
            out.append(
                f'<div class="item{new}"><div class="kind">&#x1F4DD;</div>'
                f'<div class="body"><pre>{html.escape(text)}</pre>'
                f'<div class="meta">{when} · text</div></div>'
                f'<div class="actions"><button class="icon-btn" onclick="copyText(this)" title="copy">&#x1F4CB;</button>'
                f'{delete}</div></div>')
            continue
        ext = os.path.splitext(name)[1].lower()
        player = ""
        if ext in THUMB_EXTS:
            kind = f'<img class="thumb" src="/t/{q}" loading="lazy" alt="" onclick="openImage(this.src)">'
        elif ext in VIDEO_EXTS:
            kind = (f'<button class="kind play" onclick="openVideo(\'/t/{q}\')" title="play">'
                    f'&#x25B6;&#xFE0F;</button>')
        else:
            kind = f'<div class="kind">{kind_icon(name)}</div>'
        if ext in AUDIO_EXTS:
            player = f'<audio class="audio" src="/t/{q}" controls preload="none"></audio>'


        out.append(
            f'<div class="item{new}">{kind}'
            f'<div class="body"><a class="name" href="/f/{q}" download>{html.escape(name)}</a>'
            f'<div class="meta">{when} · {human_size(it["size"])}</div>{player}</div>'
            f'<div class="actions"><a class="icon-btn" href="/f/{q}" download title="download">&#x2B07;&#xFE0F;</a>'
            f'{delete}</div></div>')
    return "".join(out)


PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>share</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 100 100%22%3E%3Ctext y=%22.9em%22 font-size=%2290%22%3E%F0%9F%94%84%3C/text%3E%3C/svg%3E">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
html{background:#111;border-top:4px solid #3fb950}
body{font-family:monospace;background:#111;color:#eee;font-size:16px;margin:0 auto;padding:8px;max-width:900px;overflow-wrap:anywhere}
a{color:#6cf}
#dropzone{display:block;border:2px dashed #555;border-radius:12px;padding:26px 12px;text-align:center;cursor:pointer;background:#161616;margin-bottom:12px;transition:border-color .15s,background .15s}
#dropzone:hover,#dropzone.over{border-color:#6cf;background:#1d2630}
#dropzone.busy{cursor:default;border-style:solid}
#dropzone .big{font-size:40px;line-height:1}
#dropzone .label{margin-top:8px;font-weight:bold}
#dropzone .sub{color:#888;font-size:13px;margin-top:4px}
#dropzone progress{width:100%;margin-top:12px}
#status{color:#aaa;font-size:13px;margin-top:6px;min-height:1em}
.text-card{display:flex;gap:8px;align-items:flex-end;margin-bottom:20px}
textarea{flex:1;box-sizing:border-box;min-height:46px;height:46px;resize:vertical;background:#1a1a1a;color:#eee;border:1px solid #555;border-radius:8px;padding:10px 12px;font-family:monospace;font-size:16px;line-height:24px;display:block}
.btn{background:#1d4f73;color:#eee;border:1px solid #3a7fb0;border-radius:8px;box-sizing:border-box;height:46px;padding:0 18px;font-family:monospace;font-size:16px;line-height:24px;cursor:pointer;white-space:nowrap}
.list-head{color:#888;font-size:13px;margin-bottom:6px}
.count{background:#333;border-radius:10px;padding:0 7px;color:#ccc}
.item{display:flex;gap:12px;align-items:center;border:1px solid #333;border-radius:10px;background:#1a1a1a;padding:10px;margin-bottom:8px}
.item.new{border-color:#3a7fb0}
.kind{font-size:28px;width:44px;text-align:center;flex:none}
.thumb{width:44px;height:44px;object-fit:cover;border-radius:6px;flex:none;cursor:zoom-in}
.play{background:#222;border:1px solid #444;border-radius:8px;height:44px;cursor:pointer;font-size:22px;padding:0}
.play:hover{background:#2a2a2a}
.audio{display:block;width:100%;max-width:360px;height:36px;margin-top:6px}
#viewer{display:none;position:fixed;inset:0;background:rgba(0,0,0,.9);z-index:20;align-items:center;justify-content:center}
#viewer.open{display:flex}
#viewer video,#viewer img{max-width:96vw;max-height:92vh}
#viewer .close{position:fixed;top:8px;right:12px;font-size:28px;color:#eee;background:none;border:none;cursor:pointer}
.body{flex:1;min-width:0}
.name{color:#eee;text-decoration:none;font-weight:bold}
.meta{color:#888;font-size:12px;margin-top:3px}
pre{white-space:pre-wrap;margin:0;max-height:160px;overflow:auto;font-family:monospace;font-size:15px}
.actions{display:flex;gap:2px;flex:none;align-items:center}
.actions form{margin:0}
.icon-btn{display:inline-block;background:none;border:none;border-radius:6px;font-size:20px;padding:6px 8px;cursor:pointer;text-decoration:none;line-height:1}
.icon-btn:hover{background:#2a2a2a}
.empty{color:#888;text-align:center;margin-top:24px}
</style></head><body>
<h1><a href="/" style="text-decoration:none">&#x1F504;</a> share</h1>
<label id="dropzone">
  <input type="file" id="files" multiple hidden>
  <div class="big">&#x1F4E4;</div>
  <div class="label" id="dz-label">tap to choose files</div>
  <div class="sub" id="dz-sub">or drag &amp; drop here &mdash; sends right away</div>
  <progress id="progress" value="0" max="1" hidden></progress>
  <div id="status"></div>
</label>
<div class="text-card">
  <textarea id="text" placeholder="text / URL"></textarea>
  <button class="btn" onclick="sendText()">send</button>
</div>
<div id="items">__ITEMS__</div>
<div id="viewer" onclick="if(event.target===this)closeViewer()"><button class="close" onclick="closeViewer()">&#x2715;</button><div id="viewer-body"></div></div>
<script>
// execCommand instead of navigator.clipboard: the latter needs HTTPS,
// and this is served over plain HTTP on the LAN.
function copyToClipboard(t){
  var ta=document.createElement('textarea');ta.value=t;ta.style.position='fixed';ta.style.opacity='0';
  document.body.appendChild(ta);ta.focus();ta.select();
  try{document.execCommand('copy');}catch(e){}
  document.body.removeChild(ta);
}
function copyText(btn){
  copyToClipboard(btn.closest('.item').querySelector('pre').textContent);
  var o=btn.innerHTML;btn.textContent='\\u2705';setTimeout(function(){btn.innerHTML=o;},1200);
}
function openVideo(src){
  var v=document.createElement('video');v.src=src;v.controls=true;v.autoplay=true;v.playsInline=true;
  showViewer(v);
}
function openImage(src){var i=document.createElement('img');i.src=src;showViewer(i);}
function showViewer(el){var b=document.getElementById('viewer-body');b.innerHTML='';b.appendChild(el);
  document.getElementById('viewer').classList.add('open');}
function closeViewer(){document.getElementById('viewer-body').innerHTML='';document.getElementById('viewer').classList.remove('open');}
document.addEventListener('keydown',function(e){if(e.key==='Escape')closeViewer();});
// don't swap the list under a playing <audio>
function playing(){return Array.prototype.some.call(document.querySelectorAll('#items audio'),function(a){return !a.paused;});}
function fmt(n){return n<1048576?(n/1024).toFixed(0)+'KB':(n/1048576).toFixed(1)+'MB';}
var busy=false;
var dz=document.getElementById('dropzone'),input=document.getElementById('files');
function setBusy(b){busy=b;dz.classList.toggle('busy',b);input.disabled=b;
  document.getElementById('progress').hidden=!b;
  document.getElementById('dz-label').textContent=b?'sending...':'tap to choose files';}
function upload(files){
  if(!files.length||busy)return;
  files=Array.prototype.slice.call(files);
  setBusy(true);
  var bar=document.getElementById('progress'),st=document.getElementById('status');
  var i=0;
  (function next(){
    if(i>=files.length){setBusy(false);st.textContent='\\u2705 sent '+files.length+' file(s)';
      input.value='';refresh();setTimeout(function(){if(!busy)st.textContent='';},3000);return;}
    var f=files[i],x=new XMLHttpRequest();
    x.open('POST','/upload?name='+encodeURIComponent(f.name));
    x.upload.onprogress=function(e){if(e.lengthComputable){bar.max=e.total;bar.value=e.loaded;
      st.textContent=(i+1)+'/'+files.length+' '+f.name+' \\u2014 '+fmt(e.loaded)+' / '+fmt(e.total);}};
    x.onload=function(){if(x.status!==200){st.textContent='\\u274C failed: '+f.name+' ('+x.responseText+')';setBusy(false);return;}
      i++;next();};
    x.onerror=function(){st.textContent='\\u274C network error: '+f.name;setBusy(false);};
    x.send(f);
  })();
}
input.addEventListener('change',function(){upload(input.files);});
function sendText(){
  var ta=document.getElementById('text');if(!ta.value.trim())return;
  fetch('/text',{method:'POST',body:ta.value}).then(function(r){if(r.ok){ta.value='';refresh();}else r.text().then(alert);});
}
document.getElementById('text').addEventListener('keydown',function(e){
  if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();sendText();}});
function refresh(){
  fetch('/items').then(function(r){return r.text();}).then(function(h){
    var el=document.getElementById('items');if(el.innerHTML!==h)el.innerHTML=h;});
}
['dragenter','dragover'].forEach(function(t){dz.addEventListener(t,function(e){e.preventDefault();if(!busy)dz.classList.add('over');});});
['dragleave','drop'].forEach(function(t){dz.addEventListener(t,function(e){e.preventDefault();dz.classList.remove('over');});});
dz.addEventListener('drop',function(e){upload(e.dataTransfer.files);});
// pick up items shared from other devices without a manual reload
setInterval(function(){if(!busy&&!document.hidden&&!playing())refresh();},5000);
</script>
</body></html>
"""


class Handler(BaseHTTPRequestHandler):
    def send_body(self, code, body, ctype="text/html; charset=utf-8"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def redirect_home(self):
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def query_name(self):
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        return safe_name(qs.get("name", [""])[0])

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/":
            self.send_body(200, PAGE.replace("__ITEMS__", render_items()))
        elif path == "/items":
            self.send_body(200, render_items())
        elif path.startswith("/f/"):
            self.serve_file(safe_name(urllib.parse.unquote(path[3:])))
        elif path.startswith("/t/"):
            name = safe_name(urllib.parse.unquote(path[3:]))
            if name and os.path.splitext(name)[1].lower() in INLINE_EXTS:
                self.serve_file(name, inline=True)
            else:
                self.send_body(404, "not found", "text/plain")
        else:
            self.send_body(404, "not found", "text/plain")

    def serve_file(self, name, inline=False):
        p = os.path.join(SHARE_DIR, name) if name else None
        if not p or not os.path.isfile(p):
            self.send_body(404, "not found", "text/plain")
            return
        size = os.path.getsize(p)
        start, end = 0, size - 1
        # <video>/<audio> need Range/206 to seek (and Safari to play at all)
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
        if m and size and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            else:
                start = max(size - int(m.group(2)), 0)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(p)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        disposition = "inline" if inline else "attachment"
        self.send_header("Content-Disposition",
                         f"{disposition}; filename*=UTF-8''{urllib.parse.quote(name)}")
        self.end_headers()
        try:
            with open(p, "rb") as f:
                f.seek(start)
                remaining = end - start + 1
                while remaining > 0 and (chunk := f.read(min(CHUNK, remaining))):
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass  # player seeked or closed mid-stream

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        os.makedirs(SHARE_DIR, exist_ok=True)
        length = int(self.headers.get("Content-Length") or 0)
        if path == "/upload":
            self.handle_upload(length)
        elif path == "/text":
            if length > MAX_TEXT_BYTES:
                self.send_body(413, "text too large", "text/plain")
                return
            text = self.rfile.read(length).decode("utf-8", "replace")
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            with open(unique_path(f"{TEXT_PREFIX}{stamp}.txt"), "w", encoding="utf-8") as f:
                f.write(text)
            self.send_body(200, "ok", "text/plain")
        elif path == "/delete":
            name = self.query_name()
            p = os.path.join(SHARE_DIR, name) if name else None
            if p and os.path.isfile(p):
                os.remove(p)
            self.redirect_home()
        else:
            self.send_body(404, "not found", "text/plain")

    def handle_upload(self, length):
        """Stream the raw body to a hidden temp file, then rename into place."""
        name = self.query_name()
        if not name:
            self.send_body(400, "bad file name", "text/plain")
            return
        if length > MAX_UPLOAD_BYTES:
            self.send_body(413, "file too large (max 4GB)", "text/plain")
            return
        tmp = os.path.join(SHARE_DIR, f".{name}.uploading")
        try:
            remaining = length
            with open(tmp, "wb") as f:
                while remaining > 0:
                    chunk = self.rfile.read(min(CHUNK, remaining))
                    if not chunk:
                        raise OSError("connection closed mid-upload")
                    f.write(chunk)
                    remaining -= len(chunk)
            os.replace(tmp, unique_path(name))
        except OSError as e:
            try:
                os.remove(tmp)
            except OSError:
                pass
            self.send_body(500, f"upload failed: {e}", "text/plain")
            return
        self.send_body(200, "ok", "text/plain")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    os.makedirs(SHARE_DIR, exist_ok=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
