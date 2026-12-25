#!/usr/bin/env python3
"""Scores of n enrolled people against 16 frames at once: how the packing layouts compare (single key, CKKS).

Same parameters as the demo (N = 2^14, multiplicative depth 3, scale 2^50, 128-bit). The vectors are random unit
vectors, so only time and error are measured. Separate from the worker: it uses the OpenFHE Python package
(pip install openfhe==1.6.1.0.22.4) and one key, so its times are not comparable with tables 1 and 2.

Run on an otherwise idle machine. Usage: OMP_NUM_THREADS=2 run.py [repetitions, default 5]   (N=16 for a quick run)
"""
import json, os, statistics as st, sys, time
import numpy as np, openfhe as o
n,d,B,m=int(os.environ.get("N",192)),512,8192,16   # n: 등록자 수(16의 배수, 512 이하)
unit=lambda A: A/np.linalg.norm(A,axis=1,keepdims=True)
rng=np.random.default_rng(1)
X=unit(rng.normal(size=(n,d)))
R=5 if len(sys.argv)<2 else int(sys.argv[1])
p=o.CCParamsCKKSRNS(); p.SetBatchSize(B); p.SetMultiplicativeDepth(3); p.SetScalingModSize(50); p.SetSecurityLevel(o.SecurityLevel.HEStd_128_classic)
cc=o.GenCryptoContext(p)
for f in (o.PKESchemeFeature.PKE,o.PKESchemeFeature.KEYSWITCH,o.PKESchemeFeature.LEVELEDSHE,o.PKESchemeFeature.ADVANCEDSHE): cc.Enable(f)
print('ring',cc.GetRingDimension(),flush=True)
k=cc.KeyGen(); cc.EvalMultKeyGen(k.secretKey); cc.EvalRotateKeyGen(k.secretKey,[2**i for i in range(9)])
P=lambda v: cc.MakeCKKSPackedPlaintext(np.asarray(v,float).tolist())
E=lambda v: cc.Encrypt(k.publicKey,P(v))
def dec(c):
    r=cc.Decrypt(k.secretKey,c); r.SetLength(B); return np.array(r.GetRealPackedValue())
mask=np.zeros(B); mask[::d]=1; M=P(mask)
def fold(c):
    for i in range(9): c=cc.EvalAdd(c,cc.EvalRotate(c,2**i))
    return cc.EvalMult(c,M)
