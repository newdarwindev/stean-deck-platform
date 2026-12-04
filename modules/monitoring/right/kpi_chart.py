"""Paint the audited chart commands into an RGB buffer for GTK."""
import math
import sys
import cairo
from kpi_render import render


def pixels(model):
    width,height=1920,276
    surface=cairo.ImageSurface(cairo.FORMAT_RGB24,width,height)
    cr=cairo.Context(surface)
    cr.set_source_rgb(.06,.10,.14)
    cr.paint()
    for command in render(model):
        kind,color,x,y,a,*rest=command.split("\t")
        cr.set_source_rgb(*(int(color[i:i+2],16)/255 for i in (0,2,4)))
        x,y,a=map(float,(x,y,a))
        if kind=="rect":
            cr.rectangle(x,y,a,float(rest[0]))
            cr.fill()
        elif kind=="dot":
            cr.arc(x,y,a,0,2*math.pi)
            cr.fill()
        elif kind=="line":
            cr.move_to(x,y)
            cr.line_to(a,float(rest[0]))
            cr.stroke()
        elif kind in ("text","age"):
            cr.select_font_face("DejaVu Sans",cairo.FONT_SLANT_NORMAL,
                                cairo.FONT_WEIGHT_BOLD if rest[0]=="1" else cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(a)
            cr.move_to(x,y)
            cr.show_text(rest[1] if kind=="text" else "Local fixture")
    surface.flush()
    data=bytes(surface.get_data())
    rgb=bytearray(width*height*3)
    for i,offset in enumerate((2,1,0) if sys.byteorder=="little" else (1,2,3)):
        rgb[i::3]=data[offset::4]
    return bytes(rgb),width,height
