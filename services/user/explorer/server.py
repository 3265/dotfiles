#!/usr/bin/env python3
import ast
import csv
import datetime
import html
import io
import json
import mimetypes
import os
import re
import subprocess
import time
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 6003
MAX_UPLOAD_BYTES = 1024 ** 3  # 1GB

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".m4v"}
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac"}
# Python maps .wav to audio/x-wav; Safari is happier with the standard type
mimetypes.add_type("audio/wav", ".wav")

# Extension -> pandoc/skylighting language name, for viewing non-.md text
# files with the same syntax highlighting as code blocks inside a .md file.
# Unlisted extensions just render as plain (unhighlighted) text.
LANG_BY_EXT = {
    ".py": "python", ".sh": "bash", ".bash": "bash", ".fish": "fish",
    ".js": "javascript", ".ts": "typescript", ".json": "json",
    ".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".html": "html",
    ".css": "css", ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp",
    ".rs": "rust", ".go": "go", ".rb": "ruby", ".java": "java",
    ".sql": "sql", ".xml": "xml", ".ini": "ini", ".conf": "ini",
    ".kdl": "", ".txt": "",
}

# Registered browse roots: {name: absolute path}, persisted to disk so new
# roots survive a service restart. Registered from the top page's form
# rather than hardcoded, since this is meant to serve more than one project.
# ~/.local/state (XDG_STATE_HOME), not ~/.config - this is app-managed
# state generated through the web UI, not hand-edited configuration.
CONFIG_DIR = os.path.expanduser("~/.local/state/pandoc-md-explorer")
ROOTS_FILE = os.path.join(CONFIG_DIR, "roots.json")
AUDIT_FILE = os.path.join(CONFIG_DIR, "audit.jsonl")
AUDIT_MAX_SHOWN = 500