# databases
H=[E(X[b*16:(b+1)*16].ravel()) for b in range(n//16)]              # horizontal: 16 people per block
O=[E(np.tile(X[i],16)) for i in range(n)]                          # one person repeated 16 times
V1=[]; V16=[]
for c in range(d):
    v=np.zeros(B); v[:n]=X[:,c]; V1.append(E(v))
    v=np.zeros((16,512)); v[:,:n]=X[:,c]; V16.append(E(v.ravel()))  # block f holds the same column, for frame f
print('db ready',flush=True)
pool=unit(rng.normal(size=(200,d)))
res={}
def run(name,fn,truth):
    T=[];err=0
    for r in range(R):
        F=pool[rng.choice(len(pool),16,replace=False)]
        t=time.perf_counter(); S=fn(F); T.append(time.perf_counter()-t)
        err=max(err,np.abs(S-truth(F)).max())
    res[name]=dict(ms=1000*st.median(T),lo=1000*min(T),hi=1000*max(T),err=float(err)); print(name,res[name],flush=True)
one=lambda F:X@F[0]; allf=lambda F:(X@F.T)                        # n x 16
def horiz(F,enc):
    q=np.tile(F[0],16); q=E(q) if enc else P(q)
    return np.concatenate([dec(fold(cc.EvalMult(h,q)))[::d] for h in H])
def horiz16(F,enc):
    S=np.zeros((n,16))
    for s in range(16):
        q=np.roll(F,-s,axis=0).ravel(); q=E(q) if enc else P(q)
        for b,h in enumerate(H):
            v=dec(fold(cc.EvalMult(h,q)))[::d]
            for i in range(16): S[b*16+i,(i+s)%16]=v[i]
    return S
def person16(F,enc):
    q=F.ravel(); q=E(q) if enc else P(q)
    return np.array([dec(fold(cc.EvalMult(c,q)))[::d] for c in O])
def vert(F,enc,DB,sixteen):
    s=None
    if enc: Q=[E(np.repeat(F[:,c],512) if sixteen else np.full(B,F[0,c])) for c in range(d)]
    for c in range(d):
        if enc: t=cc.EvalMultNoRelin(DB[c],Q[c])
        elif sixteen: t=cc.EvalMult(DB[c],P(np.repeat(F[:,c],512)))
        else: t=cc.EvalMult(DB[c],float(F[0,c]))
        s=t if s is None else cc.EvalAdd(s,t)
    if enc: s=cc.Relinearize(s)
    v=dec(s); return v.reshape(16,512)[:,:n].T if sixteen else v[:n]
# no packing: one person per ciphertext, only the first 512 slots used, one frame
N1=[E(np.concatenate([X[i],np.zeros(B-d)])) for i in range(n)]
def fold0(c):
    for i in range(9): c=cc.EvalAdd(c,cc.EvalRotate(c,2**i))
    return c
def none1(F,enc):
    q=np.concatenate([F[0],np.zeros(B-d)]); q=E(q) if enc else P(q)
    return np.array([dec(fold0(cc.EvalMult(c,q)))[0] for c in N1])
run('no packing 1 frame, plain',lambda F:none1(F,0),one)
run('no packing 1 frame, enc',lambda F:none1(F,1),one)
run('horizontal 1 frame, plain',lambda F:horiz(F,0),one)
run('horizontal 1 frame, enc',lambda F:horiz(F,1),one)
run('horizontal 16 frames (16 shifted queries), plain',lambda F:horiz16(F,0),allf)
run('horizontal 16 frames (16 shifted queries), enc',lambda F:horiz16(F,1),allf)
run('one person x16, 16 frames, plain',lambda F:person16(F,0),allf)
run('one person x16, 16 frames, enc',lambda F:person16(F,1),allf)
run('vertical 1 frame, plain',lambda F:vert(F,0,V1,0),one)
run('vertical 16 frames, plain',lambda F:vert(F,0,V16,1),allf)
run('vertical 1 frame, enc',lambda F:vert(F,1,V1,0),one)
run('vertical 16 frames, enc',lambda F:vert(F,1,V16,1),allf)
HERE=os.path.dirname(os.path.abspath(__file__))
json.dump(dict(date=time.strftime('%Y-%m-%d %H:%M'),openfhe=o.__version__,people=n,repetitions=R,
               threads=os.environ.get('OMP_NUM_THREADS'),ring=cc.GetRingDimension(),results=res),
          open(os.path.join(HERE,'results.json'),'w'),indent=1)
s=lambda key: f"{res[key]['ms']/1000:.2f}"
out=['# 16 frames in one query: packing layouts','',
     f"- Date: {time.strftime('%Y-%m-%d %H:%M')}",
     f"- {n} enrolled people, 512-D random unit vectors, {R} repetitions per row, OMP_NUM_THREADS={os.environ.get('OMP_NUM_THREADS','unset')}",
     f"- OpenFHE Python package {o.__version__}, CKKS, ring dimension {cc.GetRingDimension()}, depth 3, scale 2^50, 128-bit, one key",
     '- A time covers building the query, the encrypted inner products and decryption. Median over the repetitions.','',
     '## Encrypted query, median seconds','',
     '| Layout | 1 frame | 16 frames |','| --- | ---: | ---: |',
     f"| No packing (one person per ciphertext; for 16 frames the person is repeated 16 times) | {s('no packing 1 frame, enc')} | {s('one person x16, 16 frames, enc')} |",
     f"| Horizontal (16 people per ciphertext; 16 frames take 16 shifted queries) | {s('horizontal 1 frame, enc')} | {s('horizontal 16 frames (16 shifted queries), enc')} |",
     f"| Vertical (one ciphertext per coordinate) | {s('vertical 1 frame, enc')} | {s('vertical 16 frames, enc')} |",'',
     '## All measurements','',
     '| Layout | Frames | Query | Median ms | Min ms | Max ms | Max error |','| --- | ---: | --- | ---: | ---: | ---: | ---: |']
for key,v in res.items():
    layout,query=key.rsplit(', ',1)
    frames='16' if '16 frames' in layout else '1'
    layout=layout.replace(' 1 frame','').replace(', 16 frames','').replace(' 16 frames','')
    out.append(f"| {layout} | {frames} | {'encrypted' if query=='enc' else 'plaintext'} | {v['ms']:.0f} | {v['lo']:.0f} | {v['hi']:.0f} | {v['err']:.2e} |")
out+=['','## Limits','',
      '- One key and no partial decryption: the times are not the query times of the three-company pipeline in tables 1 and 2.',
      '- Random vectors: no accuracy is measured, only time and the CKKS error against the plaintext inner product.',
      '- Latency depends on machine state. Compare the rows within one run.','']
open(os.path.join(HERE,'RESULTS.md'),'w').write('\n'.join(out))
print(open(os.path.join(HERE,'RESULTS.md')).read())
