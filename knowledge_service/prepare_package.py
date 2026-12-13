import argparse
import json
from pathlib import Path
from .packages import prepare_package

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--packages', type=Path, default=Path('knowledge_service/data/packages'))
    parser.add_argument('--request-output', type=Path, default=Path('knowledge_service/data/import-request.json'))
    args = parser.parse_args()
    request = prepare_package(args.packages)
    args.request_output.parent.mkdir(parents=True, exist_ok=True)
    args.request_output.write_text(json.dumps(request, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(request, ensure_ascii=False))
