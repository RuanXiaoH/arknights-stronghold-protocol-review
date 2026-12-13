import struct
class W(Exception): pass
class R:
    def __init__(s,b): s.b=b; s.o=0
    def u(s,f):
        f='!'+f; n=struct.calcsize(f)
        if s.o+n>len(s.b): raise W(f'eof@{s.o}')
        v=struct.unpack_from(f,s.b,s.o); s.o+=n; return v if len(v)>1 else v[0]
    def cnt(s):
        n=s.u('H')
        if n>len(s.b)-s.o: raise W(f'bad count {n}@{s.o-2}')
        return n
    def s(s):
        n=s.u('H'); v=s.b[s.o:s.o+n]
        if len(v)<n: raise W('str eof')
        s.o+=n; return v.decode('utf-8','replace')
    def ints(s): return [s.u('i') for _ in range(s.cnt())]
    def skip(s,n): s.o+=n

def runtime(r):
    out={}
    for _ in range(r.cnt()):
        uid,fin,conn,_x,hp,st,a,b,c,dmg=r.u('BBBBhBBBBi'); out[uid]=hp
    return out
def deployed(r):
    for _ in range(r.cnt()): r.u('i'); r.ints(); r.u('HBBB')
    for _ in range(r.cnt()): r.u('iH')
    r.skip(6*r.cnt()); r.skip(10*r.cnt()); r.skip(7*r.cnt())
def prep(r):
    seat,hp,rd=r.u('BhB'); r.u('7B')
    r.skip(5*r.cnt()); r.u('B'); deployed(r)
    for _ in range(r.cnt()):
        for _ in range(r.cnt()): r.s(); r.skip(2)
        r.s()
    r.skip(1)
    for _ in range(r.cnt()): r.u('i'); r.s(); r.u('B'); r.u('i'); r.u('B')
    r.skip(3*r.cnt()); r.u('B')
    for _ in range(r.cnt()):
        r.skip(5); r.s(); r.skip(4*r.cnt())
    for _ in range(r.cnt()): r.s(); r.u('i')
    r.s(); r.skip(13)
def spawn_group(r): eid=r.s(); r.u('b'); r.u('i'); return eid, r.ints()
def scene(b):
    r=R(b); _,state,rnd,_t=r.u('bBBq'); hp=runtime(r)
    for _ in range(r.cnt()): r.u('B'); r.s(); r.u('b'); r.u('B'); r.u('B')
    for _ in range(r.cnt()):
        for _ in range(r.cnt()): r.s(); r.u('BB')
        r.skip(2*r.cnt()); r.s(); r.skip(10)
    for _ in range(r.cnt()): prep(r)
    for _ in range(r.cnt()):
        r.u('B'); r.s(); r.skip(2)
        for _ in range(r.cnt()): r.u('B'); r.skip(r.u('H'))
    spawns={}
    for _ in range(r.cnt()):
        p=r.u('B'); spawns[p]=[spawn_group(r) for _ in range(r.cnt())]
    escaped=None
    for _ in range(r.cnt()):
        escaped=[]
        for _ in range(r.cnt()):
            owner=r.u('B'); eid=r.s(); inst=r.u('i'); tok=r.u('B'); sp=r.u('B'); escaped.append((owner,eid,inst,tok,sp))
        for _ in range(r.cnt()): r.u('B'); deployed(r); r.skip(7*r.cnt())
    for _ in range(r.cnt()):
        r.u('Bih')
        for _ in range(r.cnt()): r.u('B'); spawn_group(r)
        for _ in range(r.cnt()): r.u('B'); deployed(r)
    cost={}
    for _ in range(r.cnt()):
        u,c=r.u('Bh'); cost[u]=c
    return dict(state=state,round=rnd,hp=hp,spawns=spawns,escaped=escaped,cost=cost,rest=len(b)-r.o)
