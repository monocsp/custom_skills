#!/usr/bin/env python3
"""Figma 단일 SVG export → 보충 manifest → AppIcons. 기존 카탈로그 자산은 그대로 보존한다.

프로젝트 루트: --root → DLP_ROOT → cwd 위 .dlp/config.json → cwd 위 Flutter 앱(pubspec.yaml+lib/). (project_paths.dart 와 같은 순서)
경로: .dlp/config.json 의 figma_snapshot_dir(기본 docs/figma-snapshots) · layout.design_system_root(기본 lib/design_system).
토큰: 스킬 폴더 .env 의 FIGMA_TOKEN, 없으면 환경변수.
"""
import argparse, json, os, re, urllib.request, urllib.parse
from datetime import datetime, timezone
from pathlib import Path
parser=argparse.ArgumentParser(); parser.add_argument('--file',required=True); parser.add_argument('--node',required=True); parser.add_argument('--name',required=True); parser.add_argument('--multicolor',action='store_true'); parser.add_argument('--root'); args=parser.parse_args()
if not re.fullmatch(r'[a-z][a-z0-9_]*',args.name): raise SystemExit('Invalid asset name')
def find_root():
    if args.root: return Path(args.root).resolve()
    if os.environ.get('DLP_ROOT'): return Path(os.environ['DLP_ROOT']).expanduser().resolve()
    here=Path.cwd().resolve()
    for d in (here,*here.parents):
        if (d/'.dlp/config.json').is_file(): return d
    for d in (here,*here.parents):
        if (d/'pubspec.yaml').is_file() and (d/'lib').is_dir() and not (d/'bin/figma_sync.dart').is_file(): return d
    raise SystemExit('프로젝트 루트를 못 찾음 — --root 또는 DLP_ROOT 를 준다')
root=find_root()
cfg={}
if (root/'.dlp/config.json').is_file(): cfg=json.loads((root/'.dlp/config.json').read_text(encoding='utf-8'))
snapshot_dir=root/(cfg.get('figma_snapshot_dir') or 'docs/figma-snapshots')
ds_root=root/((cfg.get('layout') or {}).get('design_system_root') or 'lib/design_system')
env={}
env_file=Path(__file__).resolve().parents[2]/'.env'   # figma-sync/.env (스킬 폴더, gitignored)
if env_file.is_file():
    for line in env_file.read_text().splitlines():
        if '=' in line and not line.startswith('#'):
            k,v=line.split('=',1);env[k.strip()]=v.strip().strip('\"').strip("'")
token=env.get('FIGMA_TOKEN') or os.environ.get('FIGMA_TOKEN')
if not token:raise SystemExit('FIGMA_TOKEN missing')
def request(path):
    req=urllib.request.Request('https://api.figma.com/v1/'+path,headers={'X-Figma-Token':token})
    with urllib.request.urlopen(req,timeout=60) as res:return json.load(res)
encoded=urllib.parse.quote(args.node,safe='')
node=request(f'files/{args.file}/nodes?ids={encoded}')['nodes'][args.node]['document']
url=request(f'images/{args.file}?ids={encoded}&format=svg')['images'][args.node]
if not url:raise SystemExit('SVG export returned null')
with urllib.request.urlopen(url,timeout=60) as res:data=res.read()
if b'<svg' not in data:raise SystemExit('Invalid SVG')
asset=root/f'assets/icons/{args.name}.svg';asset.write_bytes(data)
hash_value=0xcbf29ce484222325
for b in data:hash_value=((hash_value^b)*0x100000001b3)&0xffffffffffffffff
path=snapshot_dir/'icons.manifest.json';manifest=json.loads(path.read_text())
bbox=node['absoluteBoundingBox']
entry={'name':args.name,'nodeId':args.node,'setName':args.name,'variant':'default','format':'svg','tintable':not args.multicolor,'width':bbox['width'],'height':bbox['height'],'fnv1a':{'svg':f'{hash_value:016x}'},'sourceFile':args.file,'fetchedAt':datetime.now(timezone.utc).isoformat()}
manifest['icons']=[i for i in manifest['icons'] if i['name']!=args.name]+[entry];manifest['icons'].sort(key=lambda i:i['name'])
path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
catalog=ds_root/'app_icons.dart';previous=catalog.read_text();header=previous.split('abstract final class AppIcons {')[0]
# Preserve documentation and formatting of existing icon entries, including manual provenance.
existing={m.group(2):m.group(1) for m in re.finditer(r'((?:  ///[^\n]*\n)+  static const String\s+(\w+)\s*=[^;]+;\n)',previous)}
if len(existing)!=len(re.findall(r'  static const String\s+',previous)):
    raise SystemExit('Cannot preserve existing icon entries; refusing catalog rewrite')
rows=[]
for i in manifest['icons']:
    parts=i['name'].split('_');camel=parts[0]+''.join(s[:1].upper()+s[1:] for s in parts[1:])
    rows.append(existing.get(camel) or f"  /// `{i['name']}` ({i['format']}) — Figma node {i['nodeId']}\n  static const String {camel} = 'assets/icons/{i['name']}.{i['format']}';\n")
catalog.write_text(header+'abstract final class AppIcons {\n'+'\n'.join(rows)+'}\n')
print(f'Exported {args.name}: {bbox["width"]}x{bbox["height"]}, {len(data)} bytes')
