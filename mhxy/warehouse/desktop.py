import ctypes
from ctypes import wintypes
import io
import os
from pathlib import Path
import re
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
from PIL import Image, ImageTk
from ..capture import capture_region
from ..game import identity, caption
from ..ocr import create_engine, extract_texts
from .recognition import locate, cells, feature, distance
from .store import Store

class Warehouse:
    def __init__(self, frame):
        self.frame=frame
        self.store=Store(Path(os.environ.get('APPDATA') or Path.home())/'MHXY'/'warehouse.sqlite3')
        self.running=False; self.job=None; self.engine=None
        self.role=tk.StringVar(); self.status=tk.StringVar(value='输入角色名，开始后手动翻页；鼠标移出仓库格子。')
        self.query=tk.StringVar()
        bar=ttk.Frame(frame); bar.pack(fill='x',padx=8,pady=8)
        ttk.Label(bar,text='角色名').pack(side='left'); self.entry=ttk.Entry(bar,textvariable=self.role,width=16); self.entry.pack(side='left')
        ttk.Button(bar,text='开始录入',command=self.start).pack(side='left'); ttk.Button(bar,text='结束录入',command=self.stop).pack(side='left')
        ttk.Label(frame,textvariable=self.status,wraplength=650).pack(fill='x',padx=8)
        self.progress=tk.StringVar(); ttk.Label(frame,textvariable=self.progress,wraplength=650).pack(fill='x',padx=8)
        bar=ttk.Frame(frame); bar.pack(fill='x',padx=8,pady=5)
        ttk.Label(bar,text='跨角色查询').pack(side='left'); ttk.Entry(bar,textvariable=self.query).pack(side='left'); ttk.Button(bar,text='刷新',command=self.refresh).pack(side='left'); ttk.Button(bar,text='选中物品命名',command=self.rename).pack(side='left'); ttk.Button(bar,text='单格纠错/确认',command=self.correct).pack(side='left')
        self.tree=ttk.Treeview(frame,columns=('name','role','page','slot','kind'),show='headings',height=12)
        for col,title,width in [('name','物品',140),('role','角色',100),('page','仓库',55),('slot','格子',70),('kind','模板ID',60)]:
            self.tree.heading(col,text=title); self.tree.column(col,width=width)
        self.tree.pack(fill='both',expand=True,padx=8); self.tree.bind('<<TreeviewSelect>>',self.preview)
        self.icon=ttk.Label(frame); self.icon.pack(); self.refresh()
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for name,role,page,slot,kind in self.store.db.execute('SELECT k.name,s.role,s.page,s.slot,k.id FROM slots s JOIN kinds k ON k.id=s.kind WHERE k.name LIKE ? ORDER BY k.name,s.role,s.page,s.slot',('%'+self.query.get()+'%',)):
            self.tree.insert('', 'end',values=(name,role,page,'%d行%d列'%(slot//5+1,slot%5+1),kind))
    def preview(self,event=None):
        sel=self.tree.selection()
        if not sel:return
        kind=self.tree.item(sel[0],'values')[-1]
        blob=self.store.db.execute('SELECT icon FROM kinds WHERE id=?',(kind,)).fetchone()[0]
        self.photo=ImageTk.PhotoImage(Image.open(io.BytesIO(blob)).resize((80,80))); self.icon.configure(image=self.photo)
    def rename(self):
        sel=self.tree.selection()
        if not sel:return
        kind=self.tree.item(sel[0],'values')[-1]; name=simpledialog.askstring('物品命名','输入类别名称',parent=self.frame)
        if name and name.strip():
            try:self.store.rename(kind,name)
            except ValueError as exc:messagebox.showerror('命名失败',str(exc),parent=self.frame)
            self.refresh()
    def correct(self):
        sel=self.tree.selection()
        if not sel:return
        name,role,page,position,kind=self.tree.item(sel[0],'values')
        row,col=map(int,re.findall(r'\d+',position))
        name=simpledialog.askstring('单格纠错/确认','输入正确物品名称',initialvalue=name,parent=self.frame)
        if not name:return
        try:self.store.correct(role,int(page),(row-1)*5+col-1,name)
        except ValueError as exc:messagebox.showerror('纠错失败',str(exc),parent=self.frame)
        self.refresh()
    def start(self):
        if self.running:return
        if not self.role.get().strip():self.status.set('请先输入角色名');return
        self.running=True; self.entry.configure(state='disabled'); self.bound=None; self.previous=None; self.saved=None; self.seen=set(); self.progress.set('本轮尚未录入'); self.status.set('切回该角色游戏，打开物品仓库并手动翻页。'); self.tick()
    def stop(self):
        self.running=False
        if self.job is not None:self.frame.after_cancel(self.job);self.job=None
        self.entry.configure(state='normal'); self.status.set('录入已停止')
    def leave(self):
        self.stop();return True
    def tick(self):
        self.job=None
        if not self.running:return
        try:self.scan()
        except Exception as exc:self.status.set('扫描失败：'+str(exc));self.previous=None
        if self.running:self.job=self.frame.after(650,self.tick)
    def scan(self):
        user=ctypes.windll.user32; hwnd=user.GetForegroundWindow()
        if not identity(hwnd):self.previous=None;return
        key=(hwnd,caption(hwnd))
        if self.bound is not None and key!=self.bound:self.previous=None;self.status.set('游戏窗口或标题改变，请停止后重新选择角色');return
        rect=wintypes.RECT()
        if not user.GetWindowRect(hwnd,ctypes.byref(rect)):return
        im=capture_region(rect.left,rect.top,rect.right,rect.bottom); origin=locate(im)
        if origin is None:self.previous=None;return
        x,y=origin; label=im.crop((x+14,y-29,x+121,y-5)); grid=im.crop((x,y,x+253,y+202))
        # Cursor and tooltip can contaminate cells; require pointer outside grid.
        point=wintypes.POINT();user.GetCursorPos(ctypes.byref(point))
        if rect.left+x-10<=point.x<=rect.left+x+263 and rect.top+y-10<=point.y<=rect.top+y+212:self.previous=None;return
        import numpy as np
        sig=np.asarray(im.crop((x,y-30,x+253,y+202))).astype('int16')
        if self.previous is None or distance(sig,self.previous)>1.5:self.previous=sig;return
        if self.saved is not None and distance(sig,self.saved)<1.5:return
        if self.engine is None:self.engine=create_engine()
        result=self.engine(np.asarray(label.resize((label.width*3,label.height*3)))[:,:,::-1].copy())[0]
        text=''.join(extract_texts(result)).replace(' ',''); match=re.fullmatch(r'仓库(\d{1,2})',text)
        if not match or not 1<=int(match[1])<=20:self.status.set('无法确认仓库编号：'+text);return
        if user.GetForegroundWindow()!=hwnd or caption(hwnd)!=key[1]:self.previous=None;return
        page=int(match[1]); self.bound=key; self.store.save(self.role.get().strip(),page,cells(im,origin)); self.saved=sig; self.seen.add(page)
        self.progress.set('本轮 %d/20：'%len(self.seen)+'、'.join(map(str,sorted(self.seen))));self.status.set('已录入仓库%d，请继续翻页'%page);self.refresh()
