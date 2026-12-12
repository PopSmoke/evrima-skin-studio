"""Stretch temporary drag frames directly onto Studio's Windows canvas.

Resizing a camera draft into an ultrawide PIL image and transferring all
those pixels to Tk can take longer than rendering the model. GDI stretches
the smaller draft directly, leaving the Tk image untouched. A failed or
unavailable stretch falls back to Tk.
"""
import ctypes as C
from ctypes import wintypes as W
import struct


DCX_CACHE = 0x02
DCX_CLIPCHILDREN = 0x08
DCX_CLIPSIBLINGS = 0x10
SRCCOPY = 0x00CC0020


class CanvasStretch:
    def __init__(self):
        # Private function prototypes keep the renderer's ctypes calls isolated.
        user = C.WinDLL('user32')
        self.acquire = user.GetDCEx
        self.acquire.argtypes = (W.HWND, W.HANDLE, W.DWORD)
        self.acquire.restype = W.HDC
        self.release = user.ReleaseDC
        self.release.argtypes = (W.HWND, W.HDC)
        self.release.restype = C.c_int
        self.stretch = C.WinDLL('gdi32').StretchDIBits
        self.stretch.argtypes = (W.HDC, *(C.c_int,)*8, C.c_void_p, C.c_void_p, W.UINT, W.DWORD)
        self.stretch.restype = C.c_int

    def draw(self, canvas, image, size):
        if not canvas.winfo_ismapped() or image.mode != 'RGB':
            return False
        width,height = size
        if size != (canvas.winfo_width(),canvas.winfo_height()):
            return False
        hwnd = canvas.winfo_id()
        if not hwnd:
            return False
        # A top-down 32-bit bitmap keeps odd scanlines DWORD-aligned. Clip
        # siblings and children so the reference strip and tips stay visible.
        info = struct.pack('<IiiHHIIiiII',40,image.width,-image.height,1,32,0,0,0,0,0,0)
        pixels = image.tobytes('raw','BGRX')
        dc = self.acquire(hwnd,None,DCX_CACHE | DCX_CLIPCHILDREN | DCX_CLIPSIBLINGS)
        if not dc:
            return False
        try:
            copied = self.stretch(dc,0,0,width,height,0,0,*image.size,pixels,info,0,SRCCOPY)
            return copied > 0
        finally:
            self.release(hwnd,dc)
