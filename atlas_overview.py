"""Thin a book network for display while retaining the reading IDs on every edge."""
import math
import zlib
from collections import defaultdict
from itertools import combinations

import numpy as np


def _angle(key):
    return zlib.crc32(key.encode()) / 2**32 * math.tau


def overview(seed):
    books = seed['nodes']
    known = {b['id'] for b in books}
    options = {}
    def offer(a, b, left, right, weight):
        if a == b or a not in known or b not in known:
            return
        if b < a:
            a,b,left,right = b,a,right,left
        key = (a,b)
        entry = (weight,int(left),int(right))
        if key not in options or entry < options[key]:
            options[key] = entry
    for a,b,left,right in seed['curated']:
        offer(a,b,left,right,-1)
    for _, members in seed['groups']:
        # A broad key can connect many titles. Prefer its rarer competitors
        # and cap expansions without leaving its books out of consideration.
        reps = {}
        for rid, wid in sorted(members):
            reps.setdefault(wid,rid)
        items = sorted(reps.items())
        if len(items) <= 18:
            pairs = combinations(items,2)
        else:
            pairs = ((item,items[(i+step)%len(items)]) for i,item in enumerate(items) for step in (1,3))
        for (a,left),(b,right) in pairs:
            offer(a,b,left,right,len(items))
    order = sorted(options,key=lambda k: (options[k][0],k))
    degree = defaultdict(int)
    selected = set()
    for limit in (1,2,3):
        for key in order:
            if key in selected:
                continue
            a,b=key
            if options[key][0]>=0 and (min(degree[a],degree[b])>=limit or max(degree[a],degree[b])>=8):
                continue
            selected.add(key)
            degree[a]+=1
            degree[b]+=1
    connected = sorted(w for w in known if degree[w])
    positions = {}
    if connected:
        idx={w:i for i,w in enumerate(connected)}
        n=len(connected)
        # Stable initial points keep the neighbourhood recognizable after new arrivals.
        xy=np.asarray([[math.cos(_angle(w)), math.sin(_angle(w))] for w in connected])
        xy*=np.asarray([.3+.7*_angle(w+' radius')/math.tau for w in connected])[:,None]
        ei,ej=np.asarray([(idx[a],idx[b]) for a,b in sorted(selected)],dtype=int).T
        # A coarse spatial grid approximates repulsion independently of corpus size.
        grid_n=26
        for tick in range(90):
            low=xy.min(axis=0)-.01
            high=xy.max(axis=0)+.01
            cells=((xy-low)/(high-low)*grid_n).astype(int).clip(0,grid_n-1)
            gid=cells[:,0]*grid_n+cells[:,1]
            counts=np.bincount(gid,minlength=grid_n**2)
            used=np.flatnonzero(counts)
            centers=np.column_stack([np.bincount(gid,xy[:,dim],minlength=grid_n**2)[used]/counts[used] for dim in (0,1)])
            force=-.16*xy
            for start in range(0,n,256):
                block=xy[start:start+256]
                delta=block[:,None,:]-centers[None,:,:]
                d2=np.einsum('ijk,ijk->ij',delta,delta)+.05
                force[start:start+len(block)]+=np.einsum('ij,ijk->ik',.027*counts[used]/d2,delta)
            attraction=(xy[ei]-xy[ej])*.6
            for dim in (0,1):
                force[:,dim]+=np.bincount(ej,attraction[:,dim],n)-np.bincount(ei,attraction[:,dim],n)
            mag=np.maximum(np.linalg.norm(force,axis=1),1e-8)
            step=np.minimum(.20*mag,.30*(1-tick/100))
            xy+=force*(step/mag)[:,None]
        xy-=xy.mean(axis=0)
        xy/=max(float(np.linalg.norm(xy,axis=1).max()),1e-6)
        positions.update((wid,xy[i]*.80) for i,wid in enumerate(connected))
    isolated=sorted(known-set(connected),key=_angle)
    # The outer annulus represents works without a displayed structural edge.
    for i,wid in enumerate(isolated):
        phase=_angle(wid+' radius')
        t=math.tau*(i+.2*math.sin(phase))/max(len(isolated),1)
        r=.84+.15*(_angle(wid+' distance')/math.tau)
        positions[wid]=(r*math.cos(t),r*math.sin(t))
    nodes=[{**b,'x':round(float(positions[b['id']][0]),4),
            'y':round(float(positions[b['id']][1]),4),'degree':degree[b['id']]} for b in books]
    edges=[dict(a=a,b=b,left=options[a,b][1],right=options[a,b][2]) for a,b in sorted(selected)]
    return dict(version=seed['version'],nodes=nodes,edges=edges,connected=len(connected))
