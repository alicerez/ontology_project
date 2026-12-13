"""Prepare the explicit pinned local release used by the verification service."""
import argparse,json
from pathlib import Path
from .releases import prepare_manifest

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=Path('verification_service/data/release.json'))
    args=parser.parse_args();manifest=prepare_manifest()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    temporary=args.output.with_suffix('.tmp')
    temporary.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    temporary.replace(args.output)
    print(json.dumps({'release_id':manifest['release_id'],'manifest':str(args.output)},ensure_ascii=False))
