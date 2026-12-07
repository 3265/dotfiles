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


def render_items():
    items = list_items()
    if not items:
        return '<p class="empty">nothing here yet</p>'
    out = []
    for it in items:
        name = it["name"]
        q = urllib.parse.quote(name)
        when = datetime.datetime.fromtimestamp(it["mtime"]).strftime("%m-%d %H:%M")
        meta = f'<span class="meta">{when} · {human_size(it["size"])}</span>'
        delete = (f'<form method="post" action="/delete?name={q}" '
                  f'onsubmit="return confirm(\'delete {html.escape(name, quote=True)}?\')">'
                  f'<button class="del" type="submit">&#x1F5D1;&#xFE0F;</button></form>')
        text = read_text_preview(name) if name.startswith(TEXT_PREFIX) and name.endswith(".txt") else None
        if text is not None:
            out.append(
                f'<div class="item text"><div class="head">{meta}{delete}</div>'
                f'<pre>{html.escape(text)}</pre>'
                f'<button class="btn" onclick="copyText(this)">&#x1F4CB; copy</button></div>')
        else:
            out.append(
                f'<div class="item"><div class="head">{meta}{delete}</div>'
                f'<a class="file" href="/f/{q}" download>&#x2B07;&#xFE0F; {html.escape(name)}</a></div>')
    return "".join(out)


PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>share</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 100 100%22%3E%3Ctext y=%22.9em%22 font-size=%2290%22%3E%F0%9F%94%84%3C/text%3E%3C/svg%3E">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{font-family:monospace;background:#111;color:#eee;font-size:16px;margin:0 auto;padding:12px;max-width:900px;overflow-wrap:anywhere}
h1{margin:4px 0 12px}
a{color:#6cf}
.card{border:1px solid #444;border-radius:8px;padding:12px;margin-bottom:12px;background:#1a1a1a}
#dropzone.over{border-color:#6cf;background:#1d2630}
textarea{width:100%;box-sizing:border-box;min-height:70px;background:#111;color:#eee;border:1px solid #555;border-radius:4px;padding:8px;font-family:monospace;font-size:16px}
.btn,.del{background:#333;color:#eee;border:1px solid #555;border-radius:4px;padding:6px 12px;font-family:monospace;font-size:16px;cursor:pointer}
.btn:disabled{opacity:.4}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:8px}
input[type=file]{max-width:100%}
progress{width:100%}
#status{color:#aaa;font-size:13px;min-height:1em}
.item{border-bottom:1px solid #333;padding:10px 0}
.head{display:flex;justify-content:space-between;align-items:center}
.head form{margin:0}
.del{padding:2px 8px;background:none;border:none}
.meta{color:#888;font-size:13px}
.file{display:block;margin-top:4px;text-decoration:none}
pre{white-space:pre-wrap;background:#1a1a1a;border:1px solid #333;border-radius:4px;padding:8px;margin:6px 0;max-height:200px;overflow:auto}
.empty{color:#888}
</style></head><body>
<h1>&#x1F504; share</h1>
<div class="card" id="dropzone">
  <div>files: pick or drag here</div>
  <div class="row"><input type="file" id="files" multiple>
  <button class="btn" id="send-files" onclick="sendFiles()">send</button></div>
  <progress id="progress" value="0" max="1" hidden></progress>
  <div id="status"></div>
</div>
<div class="card">
  <textarea id="text" placeholder="text / URL"></textarea>
  <div class="row"><button class="btn" onclick="sendText()">send text</button></div>
</div>
<div id="items">__ITEMS__</div>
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
  copyToClipboard(btn.previousElementSibling.textContent);
  var o=btn.textContent;btn.textContent='copied!';setTimeout(function(){btn.textContent=o;},1200);
}
function fmt(n){return n<1048576?(n/1024).toFixed(0)+'KB':(n/1048576).toFixed(1)+'MB';}
var busy=false;
function upload(files){
  if(!files.length||busy)return;
  busy=true;
  var btn=document.getElementById('send-files'),bar=document.getElementById('progress'),st=document.getElementById('status');
  btn.disabled=true;bar.hidden=false;
  var i=0;
  (function next(){
    if(i>=files.length){busy=false;btn.disabled=false;bar.hidden=true;st.textContent='sent '+files.length+' file(s)';
      document.getElementById('files').value='';refresh();return;}
    var f=files[i],x=new XMLHttpRequest();
    x.open('POST','/upload?name='+encodeURIComponent(f.name));
    x.upload.onprogress=function(e){if(e.lengthComputable){bar.max=e.total;bar.value=e.loaded;
      st.textContent=(i+1)+'/'+files.length+' '+f.name+' — '+fmt(e.loaded)+' / '+fmt(e.total);}};
    x.onload=function(){if(x.status!==200){st.textContent='failed: '+f.name+' ('+x.responseText+')';busy=false;btn.disabled=false;return;}
      i++;next();};
    x.onerror=function(){st.textContent='network error: '+f.name;busy=false;btn.disabled=false;};
    x.send(f);
  })();
}
function sendFiles(){upload(document.getElementById('files').files);}
function sendText(){
  var ta=document.getElementById('text');if(!ta.value.trim())return;
  fetch('/text',{method:'POST',body:ta.value}).then(function(r){if(r.ok){ta.value='';refresh();}else r.text().then(alert);});
}
function refresh(){
  fetch('/items').then(function(r){return r.text();}).then(function(h){
    var el=document.getElementById('items');if(el.innerHTML!==h)el.innerHTML=h;});
}
var dz=document.getElementById('dropzone');
['dragenter','dragover'].forEach(function(t){dz.addEventListener(t,function(e){e.preventDefault();dz.classList.add('over');});});
['dragleave','drop'].forEach(function(t){dz.addEventListener(t,function(e){e.preventDefault();dz.classList.remove('over');});});
dz.addEventListener('drop',function(e){upload(e.dataTransfer.files);});
// pick up drops sent from other devices without a manual reload
setInterval(function(){if(!busy&&!document.hidden)refresh();},5000);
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
        else:
            self.send_body(404, "not found", "text/plain")

    def serve_file(self, name):
        p = os.path.join(SHARE_DIR, name) if name else None
        if not p or not os.path.isfile(p):
            self.send_body(404, "not found", "text/plain")
            return
        size = os.path.getsize(p)
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(p)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition",
                         f"attachment; filename*=UTF-8''{urllib.parse.quote(name)}")
        self.end_headers()
        with open(p, "rb") as f:
            while chunk := f.read(CHUNK):
                self.wfile.write(chunk)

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
