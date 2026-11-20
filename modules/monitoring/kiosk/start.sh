#!/bin/sh
exec xfce4-terminal --title='Isolated kiosk' --fullscreen -x watch -t -n 1 'printf "Isolated kiosk\n"; hostname; date -u; uptime'
