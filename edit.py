#!/usr/bin/env python3
"""
HTML Deck Live Editor — WYSIWYG edits with Save + Render in browser.

Usage:
    python3 edit.py output/<deck>.html

Opens http://localhost:5050 with the deck.
- Text mode: click any text to edit (like Google Docs).
- Layout mode: drag/resize blocks (like PowerPoint).
- "Save" writes back to the HTML file.
- "Save + Render PNG" also rebuilds the slide_NN.png files.
"""

import http.server
import json
import socketserver
import subprocess
import sys
import webbrowser
from pathlib import Path

if len(sys.argv) < 2:
    print("Usage: python3 edit.py output/<deck>.html")
    sys.exit(1)

HTML_PATH = Path(sys.argv[1]).resolve()
if not HTML_PATH.exists():
    print(f"Not found: {HTML_PATH}")
    sys.exit(1)

ROOT = HTML_PATH.parent.parent  # project root (two levels up from the deck HTML)
SLIDES_DIR = HTML_PATH.parent / (HTML_PATH.stem + "_slides")
PORT = 5050

EDITOR_INJECT = r"""
<script data-bs-editor src="https://cdn.jsdelivr.net/npm/interactjs/dist/interact.min.js"></script>
<style data-bs-editor>
#bs-tb{position:fixed;top:14px;right:14px;z-index:99999;background:#061514;color:#fff;padding:10px 14px;border-radius:10px;font-family:-apple-system,sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.4);display:flex;gap:8px;align-items:center;flex-wrap:wrap;max-width:96vw}
#bs-tb strong{color:#5ECECB;font-size:12px;letter-spacing:.1em}
#bs-tb .sep{width:1px;height:22px;background:#2B8D8B;opacity:.5}
#bs-tb button{background:#2B8D8B;color:#fff;border:0;padding:7px 11px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;white-space:nowrap}
#bs-tb button:hover{background:#5ECECB;color:#061514}
#bs-tb button.on{background:#5ECECB;color:#061514}
#bs-tb select{background:#0D2625;color:#fff;border:1px solid #2B8D8B;padding:6px 8px;border-radius:6px;font-size:12px;cursor:pointer}
#bs-tb input[type=color]{width:30px;height:28px;padding:0;border:1px solid #2B8D8B;border-radius:6px;cursor:pointer;background:transparent}
#bs-tb label{font-size:11px;color:#A8C2C0;letter-spacing:.05em}
#bs-status{font-size:11px;color:#A8C2C0;min-width:120px;text-align:right;flex:1;min-width:100px}
body.bs-text [data-bs-edit]{outline:1px dashed rgba(43,141,139,.5);outline-offset:2px}
body.bs-text [data-bs-edit]:focus{outline:2px solid #5ECECB;background:rgba(94,206,203,.08)}
body.bs-layout [data-bs-block]{outline:1px dashed #5ECECB!important;cursor:move}
body.bs-layout [data-bs-block]:hover{outline:2px solid #2B8D8B!important}
.bs-target-pulse{outline:3px solid #F0AD4E!important;outline-offset:2px}
</style>
<div id="bs-tb">
  <strong>📝 DECK EDITOR</strong>
  <span class="sep"></span>
  <button id="bs-mode-text" class="on">✏️ Text</button>
  <button id="bs-mode-layout">📐 Layout</button>
  <span class="sep"></span>
  <label>Scope:</label>
  <select id="bs-scope" title="Apply font/color/family changes to selected text or whole element">
    <option value="selection">Selection</option>
    <option value="element">Element</option>
  </select>
  <button id="bs-font-dec" title="Decrease font size">A−</button>
  <button id="bs-font-inc" title="Increase font size">A+</button>
  <label>Font:</label>
  <select id="bs-font-family">
    <option value="">— keep —</option>
    <option value="'Pretendard',sans-serif">Pretendard</option>
    <option value="'Pretendard Variable',sans-serif">Pretendard Variable</option>
    <option value="'SF Pro Display',sans-serif">SF Pro</option>
    <option value="'Helvetica Neue',sans-serif">Helvetica Neue</option>
    <option value="Georgia,serif">Georgia</option>
    <option value="'SF Mono',Consolas,monospace">SF Mono</option>
  </select>
  <label>Color:</label>
  <input type="color" id="bs-color-fg" value="#0A1414" title="Text color">
  <label>BG:</label>
  <input type="color" id="bs-color-bg" value="#FFFFFF" title="Background color (Element scope only)">
  <span class="sep"></span>
  <button id="bs-undo" title="Undo last change (Cmd/Ctrl+Z)">↶ Undo</button>
  <button id="bs-save">💾 Save</button>
  <button id="bs-render" style="background:#5ECECB;color:#061514">🎨 Save + Render PNG</button>
  <button id="bs-pdf" style="background:#F0AD4E;color:#061514">📄 Export PDF</button>
  <span id="bs-status">ready</span>
</div>
<script data-bs-editor>
(function(){
  const body=document.body;
  const status=document.getElementById('bs-status');
  let mode='text';

  // mark draggable layout blocks — paper_slide content boxes
  document.querySelectorAll('.slide-frame').forEach(sf=>{
    sf.querySelectorAll('*').forEach(el=>{
      if(el.closest('#bs-tb')) return;
      if(el.children.length===0) return;
      // only block-ish elements
      const tag=el.tagName;
      if(tag==='SPAN'||tag==='STRONG'||tag==='EM'||tag==='B'||tag==='I'||tag==='A') return;
      el.setAttribute('data-bs-block','');
    });
  });

  // protect toolbar from designMode editing
  document.getElementById('bs-tb').setAttribute('contenteditable','false');

  // mode toggles — text mode uses designMode (everything editable)
  const bT=document.getElementById('bs-mode-text');
  const bL=document.getElementById('bs-mode-layout');
  function setMode(m){
    mode=m;
    if(m==='text'){
      body.classList.add('bs-text');body.classList.remove('bs-layout');
      bT.classList.add('on');bL.classList.remove('on');
      document.designMode='on';
    } else {
      body.classList.add('bs-layout');body.classList.remove('bs-text');
      bL.classList.add('on');bT.classList.remove('on');
      document.designMode='off';
    }
  }
  bT.onclick=()=>setMode('text');
  bL.onclick=()=>setMode('layout');
  setMode('text');

  // interact.js drag + resize — gate via mode check
  if(window.interact){
    interact('[data-bs-block]').draggable({
      listeners:{
        start(e){
          if(mode!=='layout'){e.interaction.stop();return}
          snapshot('drag');
          e.target.style.position=e.target.style.position||'relative';
        },
        move(e){
          if(mode!=='layout') return;
          const t=e.target;
          const x=(parseFloat(t.getAttribute('data-x'))||0)+e.dx;
          const y=(parseFloat(t.getAttribute('data-y'))||0)+e.dy;
          t.style.transform=`translate(${x}px,${y}px)`;
          t.setAttribute('data-x',x);t.setAttribute('data-y',y);
        }
      }
    }).resizable({
      edges:{left:true,right:true,bottom:true,top:true},
      margin:8,
      listeners:{
        start(e){if(mode!=='layout'){e.interaction.stop();return}snapshot('resize')},
        move(e){
          if(mode!=='layout') return;
          const t=e.target;
          let x=parseFloat(t.getAttribute('data-x'))||0;
          let y=parseFloat(t.getAttribute('data-y'))||0;
          t.style.width=e.rect.width+'px';
          t.style.height=e.rect.height+'px';
          x+=e.deltaRect.left;y+=e.deltaRect.top;
          t.style.transform=`translate(${x}px,${y}px)`;
          t.setAttribute('data-x',x);t.setAttribute('data-y',y);
        }
      }
    });
  } else {
    status.textContent='⚠ interact.js failed to load (offline?)';
  }

  // save + render
  async function save(render){
    status.textContent='saving…';
    // clone, strip editor chrome
    const clone=document.documentElement.cloneNode(true);
    clone.querySelector('#bs-tb')?.remove();
    clone.querySelectorAll('[data-bs-editor]').forEach(n=>n.remove());
    clone.querySelectorAll('[contenteditable]').forEach(n=>n.removeAttribute('contenteditable'));
    clone.querySelectorAll('[data-bs-edit]').forEach(n=>n.removeAttribute('data-bs-edit'));
    clone.querySelectorAll('[data-bs-block]').forEach(n=>n.removeAttribute('data-bs-block'));
    clone.querySelectorAll('[data-x]').forEach(n=>n.removeAttribute('data-x'));
    clone.querySelectorAll('[data-y]').forEach(n=>n.removeAttribute('data-y'));
    // strip bs-text/bs-layout classes from body
    const cb=clone.querySelector('body');
    if(cb){cb.classList.remove('bs-text');cb.classList.remove('bs-layout')}
    const html='<!DOCTYPE html>\n'+clone.outerHTML;
    const r=await fetch('/save',{method:'POST',headers:{'Content-Type':'text/html'},body:html});
    if(!r.ok){status.textContent='save FAILED';return}
    status.textContent='saved ✓';
    if(render){
      status.textContent='rendering PNGs…';
      const rr=await fetch('/render',{method:'POST'});
      const j=await rr.json();
      status.textContent=j.ok?`PNGs rendered (${j.slides}) ✓`:'render FAILED';
    }
  }
  document.getElementById('bs-undo').onclick=undo;
  document.getElementById('bs-save').onclick=()=>save(false);
  document.getElementById('bs-render').onclick=()=>save(true);

  // Export PDF — request server to render PNGs then build PDF from the slide_*.png files
  document.getElementById('bs-pdf').onclick=async()=>{
    status.textContent='saving + rendering PNGs…';
    await save(true);
    status.textContent='building PDF…';
    const r=await fetch('/pdf',{method:'POST'});
    if(!r.ok){status.textContent='PDF FAILED';return}
    const blob=await r.blob();
    const url=URL.createObjectURL(blob);
    const a=document.createElement('a');
    a.href=url;a.download='deck.pdf';a.click();
    URL.revokeObjectURL(url);
    status.textContent='PDF downloaded ✓';
  };

  // Scope selector + last hovered/clicked element tracking
  const scopeEl=document.getElementById('bs-scope');
  let lastTarget=null;
  document.addEventListener('mouseover',e=>{
    const t=e.target;
    if(t.closest('#bs-tb')) return;
    if(t.closest('.slide-frame')) lastTarget=t;
  });

  // ===== UNDO STACK =====
  // Snapshot deck HTML BEFORE each mutation (so undo restores pre-edit state).
  const deckEl=document.querySelector('.deck')||document.body;
  const undoStack=[];
  const UNDO_MAX=80;
  function snapshot(label){
    // Skip if identical to last snapshot
    const html=deckEl.innerHTML;
    if(undoStack.length && undoStack[undoStack.length-1].html===html) return;
    undoStack.push({html,label:label||'edit'});
    if(undoStack.length>UNDO_MAX) undoStack.shift();
    if(typeof updateUndoLabel==='function') updateUndoLabel();
  }
  function rebindAfterRestore(){
    // Re-mark layout blocks (innerHTML wipe stripped data-bs-block attrs)
    document.querySelectorAll('.slide-frame *').forEach(el=>{
      if(el.closest('#bs-tb')) return;
      if(el.children.length===0) return;
      const tag=el.tagName;
      if(tag==='SPAN'||tag==='STRONG'||tag==='EM'||tag==='B'||tag==='I'||tag==='A') return;
      el.setAttribute('data-bs-block','');
    });
    // designMode persists on document; nothing else needed for interact (delegated to data-bs-block)
  }
  function undo(){
    if(!undoStack.length){status.textContent='nothing to undo';return}
    const prev=undoStack.pop();
    deckEl.innerHTML=prev.html;
    rebindAfterRestore();
    if(typeof updateUndoLabel==='function') updateUndoLabel();
    status.textContent=`↶ undid: ${prev.label} · ${undoStack.length} left`;
  }
  function updateUndoLabel(){
    const btn=document.getElementById('bs-undo');
    if(btn) btn.textContent=`↶ Undo (${undoStack.length})`;
  }
  // Capture Cmd/Ctrl+Z (NOT Shift+Z which is redo)
  window.addEventListener('keydown',e=>{
    if((e.ctrlKey||e.metaKey)&&!e.shiftKey&&(e.key==='z'||e.key==='Z')){
      e.preventDefault();
      e.stopPropagation();
      undo();
    }
  },true);
  // Snapshot BEFORE text mutation. Coalesce bursts of typing into one snapshot.
  let textPending=false;
  function captureBeforeText(e){
    if(e.target.closest && e.target.closest('#bs-tb')) return;
    const sf=e.target.closest && e.target.closest('.slide-frame');
    if(!sf) return;
    if(textPending) return;
    snapshot('text');
    textPending=true;
    setTimeout(()=>{textPending=false},800);
  }
  document.addEventListener('beforeinput',captureBeforeText,true);
  // Fallback: also snapshot on focus-loss of any text node (catches drag-paste etc.)
  document.addEventListener('blur',e=>{
    if(e.target.closest && e.target.closest('.slide-frame') && !textPending){
      // no-op; beforeinput already covered it
    }
  },true);

  // Wrap selected range in a styled <span> so changes are SELECTION-scoped only
  function wrapSelectionInSpan(styleApplier){
    const sel=window.getSelection();
    if(!sel || !sel.rangeCount || sel.isCollapsed){
      return null;
    }
    const range=sel.getRangeAt(0);
    if(!range.commonAncestorContainer.parentElement?.closest('.slide-frame')) return null;
    const span=document.createElement('span');
    span.setAttribute('data-bs-span','');
    try{
      // Try simple surroundContents first (works for selections within one element)
      range.surroundContents(span);
    }catch(e){
      // Fall back: extract + insert (handles cross-element selections)
      const frag=range.extractContents();
      span.appendChild(frag);
      range.insertNode(span);
    }
    styleApplier(span);
    // Re-select the new span so further changes stack
    const newRange=document.createRange();
    newRange.selectNodeContents(span);
    sel.removeAllRanges();
    sel.addRange(newRange);
    return span;
  }

  function resolveElement(){
    const sel=window.getSelection();
    if(sel && sel.rangeCount){
      let n=sel.anchorNode;
      if(n && n.nodeType===3) n=n.parentElement;
      if(n && n.closest('.slide-frame')) return n;
    }
    return lastTarget;
  }

  // Apply style: scope='selection' → wrap range in span; scope='element' → set on element
  function applyStyle(prop, value){
    snapshot(`${prop}=${value}`);
    const scope=scopeEl.value;
    if(scope==='selection'){
      const span=wrapSelectionInSpan(s=>{s.style.setProperty(prop, value)});
      if(span){
        status.textContent=`${prop} → ${value} (selection)`;
        return true;
      }
      // No selection — fall through to element
    }
    const el=resolveElement();
    if(!el){status.textContent='⚠ select text or click an element first';return false}
    el.classList.add('bs-target-pulse');
    setTimeout(()=>el.classList.remove('bs-target-pulse'),600);
    el.style.setProperty(prop, value);
    status.textContent=`${prop} → ${value} (element)`;
    return true;
  }

  // Font size
  function adjustFont(delta){
    snapshot(`font ${delta>0?'+':''}${delta}`);
    const scope=scopeEl.value;
    if(scope==='selection'){
      const sel=window.getSelection();
      if(sel && sel.rangeCount && !sel.isCollapsed){
        // Read current size from anchor node's parent
        let n=sel.anchorNode;
        if(n && n.nodeType===3) n=n.parentElement;
        const cs=n?window.getComputedStyle(n):null;
        const cur=cs?parseFloat(cs.fontSize)||24:24;
        const next=Math.max(24,Math.round(cur+delta));
        wrapSelectionInSpan(s=>{s.style.fontSize=next+'px'});
        status.textContent=`font ${Math.round(cur)} → ${next}px (selection)`;
        return;
      }
    }
    const el=resolveElement();
    if(!el){status.textContent='⚠ select text or click element first';return}
    const cs=window.getComputedStyle(el);
    const cur=parseFloat(cs.fontSize)||24;
    const next=Math.max(24,Math.round(cur+delta));
    el.style.fontSize=next+'px';
    el.classList.add('bs-target-pulse');
    setTimeout(()=>el.classList.remove('bs-target-pulse'),600);
    status.textContent=`font ${Math.round(cur)} → ${next}px (element)`;
  }
  document.getElementById('bs-font-inc').onclick=()=>adjustFont(+4);
  document.getElementById('bs-font-dec').onclick=()=>adjustFont(-4);

  // Font-family
  document.getElementById('bs-font-family').onchange=e=>{
    const v=e.target.value;
    if(!v) return;
    applyStyle('font-family', v);
    e.target.value='';
  };

  // Text color
  document.getElementById('bs-color-fg').oninput=e=>{
    applyStyle('color', e.target.value);
  };

  // Background color (Element scope only — wrapping span with bg breaks layout)
  document.getElementById('bs-color-bg').oninput=e=>{
    const el=resolveElement();
    if(!el){status.textContent='⚠ click element first';return}
    snapshot(`bg=${e.target.value}`);
    el.style.background=e.target.value;
    el.classList.add('bs-target-pulse');
    setTimeout(()=>el.classList.remove('bs-target-pulse'),600);
    status.textContent=`bg → ${e.target.value} (element)`;
  };

  // Keyboard shortcuts: Ctrl/Cmd + Shift + > / <
  document.addEventListener('keydown',e=>{
    if(!(e.ctrlKey||e.metaKey)||!e.shiftKey) return;
    if(e.key==='>'||e.key==='.'){e.preventDefault();adjustFont(+4)}
    if(e.key==='<'||e.key===','){e.preventDefault();adjustFont(-4)}
  });
})();
</script>
"""


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass  # quiet

    def _send(self, code, ct, body):
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            html = HTML_PATH.read_text(encoding="utf-8")
            html = html.replace("</body>", EDITOR_INJECT + "\n</body>")
            self._send(200, "text/html; charset=utf-8", html.encode("utf-8"))
            return
        # serve sibling assets
        rel = self.path.lstrip("/").split("?")[0]
        fp = HTML_PATH.parent / rel
        if not fp.exists():
            fp = ROOT / rel
        if fp.exists() and fp.is_file():
            ext = fp.suffix.lower()
            mime = {".css": "text/css", ".js": "application/javascript",
                    ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml"}.get(ext, "application/octet-stream")
            self._send(200, mime, fp.read_bytes())
            return
        self.send_error(404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(n)
        if self.path == "/save":
            HTML_PATH.write_text(body.decode("utf-8"), encoding="utf-8")
            self._send(200, "application/json", b'{"ok":true}')
            return
        if self.path == "/pdf":
            try:
                # Always re-render PNGs from current HTML first so edits show up.
                subprocess.run(
                    ["python3", "render_per_slide.py", str(HTML_PATH), str(SLIDES_DIR)],
                    cwd=str(ROOT), check=True, capture_output=True
                )
                pngs = sorted(SLIDES_DIR.glob("slide_*.png"))
                if not pngs:
                    self._send(500, "text/plain", b"no PNGs")
                    return
                pdf_path = HTML_PATH.with_name(HTML_PATH.stem + "_pdf") / "deck.pdf"
                pdf_path.parent.mkdir(parents=True, exist_ok=True)
                # img2pdf: lossless raster, 16:9 1440×810pt page (matches 1920×1080 @ 96dpi).
                cmd = ["img2pdf"] + [str(p) for p in pngs] + ["--pagesize", "1440x810", "-o", str(pdf_path)]
                subprocess.run(cmd, check=True, capture_output=True)
                data = pdf_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Disposition", f'attachment; filename="{pdf_path.name}"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except Exception as e:
                self._send(500, "text/plain", str(e).encode())
            return
        if self.path == "/render":
            try:
                subprocess.run(
                    ["python3", "render_per_slide.py", str(HTML_PATH), str(SLIDES_DIR)],
                    cwd=str(ROOT), check=True, capture_output=True
                )
                count = len(list(SLIDES_DIR.glob("slide_*.png")))
                resp = json.dumps({"ok": True, "slides": count}).encode()
            except subprocess.CalledProcessError as e:
                resp = json.dumps({"ok": False, "err": e.stderr.decode("utf-8", "ignore")[:400]}).encode()
            self._send(200, "application/json", resp)
            return
        self.send_error(404)


def main():
    print(f"📝 HTML Deck Live Editor")
    print(f"   File:   {HTML_PATH}")
    print(f"   PNGs:   {SLIDES_DIR}")
    print(f"   URL:    http://localhost:{PORT}")
    print(f"   Stop:   Ctrl+C")
    try:
        webbrowser.open(f"http://localhost:{PORT}")
    except Exception:
        pass
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", PORT), Handler) as srv:
        srv.serve_forever()


if __name__ == "__main__":
    main()
