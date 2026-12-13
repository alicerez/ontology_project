"""Reuse the pinned offline Sentence-BERT setup from the author's earlier project."""
from pathlib import Path
import threading
import hashlib
from importlib.metadata import version
from experiments.ncd import normalize

MODEL = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
REVISION = 'e8f8c211226b894fcb81acc59f3b34ba3efd5f42'
PROJECTION = 'official-ru-description-nfc-whitespace-v1'
DEFAULT_CACHE = (Path.home() / 'Documents/Codex/2026-09-27/2-bdui-opensource/work/model_cache')


class SentenceRanker:
    def __init__(self, cache=DEFAULT_CACHE):
        self.cache, self.model, self.lock = Path(cache), None, threading.RLock()
        self.loaded_fingerprint = None

    def fingerprint(self):
        snapshot=self.cache/('models--'+MODEL.replace('/','--'))/'snapshots'/REVISION
        names=('modules.json','config.json','config_sentence_transformers.json','sentence_bert_config.json',
               'special_tokens_map.json','tokenizer.json','tokenizer_config.json','sentencepiece.bpe.model',
               '1_Pooling/config.json','model.safetensors')
        files={}
        for name in names:
            with (snapshot/name).open('rb') as stream:files[name]=hashlib.file_digest(stream,'sha256').hexdigest()
        return {'model':MODEL,'revision':REVISION,'files':files,
                'packages':{name:version(name) for name in ('sentence-transformers','torch','transformers','numpy')}}

    def encode(self, texts):
        with self.lock:
            fingerprint=self.fingerprint()
            if self.loaded_fingerprint is not None and fingerprint!=self.loaded_fingerprint:
                raise ValueError('Model changed after loading; restart the service')
            if self.model is None:
                from sentence_transformers import SentenceTransformer
                self.model = SentenceTransformer(MODEL, device='cpu', cache_folder=str(self.cache),
                    local_files_only=True, trust_remote_code=False, revision=REVISION)
                self.loaded_fingerprint=fingerprint
            return self.model.encode([normalize(t) for t in texts], normalize_embeddings=True,
                                     convert_to_numpy=True, show_progress_bar=False).tolist()

    def rank(self, query, definitions, embeddings):
        import math
        vector = self.encode([query])[0]
        rows=[]
        for definition, embedding in zip(definitions, embeddings, strict=True):
            score = max(-1.0, min(1.0, sum(a*b for a,b in zip(vector, embedding, strict=True))))
            if not math.isfinite(score): raise ValueError('Non-finite similarity')
            rows.append({'definition_id':definition['definition_id'],'label':definition['label'],'score':score})
        return sorted(rows,key=lambda row:(-row['score'],row['definition_id']))
