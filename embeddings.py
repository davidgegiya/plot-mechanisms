"""Local multilingual prefix retrieval (quantized multilingual-e5-small)."""
from pathlib import Path
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

MODEL_DIR = Path(__file__).resolve().parent / 'data' / 'models' / 'e5'


class Encoder:
    def __init__(self, threads=3):
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(str(MODEL_DIR / 'model.onnx'), options,
                                            providers=['CPUExecutionProvider'])
        self.tokenizer = Tokenizer.from_file(str(MODEL_DIR / 'tokenizer.json'))
        self.tokenizer.enable_truncation(max_length=256)
        self.tokenizer.enable_padding(pad_id=1, pad_token='<pad>')

    def encode(self, texts, query=False):
        """Length-bucketed batches. Each vector is normalized before storage."""
        if not texts:
            return np.empty((0, 384), dtype=np.float32)
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        vectors = np.empty((len(texts), 384), dtype=np.float32)
        prefix = 'query: ' if query else 'passage: '
        for pos in range(0, len(order), 20):
            indices = order[pos:pos + 20]
            encoded = self.tokenizer.encode_batch([prefix + texts[i] for i in indices])
            ids = np.array([t.ids for t in encoded], dtype=np.int64)
            mask = np.array([t.attention_mask for t in encoded], dtype=np.int64)
            data = {'input_ids': ids, 'attention_mask': mask, 'token_type_ids': np.zeros_like(ids)}
            hidden = self.session.run(None, data)[0]
            active = mask[..., None].astype(np.float32)
            pooled = (hidden * active).sum(1) / active.sum(1).clip(1)
            vectors[indices] = pooled / np.linalg.norm(pooled, axis=1, keepdims=True).clip(1e-9)
        return vectors
