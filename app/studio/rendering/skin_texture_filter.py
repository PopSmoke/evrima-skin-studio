"""Average display colors in linear light before uploading preview mip levels."""
import numpy as np


def mip_chain(image):
    if not isinstance(image,np.ndarray) or image.dtype!=np.uint8 or image.ndim!=3 or image.shape[2]!=4:
        raise ValueError('Mip source must be RGBA8')
    height,width=image.shape[:2]
    if any(n<1 or n>8192 or n&(n-1) for n in (height,width)):
        raise ValueError('Mip source must be power-of-two dimensions up to 8192')
    if not image.flags.c_contiguous:raise ValueError('Mip source must be contiguous')
    values=np.arange(256,dtype=np.float32)/np.float32(255)
    linear=np.where(values<=.04045,values/12.92,((values+.055)/1.055)**2.4)
    current=image
    yield current
    while max(current.shape[:2])>1:
        height,width=current.shape[:2];dy,dx=min(1,height-1),min(1,width-1)
        output=np.empty((max(1,height//2),max(1,width//2),4),np.uint8)
        for channel in range(3):
            plane=linear[current[...,channel]]
            average=(plane[::2,::2]+plane[::2,dx::2]+plane[dy::2,::2]+plane[dy::2,dx::2])*np.float32(.25)
            encoded=np.where(average<=.0031308,average*12.92,1.055*average**(1/2.4)-.055)
            output[...,channel]=np.rint(np.clip(encoded,0,1)*255).astype(np.uint8)
        # Alpha is a visibility weight, not opacity; never premultiply RGB by it.
        alpha=current[...,3].astype(np.uint16)
        output[...,3]=np.rint((alpha[::2,::2]+alpha[::2,dx::2]+alpha[dy::2,::2]+alpha[dy::2,dx::2])/4).astype(np.uint8)
        yield output
        current=output
