#!/usr/bin/env python3
"""Lua minifier for the loader page: strip comments and whitespace,
rename known local identifiers (never after "." or ":").

"text" is deliberately NOT in RENAMES: it is an LVGL table key, and
renaming it makes every label show the LVGL default Text. The builder
asserts text= survives and tx= never appears. String literals are
copied verbatim; long-bracket strings are not supported and the
template must not use them.
"""
import re

RENAMES={"read_all":"ra","write_file":"wf","status":"st","state":"sa","extra":"ex",
"hint":"hi","fail_prepare":"fp","ret_text":"rt","pstage":"pg","b64decode":"bd",
"ensure_elf":"ee","scan_lsmod":"sl","probe_byte":"pb","init_state":"iz",
"do_prepare":"dp","do_load":"dl","do_check":"dc","do_tap":"dt","on_tap":"ot",
"render":"rn","attached":"at","blabel":"bl","label":"lb","found":"fd","blank":"bk",
"MARK_LOAD":"ML","MARK_INIT":"MI","LSMOD":"LM","PFUSE":"PF","PTXT":"PT","FUSE":"FU",
"ELF_LEN":"EL","taps":"tp","busy":"bs","root":"ro","short":"sh","head":"he",
"line":"li","finish":"fi","POK":"PK","PUP":"PU","lvgl":"lv","btn":"bt","blabel":"bb","ui_ok":"uo",
"ui_err":"ue","lok":"lk","lerr":"le","bok":"bo","dok":"dk","dres":"dr","rok":"rk",
"rres":"rr","fok":"fk","mok":"mk","ret":"rt2","ELF_SUM":"ES","lzdecode":"lz","probe":"pr","blank2":"b2","cur":"cu","err":"er",
"cmd":"cm","path":"pa","why":"wh","mark":"ma","pc":"pc2","nav":"nv"}
def minify(s):
    out=[]
    for line in s.split("\n"):
        line=line.strip()
        if not line or line.startswith("--"): continue
        toks=[];i=0
        while i<len(line):
            c=line[i]
            if c in " \t": i+=1;continue
            if c in "\"'":
                j=i+1
                while line[j]!=c: j+=2 if line[j]=='\\' else 1
                toks.append(line[i:j+1]);i=j+1;continue
            if line.startswith("--",i): break
            m=re.match(r"[A-Za-z_][A-Za-z0-9_]*|0[xX][0-9a-fA-F]+|\d+\.?\d*|==|~=|<=|>=|\.\.|//|<<|>>|::|\S",line[i:])
            t=m.group(0);i+=len(t)
            if t in RENAMES and (not toks or toks[-1] not in ".:"): t=RENAMES[t]
            toks.append(t)
        r=""
        for t in toks:
            if r:
                a,b=r[-1],t[0]
                if (a.isalnum() or a=='_') and (b.isalnum() or b=='_'): r+=" "
                elif a in "-=<>~./:" and b in "-=<>~./:": r+=" "
                elif a.isdigit() and b=='.': r+=" "
                elif a=='.' and b.isdigit(): r+=" "
            r+=t
        out.append(r)
    r=""
    for t in out:
        if r and ((r[-1].isalnum() or r[-1]=="_") and (t[0].isalnum() or t[0]=="_")): r+=" "
        r+=t
    return r+"\n"
