#!/usr/bin/env python3
"""Rebuild the original GCM Launcher library assets (requires CairoSVG)."""
from pathlib import Path
import argparse
import cairosvg

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "defaults" / "artwork"
BG, PANEL, PALE, MINT = "#101722", "#192636", "#F4F7FB", "#64ECC5"

def rect(x, y, w, h, r, fill):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"/>'

def at(x, y, s, art):
    return f'<g transform="translate({x} {y}) scale({s})">{art}</g>'

def mark():
    tracks = '<path d="M28 34h72M28 64h72M28 94h72" fill="none" stroke="#567181" stroke-width="7" stroke-linecap="round"/>'
    knobs = "".join(rect(x-13,y-9,26,18,7,MINT) for x,y in ((51,34),(81,64),(57,94)))
    return rect(0,0,128,128,29,PANEL) + tracks + knobs

def letters(stroke=PALE):
    return f'<path d="M54 13H29Q10 13 10 32V56Q10 75 29 75H53V48H37 M125 13H99Q80 13 80 32V56Q80 75 99 75H125 M152 75V13L185 49L218 13V75" fill="none" stroke="{stroke}" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>'

def base(w,h,cx,cy,rx,ry,glow="#1C3240"):
    return (f'<defs><clipPath id="edge-{w}"><rect width="{w}" height="{h}"/></clipPath><radialGradient id="light-{w}"><stop stop-color="{glow}"/><stop offset="1" stop-color="{BG}"/></radialGradient></defs>'
            + rect(0,0,w,h,0,BG)
            + f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="url(#light-{w})" clip-path="url(#edge-{w})"/>')

def detail_mark():
    return ('<rect x="0" y="0" width="400" height="400" rx="92" fill="#1A2A38" stroke="#304C57" stroke-width="3"/>'
            '<path d="M75 109h250M75 200h250M75 291h250" fill="none" stroke="#3D5B67" stroke-width="15" stroke-linecap="round"/>'
            + "".join(rect(x-38,y-24,76,48,17,MINT) for x,y in ((149,109),(251,200),(171,291))))

def svg(w,h,body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">{body}</svg>'

def label(text, x, y, size=19):
    return f'<text x="{x}" y="{y}" font-family="DejaVu Sans, sans-serif" font-size="{size}" letter-spacing="2" fill="#B3C5D2">{text}</text>'

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--preview", type=Path)
    args=p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    portrait=base(600,900,300,397,440,519) + at(178,207,1.90625,mark()) + at(177,532,1.08,letters())
    landscape=base(920,430,431,208,550,302) + at(187,124,1.421875,mark()) + at(414,158,1.42,letters())
    hero=base(3840,1240,2235,560,1330,890) + at(2030,354,1.025,detail_mark())
    logo=at(12,8,2.625,mark()) + at(414,61,3.81,letters())
    icon=at(0,0,2,mark())
    promo=base(1600,900,800,380,980,620) + at(682,213,1.84375,mark()) + at(663,502,1.2,letters())
    promo+= '<text x="800" y="673" text-anchor="middle" font-family="DejaVu Sans, sans-serif" font-size="23" letter-spacing="8" fill="#B3C5D2">GAME CHEATS MANAGER</text>'
    for name,w,h,body in (
        ("portrait",600,900,portrait),("landscape",920,430,landscape),("hero",3840,1240,hero),
        ("logo",1280,352,logo),("icon",256,256,icon),("promo",1600,900,promo)):
        cairosvg.svg2png(bytestring=svg(w,h,body).encode(),write_to=str(OUT/(name+".png")))
    if args.preview:
        board=rect(0,0,1200,800,0,"#0B1018")
        board+=label("GCM  /  STEAM LIBRARY ASSETS",40,50,24)
        board+=label("PORTRAIT",40,102)+label("LANDSCAPE",385,102)
        board+=at(40,120,.5,portrait)+at(385,120,.49,landscape)
        board+=label("HERO + LOGO",385,405) + at(385,424,.2,hero) + at(413,603,.168,logo)
        board+=label("SHORTCUT ICON",40,625)+at(40,645,.5,icon)
        cairosvg.svg2png(bytestring=svg(1200,800,board).encode(),write_to=str(args.preview))

if __name__=="__main__":
    main()
