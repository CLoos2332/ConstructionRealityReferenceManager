"""Plain-text, bounded WebVTT caption parsing for video research.

Captions are unverified speech-to-text, not observations of physical action.
"""
from __future__ import annotations
import html
import re

_TS = re.compile(r'^(?:(\d{1,2}):)?(\d{1,2}):(\d{2})[.,](\d{3})$')
_TAG = re.compile(r'<[^>]*>')


def parse_stamp(value):
    m=_TS.fullmatch(value.strip())
    if not m:return None
    hour=int(m.group(1) or 0)
    minute=int(m.group(2));second=int(m.group(3));milli=int(m.group(4))
    if minute>=60 or second>=60:return None
    return (hour*3600+minute*60+second)*1000+milli


def parse_webvtt(raw, limit=2000):
    """Return timecoded caption segments; deduplicate common rolling captions."""
    lines=raw.replace('\r\n','\n').replace('\r','\n').split('\n')
    results=[];pos=0
    while pos<len(lines) and len(results)<limit:
        line=lines[pos].strip()
        if '-->' not in line:
            pos+=1;continue
        start=parse_stamp(line.split('-->',1)[0]);end=parse_stamp(line.split('-->',1)[1].strip().split(' ',1)[0]);pos+=1
        content=[]
        while pos<len(lines) and lines[pos].strip() and '-->' not in lines[pos]:
            content.append(lines[pos]);pos+=1
        text=' '.join(content)
        text=html.unescape(_TAG.sub('',text))
        text=' '.join(text.split()).strip()
        if start is not None and end is not None and start<end and text:
            if not results or results[-1]['text']!=text:
                results.append({'time_ms':start,'end_ms':end,'text':text[:2000]})
    return results