def log_audit(action, root_name, rel):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    entry = {"time": datetime.datetime.now().isoformat(timespec="seconds"),
             "action": action, "root": root_name, "path": rel}
    with open(AUDIT_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def load_audit():
    try:
        with open(AUDIT_FILE, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return []
    entries = []
    for line in lines[-AUDIT_MAX_SHOWN:]:
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    entries.reverse()
    return entries

# The only pandoc feature this needs is markdown->HTML + syntax highlighting;
# bundling linked .md files is simple enough to do ourselves (see
# bundle()/LINK_RE below) and keeps the source files in plain, portable
# markdown link syntax instead of a pandoc-only directive.
PANDOC = "/usr/bin/pandoc"

# Just the syntax-highlighting slice of `pandoc -s --highlight-style=breezedark`'s
# generated CSS (the sourceCode/span rules) - the rest of the page styling is ours.
HIGHLIGHT_CSS = """
pre > code.sourceCode { white-space: pre; position: relative; }
pre > code.sourceCode > span { line-height: 1.25; }
pre > code.sourceCode > span:empty { height: 1.2em; }
.sourceCode { overflow: visible; background-color: transparent; }
code.sourceCode > span { color: inherit; text-decoration: inherit; }
div.sourceCode { margin: 1em 0; }
pre.sourceCode { margin: 0; }
div.sourceCode { color: #cfcfc2; background-color: #232629; }
code span { color: #cfcfc2; }
code span.al { color: #95da4c; background-color: #4d1f24; font-weight: bold; }
code span.an { color: #3f8058; }
code span.at { color: #2980b9; }
code span.bn { color: #f67400; }
code span.bu { color: #7f8c8d; }
code span.cf { color: #fdbc4b; font-weight: bold; }
code span.ch { color: #3daee9; }
code span.cn { color: #27aeae; font-weight: bold; }
code span.co { color: #7a7c7d; }
code span.cv { color: #7f8c8d; }
code span.do { color: #a43340; }
code span.dt { color: #2980b9; }
code span.dv { color: #f67400; }
code span.er { color: #da4453; text-decoration: underline; }
code span.ex { color: #0099ff; font-weight: bold; }
code span.fl { color: #f67400; }
code span.fu { color: #8e44ad; }
code span.im { color: #27ae60; }
code span.in { color: #c45b00; }
code span.kw { color: #cfcfc2; font-weight: bold; }
code span.op { color: #cfcfc2; }
code span.ot { color: #27ae60; }
code span.pp { color: #27ae60; }
code span.re { color: #2980b9; background-color: #153042; }
code span.sc { color: #3daee9; }
code span.ss { color: #da4453; }
code span.st { color: #f44f4f; }
code span.va { color: #27aeae; }
code span.vs { color: #da4453; }
code span.wa { color: #da4453; }
"""

# execCommand('copy') instead of navigator.clipboard - the latter needs a
# secure context (HTTPS or localhost), which a plain-HTTP LAN IP is not.
COPY_JS = """
function copyToClipboard(text){
  var ta=document.createElement('textarea');
  ta.value=text;
  ta.style.position='fixed';
  ta.style.opacity='0';
  document.body.appendChild(ta);
  ta.focus();ta.select();
  try{document.execCommand('copy');}catch(e){}
  document.body.removeChild(ta);
}
function setAllChecked(checked){
  var boxes=document.getElementById('export-form').querySelectorAll('input[type=checkbox]');
  Array.prototype.forEach.call(boxes,function(c){c.checked=checked;});
  updateExportTotal();
}
function formatSize(n){
  if(n<1024)return n+'B';
  if(n<1024*1024)return (n/1024).toFixed(1)+'KB';
  return (n/1024/1024).toFixed(1)+'MB';
}
function updateExportTotal(){
  var form=document.getElementById('export-form');
  var bytes=parseInt(form.dataset.baseBytes,10)||0;
  var boxes=form.querySelectorAll('input[type=checkbox]:checked');
  if(form.dataset.sizeOnly==='1'){
    Array.prototype.forEach.call(boxes,function(c){bytes+=parseInt(c.dataset.bytes,10)||0;});
    document.getElementById('export-total').textContent='total: '+formatSize(bytes);
    return;
  }
  var lines=parseInt(form.dataset.baseLines,10)||0;
  var chars=parseInt(form.dataset.baseChars,10)||0;
  Array.prototype.forEach.call(boxes,function(c){
    lines+=parseInt(c.dataset.lines,10)||0;
    chars+=parseInt(c.dataset.chars,10)||0;
    bytes+=parseInt(c.dataset.bytes,10)||0;
  });
  document.getElementById('export-total').textContent=
    'total: '+lines+' lines, '+chars+' chars, '+formatSize(bytes);
}
function collectIncluded(formId){
  var boxes=document.getElementById(formId).querySelectorAll('input[type=checkbox]:checked');
  return Array.prototype.map.call(boxes,function(c){return encodeURIComponent(c.value);}).join(',');
}
function exportCopy(url,formId,btn){
  fetch(url+'?include='+collectIncluded(formId)+'&action=copy').then(function(r){return r.text();}).then(function(t){
    copyToClipboard(t);
    var orig=btn.textContent;
    btn.textContent='copied!';
    setTimeout(function(){btn.textContent=orig;},1200);
  });
}
function copyRaw(url,btn){
  fetch(url+'?action=copy').then(function(r){return r.text();}).then(function(t){
    copyToClipboard(t);
    var orig=btn.textContent;
    btn.textContent='copied!';
    setTimeout(function(){btn.textContent=orig;},1200);
  });
}
function exportDownload(url,formId,filename,extraQuery){
  var a=document.createElement('a');
  a.href=url+'?include='+collectIncluded(formId)+(extraQuery||'');
  a.download=filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
}
function copyPath(btn){
  copyToClipboard(btn.dataset.path);
  var orig=btn.textContent;
  btn.textContent='copied!';
  setTimeout(function(){btn.textContent=orig;closeAllRowMenus();},800);
}
// A file can be opened from its folder listing or from search results;
// "back" should return to whichever it was, not always the parent folder.
function goBack(e){
  if(document.referrer.indexOf(location.origin+'/')===0&&history.length>1){e.preventDefault();history.back();return false;}
  return true;
}
function toggleRowMenu(btn,e){
  e.stopPropagation();
  var menu=btn.nextElementSibling;
  var open=menu.classList.contains('open');
  closeAllRowMenus();
  if(!open)menu.classList.add('open');
}
function closeAllRowMenus(){
  document.querySelectorAll('.row-menu.open').forEach(function(m){m.classList.remove('open');});
}
document.addEventListener('click',closeAllRowMenus);
function closeMtimePopup(){
  var old=document.querySelector('.mtime-popup');
  if(old)old.remove();
}
document.addEventListener('click',closeMtimePopup);
function showFullTime(span,e){
  e.stopPropagation();
  if(!span.dataset.full)return;
  closeMtimePopup();
  var rect=span.getBoundingClientRect();
  var pop=document.createElement('div');
  pop.className='mtime-popup';
  pop.textContent=span.dataset.full;
  document.body.appendChild(pop);
  var left=Math.min(rect.left,window.innerWidth-pop.offsetWidth-8);
  pop.style.left=Math.max(left,8)+'px';
  pop.style.top=(rect.bottom+4)+'px';
}
function sortKey(row,col){
  var cell=row.cells[col];
  if(col===3){
    var span=cell.querySelector('.mtime');
    return span?span.dataset.full:'';
  }
  if(col===2)return parseFloat(cell.textContent)||0;
  return cell.textContent.trim().toLowerCase();
}
function applySort(table,col,dir){
  var tbody=table.tBodies[0];
  var rows=Array.prototype.slice.call(tbody.rows);
  var pin=rows.filter(function(r){return r.classList.contains('pin');});
  var rest=rows.filter(function(r){return !r.classList.contains('pin');});
  rest.sort(function(a,b){
    var ka=sortKey(a,col),kb=sortKey(b,col);
    if(ka<kb)return dir==='asc'?-1:1;
    if(ka>kb)return dir==='asc'?1:-1;
    return 0;
  });
  pin.concat(rest).forEach(function(r){tbody.appendChild(r);});
  var arrows=table.querySelectorAll('th .sort-arrow');
  Array.prototype.forEach.call(arrows,function(s){s.textContent='';});
  arrows[col].textContent=dir==='asc'?' ↑':' ↓';
}
function sortTable(col){
  var table=document.getElementById('listing-table');
  if(!table)return;
  var saved=null;
  try{saved=JSON.parse(localStorage.getItem('explorer-sort')||'null');}catch(e){}
  var dir=(saved&&saved.col===col&&saved.dir==='asc')?'desc':'asc';
  try{localStorage.setItem('explorer-sort',JSON.stringify({col:col,dir:dir}));}catch(e){}
  applySort(table,col,dir);
}
function initSort(){
  var table=document.getElementById('listing-table');
  if(!table)return;
  var saved=null;
  try{saved=JSON.parse(localStorage.getItem('explorer-sort')||'null');}catch(e){}
  if(saved)applySort(table,saved.col,saved.dir);
}
window.addEventListener('DOMContentLoaded',initSort);
function showUploadModal(){
  var m=document.getElementById('upload-modal');
  if(m)m.classList.add('open');
  var input=document.getElementById('upload-input');
  if(input)input.value='';
  updateUploadFileList();
}
function hideUploadModal(){
  var m=document.getElementById('upload-modal');
  if(m)m.classList.remove('open');
}
function updateUploadFileList(){
  var input=document.getElementById('upload-input');
  var list=document.getElementById('upload-filelist');
  if(!input||!list)return;
  list.innerHTML='';
  for(var i=0;i<input.files.length;i++){
    var li=document.createElement('li');
    li.textContent=input.files[i].name;
    list.appendChild(li);
  }
}
function validateUploadFiles(form){
  var input=form.querySelector('#upload-input');
  if(input&&input.files.length>10){
    alert('up to 10 files at a time (selected: '+input.files.length+')');
    return false;
  }
  return true;
}
// Sends each selected file as its own raw request body (not one big
// multipart form submit) so the server can stream it straight to disk,
// and so upload.onprogress can drive a progress bar instead of the page
// sitting frozen until the whole body has gone out.
function startUpload(form){
  if(!validateUploadFiles(form))return false;
  var files=Array.prototype.slice.call(form.querySelector('#upload-input').files);
  var url=form.getAttribute('data-raw-url');
  var bar=document.getElementById('upload-progress');
  var status=document.getElementById('upload-status');
  var btns=form.querySelectorAll('button');
  for(var b=0;b<btns.length;b++)btns[b].disabled=true;
  bar.style.display='block';
  var total=files.reduce(function(s,f){return s+f.size;},0)||1;
  var doneBytes=0;
  function fmt(n){return n<1048576?(n/1024).toFixed(0)+'KB':(n/1048576).toFixed(1)+'MB';}
  function next(i){
    if(i>=files.length){location.reload();return;}
    var f=files[i];
    var xhr=new XMLHttpRequest();
    xhr.open('POST',url+'?name='+encodeURIComponent(f.name));
    xhr.upload.onprogress=function(e){
      var sent=doneBytes+e.loaded;
      bar.value=sent/total*100;
      status.textContent=(i+1)+'/'+files.length+' '+f.name+' — '+fmt(sent)+' / '+fmt(total);
    };
    xhr.onload=function(){
      if(xhr.status!==200){
        alert('upload failed: '+f.name+' ('+xhr.status+' '+xhr.responseText+')');
        location.reload();return;
      }
      doneBytes+=f.size;next(i+1);
    };
    xhr.onerror=function(){alert('upload failed: '+f.name+' (network error)');location.reload();};
    xhr.send(f);
  }
  next(0);
  return false;
}
function showNewFileModal(){
  var m=document.getElementById('newfile-modal');
  if(m)m.classList.add('open');
  var input=document.getElementById('newfile-input');
  if(input){input.value='';input.focus();}
}
function hideNewFileModal(){
  var m=document.getElementById('newfile-modal');
  if(m)m.classList.remove('open');
}
function showNewFolderModal(){
  var m=document.getElementById('newfolder-modal');
  if(m)m.classList.add('open');
  var input=document.getElementById('newfolder-input');
  if(input){input.value='';input.focus();}
}
function hideNewFolderModal(){
  var m=document.getElementById('newfolder-modal');
  if(m)m.classList.remove('open');
}
function showRenameModal(root,quotedRel,name){
  var form=document.getElementById('rename-form');
  var input=document.getElementById('rename-input');
  form.action='/rename/'+root+'/'+quotedRel;
  input.value=name;
  updateRenameSubmit();
  document.getElementById('rename-modal').classList.add('open');
  input.focus();
  input.select();
}
function hideRenameModal(){
  var m=document.getElementById('rename-modal');
  if(m)m.classList.remove('open');
}
function updateRenameSubmit(){
  var input=document.getElementById('rename-input');
  var btn=document.getElementById('rename-submit');
  if(input&&btn)btn.disabled=!input.value.trim();
}
function openImagePopup(src){
  document.getElementById('image-modal-img').src=src;
  document.getElementById('image-modal').classList.add('open');
}
function closeImagePopup(){
  document.getElementById('image-modal').classList.remove('open');
}
function openVideoPopup(src){
  var video=document.getElementById('video-modal-video');
  video.src=src;
  document.getElementById('video-modal').classList.add('open');
  video.play();
}
function closeVideoPopup(){
  var video=document.getElementById('video-modal-video');
  video.pause();
  video.removeAttribute('src');
  video.load();
  document.getElementById('video-modal').classList.remove('open');
}
function bindDocImages(){
  document.querySelectorAll('.doc img').forEach(function(img){
    img.onclick=function(){openImagePopup(img.src);};
  });
}
window.addEventListener('DOMContentLoaded',bindDocImages);
var suggestTimer=null;
function hideSuggestions(){
  var list=document.getElementById('path-suggestions');
  if(list){list.innerHTML='';list.style.display='none';}
}
function suggestPaths(input){
  clearTimeout(suggestTimer);
  suggestTimer=setTimeout(function(){
    fetch('/roots/suggest?q='+encodeURIComponent(input.value)).then(function(r){return r.json();}).then(function(paths){
      var list=document.getElementById('path-suggestions');
      if(!list)return;
      list.innerHTML='';
      if(!paths.length){list.style.display='none';return;}
      paths.forEach(function(p){
        var item=document.createElement('div');
        item.textContent=p;
        item.onmousedown=function(){input.value=p;hideSuggestions();};
        list.appendChild(item);
      });
      list.style.display='block';
    });
  },200);
}
function appendExportRow(path,size){
  var table=document.getElementById('export-table');
  if(!table)return;
  var tr=document.createElement('tr');
  var tdCheck=document.createElement('td');
  var cb=document.createElement('input');
  cb.type='checkbox';cb.checked=true;cb.value=path;cb.dataset.bytes=size;
  cb.onchange=updateExportTotal;
  tdCheck.appendChild(cb);
  var tdName=document.createElement('td');tdName.textContent=path;
  var tdSize=document.createElement('td');tdSize.textContent=formatSize(size);
  tr.appendChild(tdCheck);tr.appendChild(tdName);tr.appendChild(tdSize);
  table.appendChild(tr);
}
function loadExportDir(root,rel){
  var progress=document.getElementById('export-progress');
  fetch('/export-list/'+root+'/'+rel).then(function(r){return r.json();}).then(function(files){
    if(!files.length){
      if(progress)progress.textContent='(no files)';
      updateExportTotal();
      return;
    }
    var i=0,batchSize=30;
    function next(){
      if(i>=files.length){
        if(progress)progress.textContent=files.length+' files';
        updateExportTotal();
        return;
      }
      var batch=files.slice(i,i+batchSize);
      i+=batchSize;
      if(progress)progress.textContent='loading... ('+i+'/'+files.length+')';
      fetch('/export-meta/'+root+'?files='+batch.map(encodeURIComponent).join(',')).then(function(r){return r.json();}).then(function(metas){
        metas.forEach(function(m){appendExportRow(m.path,m.size);});
        updateExportTotal();
        next();
      });
    }
    next();
  });
}
"""

PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>{title}</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 100 100%22%3E%3Ctext y=%22.9em%22 font-size=%2290%22%3E%F0%9F%93%81%3C/text%3E%3C/svg%3E">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>html{{background:#111;border-top:4px solid #3fb950}}
body{{font-family:monospace;background:#111;color:#eee;font-size:16px;margin:0 auto;max-width:900px;padding:8px;overflow-wrap:anywhere}}
table{{border-collapse:collapse;width:100%}}
td,th{{padding:8px 10px;border-bottom:1px solid #333;text-align:left;word-break:break-all}}
#listing-table th{{cursor:pointer;white-space:nowrap}}
#listing-table th:last-child,#listing-table td:last-child{{width:1%;white-space:nowrap;cursor:default}}
#listing-table td{{padding-bottom:12px}}
#audit-table td.a-time,#audit-table td.a-action,#audit-table td.a-root{{white-space:nowrap;width:1%}}
#audit-table td.a-action{{color:#e8b339}}
@media (max-width:600px){{#audit-table tr:first-child{{display:none}}#audit-table tr{{display:block;border-bottom:1px solid #333;padding:8px 0}}#audit-table td{{display:inline;border:0;padding:0 8px 0 0;width:auto}}#audit-table td.a-time{{color:#888;font-size:13px}}#audit-table td.a-path{{display:block;padding-top:4px}}}}
.sort-arrow{{color:#6cf}}
a{{color:#6cf}}
.file-link{{color:#eee;text-decoration:none}}
.file-link small{{text-decoration:none}}
.md-link{{color:#9cdb8f}}
.md-marker{{color:#777;font-family:monospace}}
.preview-box{{display:block;border:1px solid #444;border-radius:4px;background:#1a1a1a;padding:4px 8px}}
a.dir-link{{color:#6cf;font-weight:bold;text-decoration:none}}
.unopenable{{color:#666}}
mark{{background:#e8b339;color:#111;padding:0 2px;border-radius:2px}}
.badge{{background:#234;color:#8ab4d8;border-radius:10px;padding:1px 8px;font-size:11px;margin-left:4px;vertical-align:middle}}
.mtime{{cursor:pointer;border-bottom:1px dotted #666;white-space:nowrap}}
.mtime-popup{{position:fixed;background:#222;border:1px solid #555;border-radius:4px;padding:4px 8px;font-size:13px;z-index:100;white-space:nowrap}}
input[type=text]{{background:#1a1a1a;color:#eee;border:1px solid #555;border-radius:4px;padding:6px 8px;font-family:monospace;box-sizing:border-box}}
.add-root{{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px}}
.path-input-wrap{{position:relative;flex:1;min-width:200px}}
.path-input-wrap input{{width:100%;box-sizing:border-box}}
.suggest-list{{display:none;position:absolute;top:100%;left:0;right:0;background:#1a1a1a;
border:1px solid #444;border-radius:4px;max-height:200px;overflow-y:auto;z-index:50}}
.suggest-list div{{padding:6px 10px;cursor:pointer;word-break:break-all}}
.suggest-list div:hover{{background:#333}}
.upload-form{{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}}
.rename-form{{display:flex;flex-direction:column;gap:8px;margin-top:8px}}
.rename-form input{{width:100%}}
.rename-form-buttons{{display:flex;gap:8px;justify-content:flex-end}}
.upload-form input[type=file]{{max-width:100%}}
#upload-filelist{{width:100%;margin:0;padding:0 0 0 18px;max-height:120px;overflow-y:auto;font-size:13px;color:#aaa}}
#upload-filelist:empty{{display:none}}
#upload-filelist li{{word-break:break-all}}
.modal-overlay{{display:none;position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:200;align-items:center;justify-content:center}}
.modal-overlay.open{{display:flex}}
.modal-box{{box-sizing:border-box;background:#1a1a1a;border:1px solid #444;border-radius:8px;padding:20px;max-width:90%;width:320px}}
#image-modal img{{max-width:95vw;max-height:95vh;object-fit:contain}}
#video-modal video{{max-width:95vw;max-height:95vh}}
.doc img{{cursor:zoom-in}}
img.thumb{{max-height:40px;max-width:120px;cursor:zoom-in;vertical-align:middle;display:block}}
video.thumb{{max-height:40px;max-width:120px;cursor:zoom-in;vertical-align:middle;display:block}}
audio.audio-player{{width:100%;min-width:180px;max-width:400px;height:36px;display:block}}
button.copy,a.copy,button.submit{{box-sizing:border-box;vertical-align:middle;line-height:20px;background:#333;color:#eee;border:1px solid #555;border-radius:4px;padding:4px 10px;font-family:monospace;font-size:16px;cursor:pointer;text-decoration:none;display:inline-block}}
button.submit:disabled{{opacity:.4;cursor:not-allowed}}
button.kill{{background:#333;color:#f66;border:1px solid #555;border-radius:4px;padding:4px 10px;font-family:monospace;font-size:16px;line-height:20px;cursor:pointer}}
.row-menu-wrap{{position:relative;display:inline-block}}
.row-menu-btn{{background:none;border:none;color:#888;cursor:pointer;font-size:18px;line-height:1;padding:2px 8px}}
.row-menu-btn:hover{{color:#eee}}
.row-menu{{display:none;position:absolute;right:0;top:100%;z-index:50;min-width:120px;background:#1a1a1a;border:1px solid #444;border-radius:6px;box-shadow:0 4px 12px rgba(0,0,0,.4);overflow:hidden}}
.row-menu.open{{display:block}}
.row-menu button.kill,.row-menu button.copy,.row-menu a.copy{{display:block;width:100%;white-space:nowrap;text-align:left;background:transparent;border:none;border-radius:0;padding:8px 14px;box-sizing:border-box}}
.row-menu button.kill:hover,.row-menu button.copy:hover,.row-menu a.copy:hover{{background:#2a2a2a}}
.export-actions{{margin-top:20px;display:flex;flex-wrap:wrap;gap:12px}}
.doc{{font-family:sans-serif;line-height:1.6;max-width:900px;margin:0 auto}}
#title-block-header{{margin-top:0}}
#title-block-header h1{{margin:16px 0 20px;border-left:none;padding-left:0;padding-right:0;font-family:monospace;font-size:1.6em;font-weight:bold;line-height:normal}}
#title-block-header h1::after{{content:none}}
.page-title{{font-family:monospace;font-size:1.6em;font-weight:bold;margin:16px 0 20px;line-height:normal}}
.doc h1,.doc h2,.doc h3,.doc h4,.doc h5,.doc h6{{position:relative;padding-right:32px;box-sizing:border-box}}
.doc h1::after,.doc h2::after,.doc h3::after,.doc h4::after,.doc h5::after,.doc h6::after{{position:absolute;top:2px;right:0;font-weight:normal;font-family:monospace;font-size:0.6em;color:#666}}
.doc h1{{font-size:1.7em;font-weight:bold;color:#fff;border-left:6px solid #6cf;padding-left:12px;margin-top:1.8em}}
.doc h1::after{{content:"H1"}}
.doc h2{{font-size:1.35em;font-weight:bold;color:#dfefff;border-left:5px solid #6cf;padding-left:10px;margin-top:1.6em}}
.doc h2::after{{content:"H2"}}
.doc h3{{font-size:1.15em;font-weight:bold;color:#bcd;border-left:4px solid #478;padding-left:9px;margin-top:1.3em}}
.doc h3::after{{content:"H3"}}
.doc h4{{font-size:1.05em;font-weight:bold;color:#9bd;border-left:3px solid #357;padding-left:8px;margin-top:1.1em}}
.doc h4::after{{content:"H4"}}
.doc h5{{font-size:1em;font-weight:bold;color:#8ac;border-left:2px solid #246;padding-left:7px;margin-top:1em}}
.doc h5::after{{content:"H5"}}
.doc h6{{font-size:0.95em;font-weight:bold;color:#79b;border-left:2px solid #135;padding-left:6px;text-transform:uppercase;letter-spacing:0.04em;margin-top:1em}}
.doc h6::after{{content:"H6"}}
.doc blockquote{{border-left:4px solid #555;background:#1a1a1a;margin:1em 0;padding:4px 16px;color:#bbb}}
.doc hr{{border:none;border-top:2px solid #444;margin:2em 0}}
.doc pre{{background:#1a1a1a;padding:8px;overflow-x:auto}}
.doc code{{background:#333;color:#f0b86e;padding:2px 6px;border-radius:4px}}
.doc pre code{{background:transparent;color:inherit;padding:0;border-radius:0}}
.doc-table-wrap{{overflow-x:auto;margin:1em 0}}
.doc-table-wrap table{{width:auto;border-collapse:collapse}}
.doc-table-wrap td,.doc-table-wrap th{{border:1px solid #333;padding:4px 8px;min-width:80px;max-width:400px;overflow-wrap:break-word}}
.doc-table-wrap th{{background:#1d1d1d;font-weight:bold}}
.doc-table-wrap tr:nth-child(even) td{{background:#161616}}
nav:empty{{display:none}}
nav:not(#TOC):not(:empty){{display:flex;flex-wrap:wrap;border-bottom:2px solid #333;margin:0 0 16px}}
nav:not(#TOC) a{{padding:8px 16px;border:none;border-bottom:2px solid transparent;margin-bottom:-2px;color:#888;text-decoration:none}}
nav:not(#TOC) a.active{{color:#6cf;border-bottom-color:#6cf}}
nav:not(#TOC) a:hover{{color:#eee}}
.menu-bar{{margin-bottom:12px;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px}}
.menu-right{{display:flex;flex-wrap:wrap;gap:8px}}
.search-form{{display:flex;gap:8px;flex:1;min-width:160px;max-width:360px}}
.search-form input{{flex:1;min-width:0}}
.file-stats{{color:#888;font-size:13px;margin:0 0 12px}}
#export-total{{margin-top:16px}}
.menu-label{{color:#888;font-size:13px;align-self:center}}
#TOC{{background:#1a1a1a;border:1px solid #333;border-radius:4px;padding:12px 20px;margin-bottom:1.5em}}
#TOC ul{{margin:0}}
{highlight_css}</style>
<script>{copy_js}</script>{extra_head}</head>
<body><nav>{nav}</nav>{body}
<div id="image-modal" class="modal-overlay" onclick="closeImagePopup()"><img id="image-modal-img" src=""></div>
<div id="video-modal" class="modal-overlay" onclick="if(event.target===this)closeVideoPopup()"><video id="video-modal-video" src="" controls autoplay></video></div>
</body></html>"""

# Pinned CDN versions - only loaded on pages that actually need them (math
# and diagrams are rare enough, and MathJax/Mermaid heavy enough, that
# every other page shouldn't pay for them).
MATH_MERMAID_HEAD = """
<script src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-mml-chtml.js"></script>
<script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>
<script>mermaid.initialize({startOnLoad:true,theme:'dark'});</script>
"""


def render_page(title, nav, body, extra_head=""):
    return PAGE.format(title=title, nav=nav, body=body, highlight_css=HIGHLIGHT_CSS,
                        copy_js=COPY_JS, extra_head=extra_head)


TRASH_DIR = os.path.expanduser("~/.local/share/Trash/files")


def load_roots():
    try:
        with open(ROOTS_FILE, encoding="utf-8") as f:
            roots = json.load(f)
    except (OSError, json.JSONDecodeError):
        roots = {}
    # Always present, not something the "add root" form needs to know about
    # - this is where delete_file()'s `gio trash` actually puts things, so
    # browsing it is how a mistaken delete gets undone.
    if "trash" not in roots:
        os.makedirs(TRASH_DIR, exist_ok=True)
        roots["trash"] = TRASH_DIR
        save_roots(roots)
    return roots


def save_roots(roots):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(ROOTS_FILE, "w", encoding="utf-8") as f:
        json.dump(roots, f, ensure_ascii=False, indent=2)


def parse_multipart_files(body, boundary):
    """[(filename, data), ...] for every "file" field of a (possibly
    multi-file) multipart/form-data upload - a <input multiple> submits one
    part per selected file, all under the same field name. Doesn't use the
    stdlib cgi module since it's deprecated/removed from Python 3.13."""
    files = []
    for part in body.split(b"--" + boundary.encode()):
        if b'name="file"' not in part:
            continue
        header_end = part.find(b"\r\n\r\n")
        if header_end == -1:
            continue
        headers = part[:header_end].decode(errors="replace")
        content = part[header_end + 4:]
        if content.endswith(b"\r\n"):
            content = content[:-2]
        m = re.search(r'filename="([^"]*)"', headers)
        if m and m.group(1):
            files.append((os.path.basename(m.group(1)), content))
    return files


def suggest_paths(partial):
    """Absolute directory paths matching what's typed so far in the "add
    root" form, for live autocomplete (e.g. "/mnt/data4tb/pro" -> lists
    dirs under /mnt/data4tb/ starting with "pro")."""
    if not partial:
        base, prefix = "/", ""
    elif partial.endswith("/"):
        base, prefix = partial, ""
    else:
        base, prefix = os.path.dirname(partial) or "/", os.path.basename(partial)
    try:
        entries = sorted(os.listdir(base))
    except OSError:
        return []
    out = []
    for name in entries:
        if name.startswith(".") or not name.lower().startswith(prefix.lower()):
            continue
        full = os.path.join(base, name)
        if os.path.isdir(full):
            out.append(full)
    return out[:20]


def add_root(path):
    path = os.path.normpath(path)
    if not os.path.isdir(path):
        return False
    roots = load_roots()
    name = os.path.basename(path.rstrip("/")) or path
    base_name = name
    i = 2
    while name in roots and roots[name] != path:
        name = f"{base_name}-{i}"
        i += 1
    roots[name] = path
    save_roots(roots)
    return True


def split_root(rel):
    """'<root>/<rest...>' -> (root_name, rest) ; (root_name, '') if no rest."""
    rel = rel.lstrip("/")
    root_name, _, rest = rel.partition("/")
    return root_name, rest


def safe_path(root_name, rel):
    root = load_roots().get(root_name)
    if not root:
        return None
    rel = rel.lstrip("/")
    target = os.path.normpath(os.path.join(root, rel))
    if target != root and not target.startswith(root + os.sep):
        return None
    return target


def mountpoint_of(path):
    path = os.path.abspath(path)
    dev = os.stat(path).st_dev
    while True:
        parent = os.path.dirname(path)
        if parent == path or os.stat(parent).st_dev != dev:
            return path
        path = parent


def trash_location(path):
    """Where delete_file()'s `gio trash` will actually put this path - the
    home trash dir if it's on the same filesystem as $HOME, otherwise that
    other filesystem's own .Trash-<uid> (the freedesktop trash spec keeps
    the trash on the same filesystem as the file, e.g. everything under a
    /mnt or /media root lands in its own mountpoint's trash, not the one
    the "trash" root shows)."""
    if os.stat(path).st_dev == os.stat(os.path.expanduser("~")).st_dev:
        return TRASH_DIR
    return os.path.join(mountpoint_of(path), f".Trash-{os.getuid()}", "files")


def delete_file(root_name, rel):
    """Moves exactly one file to the desktop trash (gio trash, same place
    the file manager's trash shows and can restore from, with the correct
    per-mountpoint .Trash-<uid> when the root lives on another filesystem)
    - never a permanent os.remove(). Directories are refused here (not just
    hidden from the listing's delete button) so a crafted request can't
    walk the server into trashing a whole folder.

    Exception: the "trash" root itself. `gio trash` on a path that's
    already inside a Trash directory is a silent no-op (returns success
    without moving anything - it just refreshes the .trashinfo sidecar),
    so deleting from here permanently removes the file instead, which is
    what "delete" can only mean once something is already in the trash."""
    target = safe_path(root_name, rel)
    if not target or not os.path.isfile(target) or os.path.isdir(target):
        return False
    if root_name == "trash":
        try:
            os.remove(target)
        except OSError:
            return False
        trashinfo = os.path.join(TRASH_INFO_DIR, os.path.basename(target) + ".trashinfo")
        try:
            os.remove(trashinfo)
        except OSError:
            pass
        log_audit("delete", root_name, rel)
        return True
    result = subprocess.run(["gio", "trash", target], capture_output=True)
    if result.returncode == 0:
        log_audit("delete", root_name, rel)
        return True
    return False


def rename_file(root_name, rel, new_name):
    """Renames exactly one file or directory in place (same parent
    directory, no moving across folders) - refuses path separators in
    new_name (that would move the entry, not rename it) and overwriting an
    existing entry. Returns an error message string on failure, or None on
    success."""
    target = safe_path(root_name, rel)
    if not target or not os.path.exists(target):
        return "not found"
    new_name = new_name.strip()
    if not new_name:
        return "name cannot be empty"
    if "/" in new_name or "\\" in new_name:
        return "name cannot contain a path separator"
    if new_name.startswith("."):
        return "name cannot start with a dot"
    new_target = os.path.join(os.path.dirname(target), new_name)
    if os.path.exists(new_target):
        return "a file or folder with that name already exists"
    try:
        os.rename(target, new_target)
    except OSError as e:
        return str(e)
    new_rel = f"{os.path.dirname(rel)}/{new_name}" if "/" in rel else new_name
    log_audit("rename", root_name, f"{rel} -> {new_rel}")
    return None


def create_file(root_name, rel, name):
    """Creates a new empty .md file inside the directory at rel - refuses
    path separators in name, overwriting an existing entry, and names that
    don't end in .md (this is specifically a "new markdown file" action,
    not a generic blank-file creator). Returns an error message string on
    failure, or None on success."""
    target_dir = safe_path(root_name, rel)
    if not target_dir or not os.path.isdir(target_dir):
        return "folder not found"
    name = name.strip()
    if not name:
        return "name cannot be empty"
    if "/" in name or "\\" in name:
        return "name cannot contain a path separator"
    if name.startswith("."):
        return "name cannot start with a dot"
    if not name.lower().endswith(".md"):
        name += ".md"
    new_target = os.path.join(target_dir, name)
    if os.path.exists(new_target):
        return "a file with that name already exists"
    try:
        with open(new_target, "w", encoding="utf-8") as f:
            f.write(f"# {os.path.splitext(name)[0]}\n")
    except OSError as e:
        return str(e)
    new_rel = f"{rel}/{name}" if rel else name
    log_audit("create", root_name, new_rel)
    return None


def create_folder(root_name, rel, name):
    """Creates a new empty subfolder inside the directory at rel - refuses
    path separators in name and overwriting an existing entry. Returns an
    error message string on failure, or None on success."""
    target_dir = safe_path(root_name, rel)
    if not target_dir or not os.path.isdir(target_dir):
        return "folder not found"
    name = name.strip()
    if not name:
        return "name cannot be empty"
    if "/" in name or "\\" in name:
        return "name cannot contain a path separator"
    if name.startswith("."):
        return "name cannot start with a dot"
    new_target = os.path.join(target_dir, name)
    if os.path.exists(new_target):
        return "a file or folder with that name already exists"
    try:
        os.mkdir(new_target)
    except OSError as e:
        return str(e)
    new_rel = f"{rel}/{name}" if rel else name
    log_audit("mkdir", root_name, new_rel)
    return None


# Plain markdown links to a local file, e.g. [text](other.md) or
# [text](../script.py). Links elsewhere (http(s), mailto, anchors) are left
# untouched - EXTERNAL_LINK_RE below filters those out.
LINK_RE = re.compile(r'\[([^\]]*)\]\(([^)\s]+)\)')
EXTERNAL_LINK_RE = re.compile(r'^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|#)')

# Three stacked "---" lines render as three <hr>s in a row - a document
# would essentially never do that on its own, so it reads as a deliberate
# divider instead of blending into a quoted file's own single "---" rules.
SEP = "---\n---\n---"


def resolve_link(root, current_dir, link_path):
    """abs path for a local, non-binary file link target, or None if it's
    external (http(s)/mailto/anchor), a directory, outside root, or binary
    (can't usefully be quoted as text either way)."""
    if EXTERNAL_LINK_RE.match(link_path):
        return None
    abs_path = os.path.normpath(os.path.join(current_dir, link_path))
    if abs_path != root and not abs_path.startswith(root + os.sep):
        return None
    if not os.path.isfile(abs_path) or is_probably_binary(abs_path):
        return None
    return abs_path


def wrap_as_code(ext, content):
    lang = LANG_BY_EXT.get(ext, "")
    fence = "````"
    return f"{fence}{lang}\n{content}\n{fence}\n"


def file_size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def human_size(n):
    for unit in ("B", "KB", "MB"):
        if n < 1024 or unit == "MB":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024


def fmt_count(n):
    """count_lines/count_chars return None for files too big to safely
    read in full - show that as "-" instead of the literal "None"."""
    return str(n) if n is not None else "-"


def linked_files(root_name, target):
    """(root-relative path, line count, char count, byte size) for the
    local text files target plain-links to (dedup, one level - same set
    bundle() would expand with include=None)."""
    root = load_roots().get(root_name)
    with open(target, encoding="utf-8") as f:
        text = f.read()
    current_dir = os.path.dirname(target)
    seen = []
    rels = set()
    for m in LINK_RE.finditer(text):
        abs_path = resolve_link(root, current_dir, m.group(2))
        if abs_path:
            rel = os.path.relpath(abs_path, root)
            if rel not in rels:
                rels.add(rel)
                seen.append((rel, count_lines(abs_path), count_chars(abs_path), file_size(abs_path)))
    return seen


def bundle(root_name, target, include=None):
    """Read target as-is (links just get their href rewritten, body
    untouched) and append any local text files it plain-links to at the
    bottom, one level deep (links found inside those linked files are not
    followed further). Keeping the original content undisturbed up top,
    with quoted files clearly separated below, beats interleaving them
    inline - there's no good way to mark "this is where the quoted file
    ends and the original resumes" without a reader having to think about
    it. Non-.md files are wrapped as a fenced code block (same as the
    viewer) rather than inserted raw, since they aren't markdown prose.

    include: if given, a set of root-relative paths - only those linked
    files are appended (links are always rewritten either way; this only
    controls which ones get their content pulled in), for the export page's
    pick-what-to-include flow."""
    root = load_roots().get(root_name)
    with open(target, encoding="utf-8") as f:
        text = f.read()
    current_dir = os.path.dirname(target)
    appendix = []
    seen = set()

    def repl(m):
        link_text, link_path = m.group(1), m.group(2)
        abs_path = resolve_link(root, current_dir, link_path)
        if abs_path is None:
            return m.group(0)  # external, binary, or outside root - leave as-is
        rel_to_root = os.path.relpath(abs_path, root)
        rewritten = f'[{link_text}](/view/{root_name}/{urllib.parse.quote(rel_to_root)})'
        if abs_path in seen or (include is not None and rel_to_root not in include):
            return rewritten
        seen.add(abs_path)
        try:
            with open(abs_path, encoding="utf-8") as f:
                included = f.read()
        except OSError as e:
            included = f'*(could not include: {e})*'
        else:
            ext = os.path.splitext(abs_path)[1].lower()
            if ext != ".md":
                included = wrap_as_code(ext, included)
        appendix.append(f"## \U0001F4C4 {rel_to_root}\n\n{included}")
        return rewritten

    main = LINK_RE.sub(repl, text)
    if not appendix:
        return main
    return main + f"\n\n{SEP}\n\n# \U0001F4CE quoted files\n\n" + f"\n\n{SEP}\n\n".join(appendix) + "\n"


MAX_COUNT_BYTES = 5 * 1024 * 1024  # don't read huge (e.g. GB-sized data) files just to count lines/chars


def count_lines(path):
    try:
        if os.path.getsize(path) > MAX_COUNT_BYTES:
            return None
        with open(path, "rb") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def count_chars(path):
    try:
        if os.path.getsize(path) > MAX_COUNT_BYTES:
            return None
        with open(path, encoding="utf-8", errors="replace") as f:
            return len(f.read())
    except OSError:
        return 0


def count_files(path):
    """Immediate-children count only (not recursive) - a full os.walk here
    blocks this single-threaded server for every open tab for as long as it
    takes to stat a whole subtree, which for a directory with millions of
    files (e.g. a DaVinci render-cache folder) can be minutes."""
    try:
        with os.scandir(path) as it:
            return sum(1 for e in it if not e.name.startswith("."))
    except OSError:
        return 0


def age_display(ts):
    """(compact relative age, full ISO timestamp) for a unix timestamp. The
    compact form ("5d", "3h") is mostly 2 chars since there isn't room for a
    full timestamp in this column - the ISO one is shown on tap instead (see
    showFullTime())."""
    age = max(0, datetime.datetime.now().timestamp() - ts)
    if age < 60:
        disp = f"{int(age)}s"
    elif age < 3600:
        disp = f"{int(age // 60)}m"
    elif age < 86400:
        disp = f"{int(age // 3600)}h"
    elif age < 86400 * 30:
        disp = f"{int(age // 86400)}d"
    elif age < 86400 * 365:
        disp = f"{int(age // (86400 * 30))}mo"
    else:
        disp = f"{int(age // (86400 * 365))}y"
    iso = datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%dT%H:%M")
    return disp, iso


def mtime_info(path):
    try:
        ts = os.path.getmtime(path)
    except OSError:
        return "", ""
    return age_display(ts)


TRASH_INFO_DIR = os.path.expanduser("~/.local/share/Trash/info")


def trash_deleted_info(name):
    """(compact relative age, full ISO timestamp) of when a top-level Trash
    entry was deleted, read from its .trashinfo sidecar's DeletionDate -
    None if there is no sidecar (e.g. the file wasn't trashed via the
    Freedesktop trash spec) or it can't be parsed."""
    try:
        with open(os.path.join(TRASH_INFO_DIR, name + ".trashinfo"), encoding="utf-8") as f:
            info = f.read()
    except OSError:
        return None
    m = re.search(r"^DeletionDate=(.+)$", info, re.MULTILINE)
    if not m:
        return None
    try:
        ts = datetime.datetime.strptime(m.group(1).strip(), "%Y-%m-%dT%H:%M:%S").timestamp()
    except ValueError:
        return None
    return age_display(ts)


def is_probably_binary(path):
    try:
        with open(path, "rb") as f:
            chunk = f.read(8192)
        return b"\x00" in chunk
    except OSError:
        return True


HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)(?:\s+#+)?\s*$")


def extract_heading(path, limit=80):
    """(marker, text) for the doc's title within its first 20 lines -
    filenames here (msg_003_..., etc.) are often cryptic, while the doc's
    own heading says what it's actually about. Prefers the first H1; falls
    back to the first heading of any level, returning its "##"... marker so
    the listing can show it isn't the H1. Lines inside ``` fences are
    skipped so a shell "# comment" in a code block isn't taken for one."""
    first_any = None
    in_fence = False
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for _ in range(20):
                line = f.readline()
                if not line:
                    break
                line = line.strip()
                if line.startswith("```") or line.startswith("~~~"):
                    in_fence = not in_fence
                    continue
                if in_fence:
                    continue
                m = HEADING_RE.match(line)
                if not m:
                    continue
                marker, text = m.group(1), m.group(2).strip()
                if len(text) > limit:
                    text = text[:limit].rstrip() + "…"
                if marker == "#":
                    return marker, text
                if first_any is None:
                    first_any = (marker, text)
    except OSError:
        pass
    return first_any


def extract_py_summary(path, limit=100):
    """First line of the module docstring, truncated - same idea as
    extract_heading() but for .py files, whose filenames are just as terse."""
    try:
        if os.path.getsize(path) > MAX_COUNT_BYTES:
            return None
        with open(path, encoding="utf-8", errors="replace") as f:
            src = f.read()
        doc = ast.get_docstring(ast.parse(src))
    except (OSError, SyntaxError, ValueError):
        return None
    if not doc:
        return None
    first_line = doc.strip().splitlines()[0].strip()
    if len(first_line) > limit:
        first_line = first_line[:limit].rstrip() + "..."
    return first_line


def python_toc(source):
    """Top-level defs/classes (and each class's methods) as (lineno, label,
    methods) triples, methods being the same (lineno, label) shape one
    level down - mirrors a markdown TOC's role for a .py file that has no
    headings of its own to build one from."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    items = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            items.append((node.lineno, f"{node.name}()", []))
        elif isinstance(node, ast.ClassDef):
            methods = [(n.lineno, f"{n.name}()") for n in node.body
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            items.append((node.lineno, node.name, methods))
    return items


def render_python_toc(items, cb_id="cb1"):
    if not items:
        return ""
    parts = ['<nav id="TOC" role="doc-toc"><ul>']
    for lineno, label, methods in items:
        parts.append(f'<li><a href="#{cb_id}-{lineno}">{html.escape(label)}</a>')
        if methods:
            parts.append("<ul>")
            parts.extend(f'<li><a href="#{cb_id}-{mline}">{html.escape(mlabel)}</a></li>'
                         for mline, mlabel in methods)
            parts.append("</ul>")
        parts.append("</li>")
    parts.append("</ul></nav>")
    return "".join(parts)


ROOT_TABS = [("/", "roots"), ("/audit", "audit")]


def render_crumbs(root_name, rel):
    """'📁 <root>/<dir>/.../<last>' heading contents: the emoji links to the
    explorer root, the root name and every intermediate directory link to
    their listing, and the last segment (the file being viewed, or the
    directory being listed) is plain text since that's the current page."""
    parts = [p for p in rel.split("/") if p]
    out = ['<a href="/" style="text-decoration:none">\U0001F4C1</a> ']
    if parts:
        out.append(f'<a href="/browse/{root_name}/">{html.escape(root_name)}</a>')
    else:
        out.append(html.escape(root_name))
    for i, part in enumerate(parts):
        if i == len(parts) - 1:
            out.append(f'/{html.escape(part)}')
        else:
            href = f"/browse/{root_name}/" + urllib.parse.quote("/".join(parts[:i + 1]))
            out.append(f'/<a href="{href}">{html.escape(part)}</a>')
    return "".join(out)


def render_root_nav(active):
    links = "".join(
        f'<a href="{href}"{" class=\"active\"" if href == active else ""}>{label}</a>'
        for href, label in ROOT_TABS
    )
    return f"<nav>{links}</nav>"


def render_audit():
    rows = "".join(
        f'<tr><td class="a-time">{html.escape(e.get("time", "-").replace("T", " "))}</td>'
        f'<td class="a-action">{html.escape(e.get("action", "-"))}</td>'
        f'<td class="a-root">{html.escape(e.get("root", "-"))}</td>'
        f'<td class="a-path">{html.escape(e.get("path", "-"))}</td></tr>'
        for e in load_audit()
    )
    table = ('<table id="audit-table"><tr><th>time</th><th>action</th><th>root</th><th>path</th></tr>'
             f"{rows}</table>"
             if rows else "<p>no activity logged yet</p>")
    heading = '<h1 class="page-title"><a href="/" style="text-decoration:none">&#x1F4C1;</a> audit log</h1>'
    nav = render_root_nav("/audit")
    return render_page("explorer: audit", "", f"{heading}{nav}{table}")


def render_roots():
    roots = load_roots()
    rows = []
    for name, path in sorted(roots.items()):
        if not os.path.isdir(path):
            # The path may have been deleted/renamed/unmounted out from under
            # us - trash_location() below does an os.stat() that would raise
            # and take the whole roots page down with it, so skip it.
            trash_note = '<br><small style="color:#f66">path not found (deleted, renamed, or not mounted?)</small>'
        else:
            trash_hint = trash_location(path)
            trash_note = (f'<br><small style="color:#888">deleted files go to {html.escape(trash_hint)}</small>'
                          if trash_hint != TRASH_DIR else "")
        badge = ' <span class="badge">default</span>' if name == "trash" else ""
        remove_td = ('<span style="color:#555">remove</span>' if name == "trash" else
                     f'<a href="/roots/remove/{urllib.parse.quote(name)}">remove</a>')
        rows.append(
            f'<tr><td><a href="/browse/{urllib.parse.quote(name)}/">{html.escape(name)}</a>{badge}</td>'
            f'<td>{html.escape(path)}{trash_note}</td>'
            f'<td>{remove_td}</td></tr>'
        )
    table = (f"<table><tr><th>name</th><th>path</th><th></th></tr>{''.join(rows)}</table>"
             if rows else "<p>no roots registered yet</p>")
    form = """
<form method="post" action="/roots/add" class="add-root">
<div class="path-input-wrap">
<input type="text" name="path" id="path-input" placeholder="/absolute/path/to/project"
       autocomplete="off" oninput="suggestPaths(this)" onblur="setTimeout(hideSuggestions,150)">
<div id="path-suggestions" class="suggest-list"></div>
</div>
<button class="submit" type="submit">add root</button>
</form>
"""
    heading = '<h1 class="page-title"><a href="/" style="text-decoration:none">&#x1F4C1;</a> explorer</h1>'
    nav = render_root_nav("/")
    return render_page("explorer", "", f"{heading}{nav}{form}{table}")


def render_listing(root_name, rel, op_error=None):
    target = safe_path(root_name, rel)
    if not target or not os.path.isdir(target):
        return None
    try:
        entries = sorted(os.listdir(target))
    except OSError:
        entries = []

    trash_hint = trash_location(target)
    trash_note = f" (moved to {trash_hint})" if trash_hint != TRASH_DIR else ""
    delete_verb = "permanently delete" if root_name == "trash" else "delete"

    is_trash_top = root_name == "trash" and not rel

    rows = []
    file_count = 0
    dir_count = 0
    for name in entries:
        if name.startswith("."):
            continue
        full = os.path.join(target, name)
        relpath = f"{rel}/{name}" if rel else name
        quoted = urllib.parse.quote(relpath)
        deleted = trash_deleted_info(name) if is_trash_top else None
        mtime_disp, mtime_iso = deleted if deleted else mtime_info(full)
        mtime_td = (f'<td><span class="mtime" data-full="{mtime_iso}" '
                    f'onclick="showFullTime(this,event)">{mtime_disp}</span></td>')
        rename_btn = (f'<button type="button" class="copy" '
                      f'onclick="showRenameModal(\'{root_name}\',\'{quoted}\',\'{html.escape(name, quote=True)}\')">&#x270F;&#xFE0F; rename</button>')
        # Absolute filesystem path, for pasting into a terminal or an AI chat.
        rename_btn = (f'<button type="button" class="copy" data-path="{html.escape(full, quote=True)}" '
                      f'onclick="copyPath(this);event.stopPropagation()">&#x1F4CB; copy path</button>' + rename_btn)
        if os.path.isdir(full):
            dir_count += 1
            sub_count = count_files(full)
            dir_menu_td = (f'<td><div class="row-menu-wrap">'
                           f'<button type="button" class="row-menu-btn" onclick="toggleRowMenu(this,event)" title="more">&#x22EE;</button>'
                           f'<div class="row-menu">{rename_btn}</div></div></td>')
            rows.append(f'<tr><td><a class="dir-link" href="/browse/{root_name}/{quoted}">{html.escape(name)}/</a></td><td>dir</td>'
                        f'<td>{sub_count}</td>{mtime_td}{dir_menu_td}</tr>')
            continue
        delete_td = (f'<td><div class="row-menu-wrap">'
                     f'<button type="button" class="row-menu-btn" onclick="toggleRowMenu(this,event)" title="more">&#x22EE;</button>'
                     f'<div class="row-menu">{rename_btn}'
                     f'<form method="post" action="/delete/{root_name}/{quoted}" style="margin:0" '
                     f'onsubmit="return confirm(\'{delete_verb} {html.escape(name)}?{html.escape(trash_note)}\')">'
                     f'<button class="kill" type="submit">&#x1F5D1; delete</button></form>'
                     f'</div></div></td>')
        if name.lower().endswith(".md"):
            file_count += 1
            lines = fmt_count(count_lines(full))
            heading = extract_heading(full)
            label = (f'<span class="preview-box"><span class="md-marker">{heading[0]}</span> {html.escape(heading[1])}</span>'
                     f'<small style="color:#888;display:block;margin-top:4px">{html.escape(name)}</small>'
                     if heading else html.escape(name))
            rows.append(f'<tr><td><a class="file-link md-link" href="/view/{root_name}/{quoted}">{label}</a></td><td>md</td>'
                        f'<td>{lines}</td>{mtime_td}{delete_td}</tr>')
        elif name.lower().endswith(".py"):
            file_count += 1
            lines = fmt_count(count_lines(full))
            summary = extract_py_summary(full)
            label = (f'<span class="preview-box"><span class="md-marker">&quot;&quot;&quot;</span>{html.escape(summary)}</span>'
                     f'<small style="color:#888;display:block;margin-top:4px">{html.escape(name)}</small>'
                     if summary else html.escape(name))
            rows.append(f'<tr><td><a class="file-link" href="/view/{root_name}/{quoted}">{label}</a></td><td>text</td>'
                        f'<td>{lines}</td>{mtime_td}{delete_td}</tr>')
        elif os.path.splitext(name)[1].lower() in IMAGE_EXTS:
            file_count += 1
            src = f"/file/{root_name}/{quoted}"
            label = (f'<img class="thumb" src="{src}" loading="lazy" onclick="openImagePopup(this.src)">'
                     f'<small style="color:#888;display:block;margin-top:4px">{html.escape(name)}</small>')
            rows.append(f'<tr><td>{label}</td><td>img</td>'
                        f'<td>{human_size(file_size(full))}</td>{mtime_td}{delete_td}</tr>')
        elif os.path.splitext(name)[1].lower() in VIDEO_EXTS:
            file_count += 1
            src = f"/file/{root_name}/{quoted}"
            label = (f'<video class="thumb" src="{src}" preload="metadata" onclick="openVideoPopup(this.src)"></video>'
                     f'<small style="color:#888;display:block;margin-top:4px">{html.escape(name)}</small>')
            rows.append(f'<tr><td>{label}</td><td>video</td>'
                        f'<td>{human_size(file_size(full))}</td>{mtime_td}{delete_td}</tr>')
        elif os.path.splitext(name)[1].lower() in AUDIO_EXTS:
            file_count += 1
            src = f"/file/{root_name}/{quoted}"
            label = (f'<small style="color:#888;display:block;margin-bottom:4px">{html.escape(name)}</small>'
                     f'<audio class="audio-player" src="{src}" controls preload="none"></audio>')
            rows.append(f'<tr><td>{label}</td><td>audio</td>'
                        f'<td>{human_size(file_size(full))}</td>{mtime_td}{delete_td}</tr>')
        elif name.lower().endswith(".pdf"):
            file_count += 1
            src = f"/file/{root_name}/{quoted}"
            rows.append(f'<tr><td><a class="file-link" href="{src}" target="_blank" rel="noopener">{html.escape(name)}</a></td><td>pdf</td>'
                        f'<td>{human_size(file_size(full))}</td>{mtime_td}{delete_td}</tr>')
        elif not is_probably_binary(full):
            file_count += 1
            lines = fmt_count(count_lines(full))
            type_label = os.path.splitext(name)[1].lower().lstrip(".") or "text"
            rows.append(f'<tr><td><a class="file-link" href="/view/{root_name}/{quoted}">{html.escape(name)}</a></td><td>{html.escape(type_label)}</td>'
                        f'<td>{lines}</td>{mtime_td}{delete_td}</tr>')
        else:
            file_count += 1
            bin_type = os.path.splitext(name)[1].lower().lstrip(".") or "bin"
            rows.append(f'<tr><td><span class="unopenable">{html.escape(name)}</span></td><td>{html.escape(bin_type)}</td>'
                        f'<td>{human_size(file_size(full))}</td>{mtime_td}{delete_td}</tr>')

    heading = f'<h1 class="page-title">{render_crumbs(root_name, rel)}/</h1>'
    parent = os.path.dirname(rel.rstrip("/")) if rel else None
    back_href = f"/browse/{root_name}/{urllib.parse.quote(parent)}" if rel else "/"
    summary = f'<p class="file-stats">{file_count} files, {dir_count} folders here</p>'
    ths = "".join(
        f'<th onclick="sortTable({i})">{label}<span class="sort-arrow"></span></th>'
        for i, label in enumerate(("name", "type", "size", "deleted" if is_trash_top else "mod"))
    ) + "<th></th>"
    upload_modal = f"""
<div id="upload-modal" class="modal-overlay" onclick="if(event.target===this)hideUploadModal()">
<div class="modal-box">
<h3>upload file</h3>
<form method="post" action="/upload/{root_name}/{urllib.parse.quote(rel)}" enctype="multipart/form-data" class="upload-form" data-raw-url="/upload-raw/{root_name}/{urllib.parse.quote(rel)}" onsubmit="return startUpload(this)">
<input type="file" name="file" id="upload-input" multiple required oninput="updateUploadFileList()">
<ul id="upload-filelist"></ul>
<progress id="upload-progress" max="100" value="0" style="display:none;width:100%"></progress>
<div id="upload-status" style="width:100%;font-size:12px;color:#aaa;word-break:break-all"></div>
<button class="submit" type="submit">upload</button>
<button type="button" class="submit" onclick="hideUploadModal()">cancel</button>
</form>
<p style="font-size:12px;color:#888">max 10 files, 1GB each</p>
</div>
</div>"""
    rename_modal = f"""
<div id="rename-modal" class="modal-overlay" onclick="if(event.target===this)hideRenameModal()">
<div class="modal-box">
<h3>rename file</h3>
<form method="post" id="rename-form" action="" class="rename-form">
<input type="text" name="new_name" id="rename-input" required oninput="updateRenameSubmit()">
<div class="rename-form-buttons">
<button type="button" class="submit" onclick="hideRenameModal()">cancel</button>
<button class="submit" type="submit" id="rename-submit">rename</button>
</div>
</form>
</div>
</div>"""
    newfile_modal = f"""
<div id="newfile-modal" class="modal-overlay" onclick="if(event.target===this)hideNewFileModal()">
<div class="modal-box">
<h3>new markdown file</h3>
<form method="post" action="/newfile/{root_name}/{urllib.parse.quote(rel)}" class="rename-form">
<input type="text" name="name" id="newfile-input" placeholder="name (.md added if omitted)" required autofocus>
<div class="rename-form-buttons">
<button type="button" class="submit" onclick="hideNewFileModal()">cancel</button>
<button class="submit" type="submit">create</button>
</div>
</form>
</div>
</div>"""
    newfolder_modal = f"""
<div id="newfolder-modal" class="modal-overlay" onclick="if(event.target===this)hideNewFolderModal()">
<div class="modal-box">
<h3>new folder</h3>
<form method="post" action="/newfolder/{root_name}/{urllib.parse.quote(rel)}" class="rename-form">
<input type="text" name="name" id="newfolder-input" placeholder="folder name" required autofocus>
<div class="rename-form-buttons">
<button type="button" class="submit" onclick="hideNewFolderModal()">cancel</button>
<button class="submit" type="submit">create</button>
</div>
</form>
</div>
</div>"""
    search_form = (f'<form method="get" action="/search/{root_name}/{urllib.parse.quote(rel)}" class="search-form">'
                   f'<input type="text" name="q" placeholder="search name/content here down" required>'
                   f'<button class="submit" type="submit">&#x1F50D;</button></form>')
    menu_dropdown = (f'<div class="row-menu-wrap">'
                     f'<button type="button" class="row-menu-btn" onclick="toggleRowMenu(this,event)" title="more">&#x22EE;</button>'
                     f'<div class="row-menu">'
                     f'<button type="button" class="copy" onclick="showNewFileModal()">&#x1F4DD; new md</button>'
                     f'<button type="button" class="copy" onclick="showNewFolderModal()">&#x1F4C1; new folder</button>'
                     f'<button type="button" class="copy" onclick="showUploadModal()">&#x2B06; upload</button>'
                     f'<a class="copy" href="/export/{root_name}/{urllib.parse.quote(rel)}">&#x1F4E4; export</a>'
                     f'</div></div>')
    menu = (f'<div class="menu-bar">'
            f'<a class="copy" href="{back_href}">&larr; back</a>'
            f'{search_form}'
            f'<span class="menu-right">{menu_dropdown}</span></div>')
    note = '<p style="color:#888;font-size:12px;text-align:right">folder size shows immediate children only, not recursive</p>'
    error_script = (f'<script>alert({json.dumps(op_error)});'
                     f'history.replaceState(null,"",location.pathname);</script>' if op_error else "")
    body = (f'{heading}{menu}{summary}<table id="listing-table"><thead><tr>{ths}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>{note}{upload_modal}{rename_modal}{newfile_modal}{newfolder_modal}{error_script}')
    return render_page(f"explorer: {root_name}/{rel}", "", body)


# Hard caps so a search starting at a huge subtree (e.g. the davinci root's
# 25M-file render cache) can't block this single-threaded server for every
# other open tab indefinitely - it just stops early and says so, same idea
# as count_files() being non-recursive for the same reason.
SEARCH_MAX_ENTRIES = 200_000
SEARCH_MAX_SECONDS = 4.0
SEARCH_MAX_CONTENT_BYTES = 2_000_000


def highlight(text, q):
    """html.escape(text) with every case-insensitive occurrence of q wrapped
    in <mark> - escaping has to happen per-segment so a match that straddles
    a '<'/'&' doesn't get corrupted by escaping the whole string first."""
    if not q:
        return html.escape(text)
    out = []
    text_lower, q_lower, n = text.lower(), q.lower(), len(q)
    i = 0
    while True:
        idx = text_lower.find(q_lower, i)
        if idx == -1:
            out.append(html.escape(text[i:]))
            break
        out.append(html.escape(text[i:idx]))
        out.append(f"<mark>{html.escape(text[idx:idx + n])}</mark>")
        i = idx + n
    return "".join(out)


def render_search(root_name, rel, q):
    target = safe_path(root_name, rel)
    if not target or not os.path.isdir(target) or not q.strip():
        return None
    q_lower = q.lower()

    start = time.monotonic()
    scanned = 0
    truncated = False
    rows = []
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        if scanned > SEARCH_MAX_ENTRIES or time.monotonic() - start > SEARCH_MAX_SECONDS:
            truncated = True
            break
        for name in dirnames + sorted(n for n in filenames if not n.startswith(".")):
            scanned += 1
            if scanned > SEARCH_MAX_ENTRIES or time.monotonic() - start > SEARCH_MAX_SECONDS:
                truncated = True
                break
            full = os.path.join(dirpath, name)
            is_dir = os.path.isdir(full)
            name_hit = q_lower in name.lower()
            snippet = None
            if not is_dir and not name_hit and not is_probably_binary(full) and file_size(full) <= SEARCH_MAX_CONTENT_BYTES:
                try:
                    with open(full, encoding="utf-8", errors="replace") as f:
                        for lineno, line in enumerate(f, 1):
                            if q_lower in line.lower():
                                snippet = (lineno, line.strip()[:200])
                                break
                except OSError:
                    pass
            if name_hit or snippet:
                relpath = os.path.relpath(full, target).replace(os.sep, "/")
                full_rel = f"{rel}/{relpath}" if rel else relpath
                rows.append((is_dir, full_rel, name, snippet))
        if truncated:
            break

    result_rows = []
    for is_dir, full_rel, name, snippet in rows:
        quoted = urllib.parse.quote(full_rel)
        if is_dir:
            link = f'<a class="dir-link" href="/browse/{root_name}/{quoted}">{highlight(full_rel, q)}/</a>'
            detail = '<span style="color:#888">folder name match</span>'
        else:
            ext = os.path.splitext(name)[1].lower()
            if ext in IMAGE_EXTS or ext == ".pdf":
                href = f"/file/{root_name}/{quoted}"
            else:
                href = f"/view/{root_name}/{quoted}"
            link = f'<a class="file-link" href="{href}">{highlight(full_rel, q)}</a>'
            if snippet:
                lineno, text = snippet
                detail = f'<span style="color:#888">line {lineno}:</span> {highlight(text, q)}'
            else:
                detail = '<span style="color:#888">name match</span>'
        result_rows.append(f"<tr><td>{link}</td><td>{detail}</td></tr>")

    heading = f'<h1 class="page-title"><a href="/" style="text-decoration:none">&#x1F4C1;</a> search: {html.escape(q)}</h1>'
    back_href = f"/browse/{root_name}/{urllib.parse.quote(rel)}"
    menu = f'<div class="menu-bar"><a class="copy" href="{back_href}">&larr; back</a></div>'
    summary = f'<p class="file-stats">{len(result_rows)} matches under {root_name}/{rel}</p>'
    note = ""
    if truncated:
        note = (f'<p style="color:#888;font-size:12px;text-align:right">search stopped early '
                 f'(scanned {scanned} entries) - results may be incomplete, try searching from a narrower folder</p>')
    if result_rows:
        table = (f'<table id="search-table"><thead><tr><th>path</th><th>match</th></tr></thead>'
                 f'<tbody>{"".join(result_rows)}</tbody></table>')
    else:
        table = '<p style="color:#888">no matches</p>'
    body = f'{heading}{menu}{summary}{table}{note}'
    return render_page(f"explorer: search {html.escape(q)}", "", body)


def render_view(root_name, rel):
    target = safe_path(root_name, rel)
    if not target or not os.path.isfile(target):
        return None

    ext = os.path.splitext(target)[1].lower()
    title_meta = f"--metadata=title=\U0001F4C1 {os.path.basename(target)}"
    raw = ""
    content = None

    if os.path.getsize(target) == 0:
        content = (f'<header id="title-block-header"><h1 class="title">'
                   f'\U0001F4C1 {html.escape(os.path.basename(target))}</h1></header>'
                   f'<p style="color:#888">(empty file)</p>')
    elif ext == ".csv":
        # Rendered as an actual table (reusing the same .doc-table-wrap
        # styling as a markdown table) instead of one long unreadable
        # comma-joined line per row inside a code block.
        CSV_MAX_ROWS = 2000
        try:
            with open(target, encoding="utf-8", errors="replace", newline="") as f:
                all_rows = list(csv.reader(f))
        except OSError as e:
            return render_page(f"explorer: {os.path.basename(target)}", "", f"<pre>{html.escape(str(e))}</pre>")
        truncated = len(all_rows) > CSV_MAX_ROWS
        rows = all_rows[:CSV_MAX_ROWS]
        header, body_rows = (rows[0], rows[1:]) if rows else ([], [])
        thead = "<tr>" + "".join(f"<th>{html.escape(c)}</th>" for c in header) + "</tr>"
        tbody = "".join(
            "<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>" for r in body_rows
        )
        note = (f'<p style="color:#888;font-size:12px">showing first {CSV_MAX_ROWS} of {len(all_rows)} rows</p>'
                if truncated else "")
        content = (f'<header id="title-block-header"><h1 class="title">'
                   f'\U0001F4C1 {html.escape(os.path.basename(target))}</h1></header>'
                   f'<div class="doc-table-wrap"><table><thead>{thead}</thead>'
                   f'<tbody>{tbody}</tbody></table></div>{note}')
    elif ext == ".md":
        # No link expansion here (just a plain render) - the
        # /view/<root>/<path> URL scheme mirrors the directory tree, so
        # relative links in the file already resolve to the right /view/
        # page on their own. Expansion only happens for the
        # copy-to-clipboard output (see bundle()/render_raw()).
        #
        # --toc only emits anything in -s/standalone mode (the TOC is part
        # of the page template, not injected into a bare fragment), so this
        # runs standalone and pulls just the <body> contents (TOC nav + doc)
        # back out rather than using pandoc's own <html>/<head> page shell.
        out = subprocess.run(
            [PANDOC, "-f", "gfm", "-t", "html", "-s", "--highlight-style", "breezedark",
             "--toc", "--toc-depth=3", "--mathjax", title_meta, target],
            capture_output=True, text=True,
        )
    else:
        # Non-markdown text files: wrap the whole file as one fenced code
        # block (language guessed from the extension) so it gets the same
        # syntax highlighting as a code block inside a .md file, instead of
        # being misinterpreted as markdown prose.
        try:
            with open(target, encoding="utf-8", errors="replace") as f:
                raw = f.read()
        except OSError as e:
            return render_page(f"explorer: {os.path.basename(target)}", "", f"<pre>{html.escape(str(e))}</pre>")
        lang = LANG_BY_EXT.get(ext, "")
        fence = "````"
        # numberLines gives each line an id (cb1-N) that a .py TOC's links
        # can jump to - skipped for other languages so their view doesn't
        # grow a line-number gutter nobody asked for.
        info = f"{{.{lang} .numberLines}}" if ext == ".py" and lang else lang
        wrapped = f"{fence}{info}\n{raw}\n{fence}\n"
        out = subprocess.run(
            # +attributes: plain gfm doesn't parse the {.python .numberLines}
            # fence info used for .py, and silently emits an unhighlighted
            # <pre class="{.python"> block instead.
            [PANDOC, "-f", "gfm+attributes", "-t", "html", "-s", "--highlight-style", "breezedark", title_meta],
            input=wrapped, capture_output=True, text=True,
        )

    if content is None:
        if out.returncode != 0:
            content = f"<pre>{html.escape(out.stderr)}</pre>"
        else:
            m = re.search(r"<body>\n?(.*)</body>", out.stdout, re.DOTALL)
            content = m.group(1) if m else out.stdout
            # Wrap each rendered markdown table so only the table scrolls
            # horizontally on mobile instead of the whole page, or cells
            # getting squished by the global word-break:break-all rule.
            content = re.sub(r"(<table>.*?</table>)", r'<div class="doc-table-wrap">\1</div>',
                              content, flags=re.DOTALL)

    # Replace pandoc's title (just the basename) with the full
    # <root>/<dir>/.../<file> path as breadcrumbs - a bare filename like
    # README.md says nothing about where it lives. The folder emoji links
    # back to the explorer root, same as the other page headings, and each
    # directory segment links to its listing.
    crumbs = render_crumbs(root_name, rel)
    content = re.sub(r'(<h1 class="title">).*?(</h1>)',
                     lambda m: m.group(1) + crumbs + m.group(2),
                     content, count=1, flags=re.DOTALL)

    parent = os.path.dirname(rel)
    quoted = urllib.parse.quote(rel)
    name = os.path.basename(target)
    stats = (f'<p class="file-stats">{fmt_count(count_lines(target))} lines, '
             f'{fmt_count(count_chars(target))} chars, {human_size(file_size(target))}</p>')
    menu = (f'<div class="menu-bar">'
            f'<a class="copy" href="/browse/{root_name}/{urllib.parse.quote(parent)}" onclick="return goBack(event)">&larr; back</a>'
            f'<span class="menu-right">'
            f'<button class="copy" onclick="copyRaw(\'/raw/{root_name}/{quoted}?include=\',this)">\U0001F4CB copy</button>'
            f'<a class="copy" href="/export/{root_name}/{quoted}">&#x1F4E4; export</a>'
            f'</span></div>{stats}')
    toc_html = render_python_toc(python_toc(raw)) if ext == ".py" else ""
    # pandoc's own title block (from --metadata=title=) renders the
    # filename as an <h1>, with the TOC right after it - put the menu
    # between the two instead of above everything, so it reads as
    # filename -> actions -> stats -> table of contents -> body.
    if "</header>" in content:
        content = content.replace("</header>", f"</header>{menu}{toc_html}", 1)
    else:
        content = menu + toc_html + content
    extra_head = MATH_MERMAID_HEAD if ext == ".md" else ""
    return render_page(f"explorer: {os.path.basename(target)}", "", f'<div class="doc">{content}</div>', extra_head=extra_head)


def render_raw(root_name, rel, include=None):
    target = safe_path(root_name, rel)
    if not target or not os.path.isfile(target):
        return None
    return bundle(root_name, target, include=include)


def walk_relpaths(target, root):
    """Root-relative path for every non-hidden file under target,
    recursively - just names, no stat/read per file, so this stays fast
    even in a folder with huge (multi-GB) data files in it."""
    out = []
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for fn in filenames:
            if fn.startswith("."):
                continue
            full = os.path.join(dirpath, fn)
            out.append(os.path.relpath(full, root))
    return sorted(out)


def build_zip(root_name, rel, include=None, expand_links=False):
    root = load_roots().get(root_name)
    target = safe_path(root_name, rel)
    if not target or not os.path.isdir(target):
        return None

    selected = {
        relpath for relpath in walk_relpaths(target, root)
        if include is None or relpath in include
    }
    if expand_links:
        # Depth-1 only, same convention as the single-file export's own
        # bundle() - a selected .md file's own linked docs get pulled in
        # too, but links found inside THOSE aren't followed further.
        extra = set()
        for relpath in selected:
            if relpath.lower().endswith(".md"):
                abs_path = os.path.join(root, relpath)
                extra.update(link_rel for link_rel, _, _, _ in linked_files(root_name, abs_path))
        selected |= extra

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for relpath in sorted(selected):
            abs_path = os.path.join(root, relpath)
            rel_to_target = os.path.relpath(abs_path, target)
            # A depth-1 linked file can live outside the folder being
            # zipped (e.g. a sibling directory) - keep those out of the
            # main tree instead of writing a "../"-escaping zip entry.
            arcname = ("_referenced/" + os.path.relpath(abs_path, root)
                       if rel_to_target.startswith("..") else rel_to_target)
            zf.write(abs_path, arcname)
    return buf.getvalue()


def render_export(root_name, rel):
    target = safe_path(root_name, rel)
    if target and os.path.isdir(target):
        return render_export_dir(root_name, rel, target)
    return render_export_file(root_name, rel, target)


def render_export_dir(root_name, rel, target):
    rel = rel.rstrip("/")
    name = rel.split("/")[-1] if rel else root_name
    quoted = urllib.parse.quote(rel)

    # The file list (and each file's size) loads incrementally via JS
    # after the page renders, rather than being computed here - some of
    # these folders hold many GB-sized data files, and scanning them all
    # synchronously before the page can even load is what used to freeze
    # the whole (single-threaded) server for every other open tab too.
    parent = os.path.dirname(rel)
    menu = (f'<div class="menu-bar">'
            f'<a class="copy" href="/browse/{root_name}/{urllib.parse.quote(parent)}">&larr; back</a>'
            f'<span class="menu-right">'
            f'<span class="menu-label">include:</span>'
            f'<button class="copy" onclick="setAllChecked(true)">all</button>'
            f'<button class="copy" onclick="setAllChecked(false)">none</button>'
            f'</span></div>')
    body = f"""
<h2 class="page-title"><a href="/" style="text-decoration:none">&#x1F4C1;</a> {html.escape(name)}/</h2>
{menu}
<p id="export-progress" class="file-stats">loading file list...</p>
<form id="export-form" data-base-lines="0" data-base-chars="0" data-base-bytes="0" data-size-only="1">
<table id="export-table"><tr><th></th><th>name</th><th>size</th></tr></table>
</form>
<p id="export-total" class="file-stats"></p>
<p class="export-actions">
<button class="copy" onclick="exportDownload('/zip/{root_name}/{quoted}','export-form','{html.escape(name)}.zip')">⬇ download zip</button>
<button class="copy" onclick="exportDownload('/zip/{root_name}/{quoted}','export-form','{html.escape(name)}.zip','&expand=1')">⬇ download zip (link depth=1)</button>
</p>
<script>loadExportDir('{root_name}','{quoted}');</script>
"""
    return render_page(f"explorer: export {name}/", "", body)


def render_export_file(root_name, rel, target):
    if not target or not os.path.isfile(target):
        return None
    name = os.path.basename(target)
    quoted = urllib.parse.quote(rel)
    base_lines = count_lines(target)
    base_chars = count_chars(target)
    base_bytes = file_size(target)
    linked = linked_files(root_name, target) if name.lower().endswith(".md") else []

    rows = "".join(
        f'<tr><td><input type="checkbox" value="{html.escape(l)}" data-lines="{lines or 0}" data-chars="{chars or 0}" '
        f'data-bytes="{size}" checked onchange="updateExportTotal()"></td>'
        f'<td>{html.escape(l)}</td><td>{fmt_count(lines)}</td><td>{fmt_count(chars)}</td><td>{human_size(size)}</td></tr>'
        for l, lines, chars, size in linked
    )
    form_attrs = f'data-base-lines="{base_lines or 0}" data-base-chars="{base_chars or 0}" data-base-bytes="{base_bytes}"'
    table = (f'<form id="export-form" {form_attrs}>'
             f'<table><tr><th></th><th>name</th><th>lines</th><th>chars</th><th>size</th></tr>{rows}</table></form>'
             if linked else
             f'<p>(no quoted files)</p><form id="export-form" {form_attrs}></form>')

    menu = (f'<div class="menu-bar">'
            f'<a class="copy" href="/view/{root_name}/{quoted}">&larr; back</a>'
            f'<span class="menu-right">'
            f'<span class="menu-label">include:</span>'
            f'<button class="copy" onclick="setAllChecked(true)">all</button>'
            f'<button class="copy" onclick="setAllChecked(false)">none</button>'
            f'</span></div>')
    body = f"""
<h2 class="page-title"><a href="/" style="text-decoration:none">&#x1F4C1;</a> {html.escape(name)}</h2>
{menu}
<p class="file-stats">this file: {fmt_count(base_lines)} lines, {fmt_count(base_chars)} chars, {human_size(base_bytes)}</p>
{table}
<p id="export-total" class="file-stats"></p>
<script>updateExportTotal();</script>
<p class="export-actions">
<button class="copy" onclick="exportCopy('/raw/{root_name}/{quoted}','export-form',this)">\U0001F4CB copy</button>
<button class="copy" onclick="exportDownload('/raw/{root_name}/{quoted}','export-form','{html.escape(name)}')">⬇ download md</button>
</p>
"""
    return render_page(f"explorer: export {name}", "", body)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        split = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(split.path)
        # keep_blank_values=True: an explicit "?include=" (nothing checked)
        # must stay distinguishable from no "include" param at all (plain
        # /raw/ with no filtering) - parse_qs drops blank values otherwise,
        # which silently turned "include nothing" into "include everything".
        query = urllib.parse.parse_qs(split.query, keep_blank_values=True)
        if path.startswith("/raw/"):
            root_name, rel = split_root(path[len("/raw/"):])
            include = query.get("include", [None])[0]
            include_set = set(include.split(",")) if include else (set() if include == "" else None)
            text = render_raw(root_name, rel, include=include_set)
            if text is None:
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"not found")
                return
            encoded = text.encode()
            action = "copy" if query.get("action", [""])[0] == "copy" else "export"
            log_audit(action, root_name, rel)
            self.send_response(200)
            self.send_header("Content-Type", "text/markdown; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)
            return
        elif path.startswith("/file/"):
            root_name, rel = split_root(path[len("/file/"):])
            target = safe_path(root_name, rel)
            if not target or not os.path.isfile(target):
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"not found")
                return
            ctype = mimetypes.guess_type(target)[0] or "application/octet-stream"
            file_len = os.path.getsize(target)
            range_header = self.headers.get("Range")
            if range_header:
                # <video> needs Range/206 support to seek - without it,
                # scrubbing past the already-buffered portion silently fails.
                m = re.match(r"bytes=(\d*)-(\d*)", range_header)
                start = int(m.group(1)) if m and m.group(1) else 0
                end = int(m.group(2)) if m and m.group(2) else file_len - 1
                end = min(end, file_len - 1)
                with open(target, "rb") as f:
                    f.seek(start)
                    data = f.read(end - start + 1)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_len}")
            else:
                with open(target, "rb") as f:
                    data = f.read()
                self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        elif path.startswith("/export-list/"):
            root_name, rel = split_root(path[len("/export-list/"):])
            target = safe_path(root_name, rel)
            root = load_roots().get(root_name)
            paths = walk_relpaths(target, root) if target and os.path.isdir(target) else []
            data = json.dumps(paths).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        elif path.startswith("/export-meta/"):
            root_name = path[len("/export-meta/"):]
            metas = []
            for relpath in query.get("files", [""])[0].split(","):
                if not relpath:
                    continue
                full = safe_path(root_name, relpath)
                if full and os.path.isfile(full):
                    metas.append({"path": relpath, "size": file_size(full)})
            data = json.dumps(metas).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        elif path.startswith("/zip/"):
            root_name, rel = split_root(path[len("/zip/"):])
            include = query.get("include", [None])[0]
            include_set = set(include.split(",")) if include else (set() if include == "" else None)
            expand_links = query.get("expand", ["0"])[0] == "1"
            data = build_zip(root_name, rel, include=include_set, expand_links=expand_links)
            if data is None:
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"not found")
                return
            name = rel.rstrip("/").split("/")[-1] if rel.rstrip("/") else root_name
            log_audit("export", root_name, rel)
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Disposition", f'attachment; filename="{name}.zip"')
            self.end_headers()
            self.wfile.write(data)
            return
        elif path.startswith("/view/"):
            root_name, rel = split_root(path[len("/view/"):])
            # Links in the md content can point at a directory (not a
            # specific file) - /view/ only knows how to render files, so
            # send those over to /browse/ instead of 404ing.
            target = safe_path(root_name, rel)
            if target and os.path.isdir(target):
                self.send_response(302)
                self.send_header("Location", f"/browse/{root_name}/" + urllib.parse.quote(rel.rstrip("/")))
                self.end_headers()
                return
            body = render_view(root_name, rel)
        elif path.startswith("/export/"):
            root_name, rel = split_root(path[len("/export/"):])
            body = render_export(root_name, rel)
        elif path.startswith("/browse/"):
            root_name, rel = split_root(path[len("/browse/"):])
            op_error = query.get("op_error", [None])[0]
            body = render_listing(root_name, rel, op_error=op_error)
        elif path.startswith("/search/"):
            root_name, rel = split_root(path[len("/search/"):])
            q = query.get("q", [""])[0]
            body = render_search(root_name, rel, q)
        elif path == "/roots/suggest":
            partial = query.get("q", [""])[0]
            data = json.dumps(suggest_paths(partial)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        elif path.startswith("/roots/remove/"):
            name = urllib.parse.unquote_plus(path[len("/roots/remove/"):])
            if name != "trash":
                roots = load_roots()
                roots.pop(name, None)
                save_roots(roots)
            self.send_response(302)
            self.send_header("Location", "/")
            self.end_headers()
            return
        elif path == "/" or path == "":
            body = render_roots()
        elif path == "/audit":
            body = render_audit()
        else:
            body = None

        if body is None:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"not found")
            return

        encoded = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_POST(self):
        if self.path.startswith("/upload-raw/"):
            # One file per request, body = the raw file bytes (sent by
            # startUpload() in the page JS). Streamed to a temp file in 1MB
            # chunks rather than read into memory whole, then renamed into
            # place so an aborted upload never leaves a truncated file.
            parsed = urllib.parse.urlsplit(self.path)
            root_name, rel = split_root(urllib.parse.unquote(parsed.path[len("/upload-raw/"):]))
            name = os.path.basename(urllib.parse.parse_qs(parsed.query).get("name", [""])[0])
            target_dir = safe_path(root_name, rel)
            length = int(self.headers.get("Content-Length", 0))

            def reply(code, msg):
                self.send_response(code)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(msg.encode())
                self.close_connection = True

            if length > MAX_UPLOAD_BYTES:
                return reply(413, "file too large (max 1GB)")
            if not name or name in (".", "..") or not target_dir or not os.path.isdir(target_dir):
                return reply(400, "bad target")
            dest = os.path.join(target_dir, name)
            tmp = os.path.join(target_dir, f".{name}.uploading")
            remaining = length
            try:
                with open(tmp, "wb") as f:
                    while remaining > 0:
                        chunk = self.rfile.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise ConnectionError("client disconnected")
                        f.write(chunk)
                        remaining -= len(chunk)
                os.replace(tmp, dest)
            except (OSError, ConnectionError) as e:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                try:
                    reply(500, str(e))
                except OSError:
                    pass
                return
            log_audit("upload", root_name, f"{rel}/{name}" if rel else name)
            return reply(200, "ok")
        if self.path.startswith("/upload/"):
            root_name, rel = split_root(urllib.parse.unquote(self.path[len("/upload/"):]))
            target_dir = safe_path(root_name, rel)
            length = int(self.headers.get("Content-Length", 0))
            if length > MAX_UPLOAD_BYTES:
                self.send_response(413)
                self.end_headers()
                self.wfile.write(b"file too large (max 1GB)")
                return
            body = self.rfile.read(length)
            m = re.search(r'boundary=([^;]+)', self.headers.get("Content-Type", ""))
            if target_dir and os.path.isdir(target_dir) and m:
                for filename, data in parse_multipart_files(body, m.group(1).strip('"'))[:10]:
                    with open(os.path.join(target_dir, filename), "wb") as f:
                        f.write(data)
                    log_audit("upload", root_name, f"{rel}/{filename}" if rel else filename)
            self.send_response(302)
            self.send_header("Location", f"/browse/{root_name}/" + urllib.parse.quote(rel.rstrip("/")))
            self.end_headers()
            return
        if self.path.startswith("/delete/"):
            root_name, rel = split_root(urllib.parse.unquote(self.path[len("/delete/"):]))
            delete_file(root_name, rel)
            parent = os.path.dirname(rel.rstrip("/"))
            self.send_response(302)
            self.send_header("Location", f"/browse/{root_name}/" + urllib.parse.quote(parent))
            self.end_headers()
            return
        if self.path.startswith("/rename/"):
            root_name, rel = split_root(urllib.parse.unquote(self.path[len("/rename/"):]))
            length = int(self.headers.get("Content-Length", 0))
            data = self.rfile.read(length).decode()
            form = urllib.parse.parse_qs(data)
            new_name = form.get("new_name", [""])[0]
            error = rename_file(root_name, rel, new_name)
            parent = os.path.dirname(rel.rstrip("/"))
            location = f"/browse/{root_name}/" + urllib.parse.quote(parent)
            if error:
                location += "?op_error=" + urllib.parse.quote("rename failed: " + error)
            self.send_response(302)
            self.send_header("Location", location)
            self.end_headers()
            return
        if self.path.startswith("/newfile/"):
            root_name, rel = split_root(urllib.parse.unquote(self.path[len("/newfile/"):]))
            length = int(self.headers.get("Content-Length", 0))
            data = self.rfile.read(length).decode()
            form = urllib.parse.parse_qs(data)
            name = form.get("name", [""])[0]
            error = create_file(root_name, rel, name)
            location = f"/browse/{root_name}/" + urllib.parse.quote(rel.rstrip("/"))
            if error:
                location += "?op_error=" + urllib.parse.quote("create failed: " + error)
            self.send_response(302)
            self.send_header("Location", location)
            self.end_headers()
            return
        if self.path.startswith("/newfolder/"):
            root_name, rel = split_root(urllib.parse.unquote(self.path[len("/newfolder/"):]))
            length = int(self.headers.get("Content-Length", 0))
            data = self.rfile.read(length).decode()
            form = urllib.parse.parse_qs(data)
            name = form.get("name", [""])[0]
            error = create_folder(root_name, rel, name)
            location = f"/browse/{root_name}/" + urllib.parse.quote(rel.rstrip("/"))
            if error:
                location += "?op_error=" + urllib.parse.quote("create folder failed: " + error)
            self.send_response(302)
            self.send_header("Location", location)
            self.end_headers()
            return
        if self.path == "/roots/add":
            length = int(self.headers.get("Content-Length", 0))
            data = self.rfile.read(length).decode()
            form = urllib.parse.parse_qs(data)
            path = form.get("path", [""])[0].strip()
            if path:
                add_root(path)
            self.send_response(302)
            self.send_header("Location", "/")
            self.end_headers()
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
