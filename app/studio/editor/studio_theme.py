"""Reusable scoped styles for the native Studio tools."""
import tkinter as tk
from tkinter import ttk
from studio_workspace import PANEL,BG,SURFACE,SELECT,EDGE,TEXT,MINT
from PIL import Image, ImageTk

def install_styles(root):
    """Scope the dark controls to Studio tool windows so existing tools keep their theme."""
    style=ttk.Style(root)
    style.configure('Window.TFrame',background=PANEL)
    style.configure('Window.TLabel',background=PANEL,foreground=TEXT,font=('Segoe UI',10))
    style.configure('Window.TLabelframe',background=PANEL,bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE)
    style.configure('Window.TLabelframe.Label',background=PANEL,foreground=MINT,font=('Segoe UI',10,'bold'))
    style.configure('Window.TButton',foreground=TEXT,background=SURFACE,lightcolor=SURFACE,darkcolor=SURFACE,
                    bordercolor=SURFACE,relief='flat',padding=(6,5),font=('Segoe UI',10))
    style.map('Window.TButton',foreground=[('disabled','#8495a2')],background=[('active',EDGE)])
    style.configure('Window.TCheckbutton',background=PANEL,foreground=TEXT,indicatorbackground=BG,
                    indicatormargin=3,indicatorforeground=BG,indicatorcolor=MINT,font=('Segoe UI',10))
    style.map('Window.TCheckbutton',foreground=[('disabled','#728392'),('active',MINT)],
              background=[('active',PANEL)],indicatorbackground=[('selected',MINT)])
    for kind in ('TEntry','TCombobox'):
        name='Window.'+kind
        style.configure(name,background=SURFACE,foreground=TEXT,fieldbackground=BG,insertcolor=MINT,
                        bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE,arrowcolor=MINT,padding=4)
        style.map(name,foreground=[('readonly',TEXT)],fieldbackground=[('readonly',BG)],
                  selectbackground=[('readonly',BG)],selectforeground=[('readonly',TEXT)],background=[('active',EDGE)])
    style.configure('Window.TNotebook',background=PANEL,bordercolor=PANEL,tabmargins=(0,0,0,3))
    style.configure('Window.TNotebook.Tab',font=('Segoe UI',9),padding=(8,7),background=SURFACE,foreground=TEXT,
                    bordercolor=PANEL,lightcolor=PANEL,darkcolor=PANEL)
    style.map('Window.TNotebook.Tab',background=[('selected',SELECT),('active',EDGE)],foreground=[('selected',MINT)])
    style.configure('Window.Horizontal.TProgressbar',background=MINT,troughcolor=SURFACE,lightcolor=MINT,darkcolor=MINT,bordercolor=PANEL)
    style.configure('Window.TMenubutton',background=SURFACE,foreground=TEXT,arrowcolor=MINT,bordercolor=EDGE,lightcolor=SURFACE,darkcolor=SURFACE)
    style.map('Window.TMenubutton',background=[('active',EDGE)])


    style.configure('Window.Treeview',fieldbackground=BG,background=BG,foreground=TEXT,
                    rowheight=27,font=('Segoe UI',10),bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE)
    style.map('Window.Treeview',background=[('selected',SELECT)],foreground=[('selected',MINT)])
    style.configure('Window.Treeview.Heading',background=SURFACE,foreground=TEXT,relief='flat',
                    bordercolor=EDGE,lightcolor=SURFACE,darkcolor=SURFACE,padding=(3,5),font=('Segoe UI',10,'bold'))
    style.map('Window.Treeview.Heading',background=[('active',EDGE)])
    style.configure('Window.TRadiobutton',background=PANEL,foreground=TEXT,font=('Segoe UI',10))
    style.map('Window.TRadiobutton',background=[('active',PANEL)],foreground=[('selected',MINT)])
    style.configure('Window.TSeparator',background=EDGE)

def theme_widgets(parent):
    for widget in parent.winfo_children():
        if isinstance(widget,ttk.Scrollbar):
            if str(widget.cget('orient'))=='vertical':
                widget.configure(style='Studio.Vertical.TScrollbar')
        elif isinstance(widget,ttk.Widget) and not widget.cget('style'):
            widget.configure(style='Window.'+widget.winfo_class())
        elif isinstance(widget,tk.Text):
            widget.configure(bg=BG,fg=TEXT,insertbackground=MINT,selectbackground=SELECT,
                             relief='flat',font=('Segoe UI',10),padx=7,pady=5,highlightthickness=1,
                             highlightbackground=EDGE,highlightcolor=MINT)
        theme_widgets(widget)



def prepare_window(window, width, height, minimum=(940,640)):
    install_styles(window)
    window.configure(bg=PANEL)
    window.minsize(*minimum)
    window.geometry(f'{min(width,window.winfo_screenwidth()-35)}x{min(height,window.winfo_screenheight()-85)}')
    theme_widgets(window)


def fit_pair(window, image, controls):
    # Only the Tk presentation is scaled. Numerical comparisons and PNGs
    # still use the original pair of matched renderer frames.
    preview=image.copy()
    preview.thumbnail((max(320,(window.winfo_width()-54)//2),max(145,window.winfo_height()-controls)),Image.Resampling.LANCZOS)
    return ImageTk.PhotoImage(preview,master=window)
