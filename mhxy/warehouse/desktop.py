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
        style=ttk.Style(frame)
        style.configure('Warehouse.Treeview',rowheight=46,font=('Microsoft YaHei',10))
        style.configure('Warehouse.Treeview.Heading',font=('Microsoft YaHei',10,'bold'))
        header=tk.Frame(frame,bg='#194e4c'); header.pack(fill='x',padx=12,pady=(12,6))
        tk.Label(header,text='仓库管理',bg='#194e4c',fg='white',font=('Microsoft YaHei',16,'bold')).pack(side='left',padx=12,pady=10)
        tk.Label(header,textvariable=self.status,bg='#194e4c',fg='white',wraplength=480).pack(side='right',padx=12)
        bar=ttk.Frame(frame); bar.pack(fill='x',padx=12,pady=6)
        ttk.Label(bar,text='角色名').pack(side='left'); self.entry=ttk.Entry(bar,textvariable=self.role,width=16); self.entry.pack(side='left',padx=6)
        ttk.Button(bar,text='开始录入',command=self.start).pack(side='left',padx=3); ttk.Button(bar,text='结束录入',command=self.stop).pack(side='left',padx=3)
        self.progress=tk.StringVar(value='本轮尚未录入'); ttk.Label(frame,textvariable=self.progress).pack(anchor='w',padx=12)
        self.seen=set(); progress=ttk.Frame(frame); progress.pack(fill='x',padx=12,pady=6)
        self.tiles=[]
        for i in range(20):
            tile=tk.Label(progress,text=str(i+1),bg='#e5eceb',fg='#194e4c',width=3,pady=5)
            tile.grid(row=i//10,column=i%10,sticky='ew',padx=2,pady=2); progress.columnconfigure(i%10,weight=1); self.tiles.append(tile)
        bar=ttk.Frame(frame); bar.pack(fill='x',padx=12,pady=6)
        ttk.Label(bar,text='跨角色查询').pack(side='left'); search=ttk.Entry(bar,textvariable=self.query); search.pack(side='left',fill='x',expand=True,padx=5); search.bind('<Return>',lambda e:self.refresh())
        ttk.Button(bar,text='刷新',command=self.refresh).pack(side='left'); ttk.Button(bar,text='批量命名 / 合并',command=self.rename).pack(side='left',padx=4); ttk.Button(bar,text='单格纠错/确认',command=self.correct).pack(side='left')
        panel=ttk.Frame(frame); panel.pack(fill='both',expand=True,padx=12,pady=(0,12))
        self.tree=ttk.Treeview(panel,columns=('role','page','slot','count'),show='tree headings',selectmode='extended',style='Warehouse.Treeview')
        self.tree.heading('#0',text='物品（点击箭头展开位置）'); self.tree.column('#0',width=240,minwidth=160)
        for col,title,width in [('role','角色',120),('page','仓库',65),('slot','格子',80),('count','占用格数',80)]:
            self.tree.heading(col,text=title); self.tree.column(col,width=width,anchor='center')
        scroll=ttk.Scrollbar(panel,orient='vertical',command=self.tree.yview); self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y'); self.tree.pack(side='left',fill='both',expand=True)
        self.tree.tag_configure('category',background='#eaf3f1',foreground='#194e4c')
        self.refresh()
    def refresh(self):
        opened={i for i in self.tree.get_children() if self.tree.item(i,'open')}
        selected=self.tree.selection(); self.tree.delete(*self.tree.get_children()); self.photos={}; self.locations={}
        groups={}
        for kind,name,blob,role,page,slot in self.store.db.execute('SELECT k.id,k.name,k.icon,s.role,s.page,s.slot FROM slots s JOIN kinds k ON k.id=s.kind WHERE k.name LIKE ? ORDER BY k.name,k.id,s.role,s.page,s.slot',('%'+self.query.get()+'%',)):
            groups.setdefault(kind,(name,blob,[]))[2].append((role,page,slot))
        for kind,(name,blob,locations) in groups.items():
            iid='kind:'+str(kind); self.photos[kind]=ImageTk.PhotoImage(Image.open(io.BytesIO(blob)).resize((36,36)))
            label=name if name!='未知物品' else '%s #%s'%(name,kind)
            self.tree.insert('', 'end',iid=iid,text=label,image=self.photos[kind],values=('', '', '',len(locations)),tags=('category',),open=iid in opened)
            for role,page,slot in locations:
                child='slot:'+str(kind)+':'+str(len(self.locations)); self.locations[child]=(role,page,slot,kind)
                self.tree.insert(iid,'end',iid=child,text='位置',values=(role,page,'%d行%d列'%(slot//5+1,slot%5+1),1))
        for iid in selected:
            if iid.startswith('kind:') and self.tree.exists(iid): self.tree.selection_add(iid)
    def update_progress(self):
        for i,tile in enumerate(self.tiles,1):
            tile.configure(bg='#194e4c' if i in self.seen else '#e5eceb',fg='white' if i in self.seen else '#194e4c')
    def rename(self):
        kinds=set()
        for iid in self.tree.selection():
            kinds.add(int(iid.split(':')[1]))
        if not kinds:return
        name=simpledialog.askstring('批量命名 / 合并','输入统一类别名称（同名类别将合并）',parent=self.frame)
        if not name or not name.strip():return
        if len(kinds)>1 and not messagebox.askyesno('确认合并','将选中的 %d 个类别合并为「%s」？'%(len(kinds),name),parent=self.frame):return
        try:self.store.rename_many(kinds,name)
        except ValueError as exc:messagebox.showerror('命名失败',str(exc),parent=self.frame)
        self.refresh()
    def correct(self):
        sel=self.tree.selection()
        if len(sel)!=1 or sel[0] not in self.locations:
            messagebox.showinfo('单格纠错','请展开物品并选择一个具体位置。',parent=self.frame);return
        role,page,slot,kind=self.locations[sel[0]]
        name=self.store.db.execute('SELECT name FROM kinds WHERE id=?',(kind,)).fetchone()[0]
        name=simpledialog.askstring('单格纠错/确认','输入正确物品名称',initialvalue=name,parent=self.frame)
        if not name:return
        try:self.store.correct(role,page,slot,name)
        except ValueError as exc:messagebox.showerror('纠错失败',str(exc),parent=self.frame)
        self.refresh()
    def start(self):
        if self.running:return
        if not self.role.get().strip():self.status.set('请先输入角色名');return
        self.running=True; self.entry.configure(state='disabled'); self.bound=None; self.previous=None; self.saved=None; self.seen=set(); self.update_progress(); self.progress.set('本轮尚未录入'); self.status.set('切回该角色游戏，打开物品仓库并手动翻页。'); self.tick()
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
        page=int(match[1]); self.bound=key; self.store.save(self.role.get().strip(),page,cells(im,origin)); self.saved=sig; self.seen.add(page); self.update_progress()
        self.progress.set('本轮 %d/20：'%len(self.seen)+'、'.join(map(str,sorted(self.seen))));self.status.set('已录入仓库%d，请继续翻页'%page);self.refresh()
