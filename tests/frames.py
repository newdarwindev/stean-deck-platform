"""Measure outer rectangles from the X server (wmctrl offsets vary by WM)."""
import json
import re
import subprocess


def command(*args):
    return subprocess.check_output(args, text=True)


def frames():
    result = {}
    for row in command('wmctrl','-l').splitlines():
        fields = row.split(None,3)
        if len(fields)<4 or fields[1]=='-1':
            continue
        wid, workspace, _, title = fields
        info = command('xwininfo','-id',wid)
        ext = command('xprop','-id',wid,'_NET_FRAME_EXTENTS').partition('=')[2]
        if not ext:
            continue
        l,r,t,b = map(int,ext.split(','))
        x,y,w,h = [int(re.search(key+r':\s+(-?\d+)',info)[1]) for key in
                   ('Absolute upper-left X','Absolute upper-left Y','Width','Height')]
        result[title] = [int(workspace),x-l,y-t,w+l+r,h+t+b]
    return result


if __name__ == '__main__':
    print(json.dumps(frames(),sort_keys=True))
